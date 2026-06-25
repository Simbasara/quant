from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from quant_research.db import connect, ensure_schema, upsert_financial_statement_rows
from quant_research.financial_statement import (
    SUPPORTED_STATEMENT_TYPES,
    normalize_financial_statement_rows,
)
from quant_research.stock_daily import build_finish_ingestion_run_sql, build_start_ingestion_run_sql
from quant_research.tushare_financials import fetch_financial_statement_rows, tushare_api_name_for_statement_type


DEFAULT_DATABASE_URL = "postgresql://simba@localhost:5432/quant_research"
DEFAULT_TS_CODE = "002594.SZ"
DEFAULT_START_DATE = "20110101"


def today_yyyymmdd() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest BYD financial statements from Tushare into PostgreSQL.")
    parser.add_argument("--ts-code", default=DEFAULT_TS_CODE)
    parser.add_argument("--start-date", default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", default=today_yyyymmdd())
    parser.add_argument("--database-url", default=os.environ.get("QUANT_DATABASE_URL", DEFAULT_DATABASE_URL))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    token = os.environ.get("TUSHARE_TOKEN")
    if not token:
        print("TUSHARE_TOKEN is required.", file=sys.stderr)
        return 2

    sync_batch_id = f"tushare-financials-{args.ts_code}-{uuid.uuid4()}"
    started_at = datetime.now(ZoneInfo("UTC"))

    with connect(args.database_url) as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                build_start_ingestion_run_sql(),
                {
                    "sync_batch_id": sync_batch_id,
                    "source_api": "financial_statements",
                    "ts_code": args.ts_code,
                    "start_date": args.start_date,
                    "end_date": args.end_date,
                    "started_at": started_at,
                },
            )
        connection.commit()

        try:
            ingested_at = datetime.now(ZoneInfo("UTC"))
            row_count = 0
            statement_counts: dict[str, int] = {}
            for statement_type in SUPPORTED_STATEMENT_TYPES:
                source_api = tushare_api_name_for_statement_type(statement_type)
                raw_rows = fetch_financial_statement_rows(
                    token=token,
                    statement_type=statement_type,
                    ts_code=args.ts_code,
                    start_date=args.start_date,
                    end_date=args.end_date,
                )
                rows = normalize_financial_statement_rows(
                    statement_type=statement_type,
                    rows=raw_rows,
                    sync_batch_id=sync_batch_id,
                    ingested_at=ingested_at,
                    source_api=source_api,
                )
                inserted = upsert_financial_statement_rows(connection, rows)
                statement_counts[statement_type] = inserted
                row_count += inserted
            status = "completed"
            error_message = None
        except Exception as exc:
            row_count = 0
            statement_counts = {}
            status = "failed"
            error_message = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            with connection.cursor() as cursor:
                cursor.execute(
                    build_finish_ingestion_run_sql(),
                    {
                        "sync_batch_id": sync_batch_id,
                        "row_count": row_count,
                        "status": status,
                        "finished_at": datetime.now(ZoneInfo("UTC")),
                        "error_message": error_message,
                    },
                )
            connection.commit()

    print(f"ingested {row_count} financial statement rows for {args.ts_code} into PostgreSQL")
    for statement_type, count in statement_counts.items():
        print(f"{statement_type}={count}")
    print(f"sync_batch_id={sync_batch_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
