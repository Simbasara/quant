from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from quant_research.db import connect, ensure_schema, upsert_financial_statement_rows, upsert_index_weight_rows
from quant_research.financial_statement import SUPPORTED_STATEMENT_TYPES, normalize_financial_statement_rows
from quant_research.index_weight import latest_index_constituents, normalize_index_weight_rows
from quant_research.stock_daily import build_finish_ingestion_run_sql, build_start_ingestion_run_sql
from quant_research.tushare_financials import fetch_financial_statement_rows, tushare_api_name_for_statement_type
from quant_research.tushare_index import fetch_latest_hs300_index_weight_rows


DEFAULT_DATABASE_URL = "postgresql://simba@localhost:5432/quant_research"
DEFAULT_START_DATE = "20110101"


@dataclass(frozen=True)
class FinancialLoopResult:
    row_count: int
    statement_counts: dict[str, int]
    failures: dict[str, str]


def today_yyyymmdd() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest current HS300 constituents financial statements into PostgreSQL.")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", default=today_yyyymmdd())
    parser.add_argument("--sleep-seconds", type=float, default=0.2)
    parser.add_argument("--max-constituents", type=int, default=None)
    parser.add_argument("--database-url", default=os.environ.get("QUANT_DATABASE_URL", DEFAULT_DATABASE_URL))
    return parser.parse_args(argv)


def ingest_constituent_financial_rows(
    connection,
    token: str,
    constituents: list[str],
    start_date: str,
    end_date: str,
    sync_batch_id: str,
    fetch_financial_rows_func=fetch_financial_statement_rows,
    upsert_financial_rows_func=upsert_financial_statement_rows,
    sleep_seconds: float = 0.0,
) -> FinancialLoopResult:
    row_count = 0
    statement_counts = {statement_type: 0 for statement_type in SUPPORTED_STATEMENT_TYPES}
    failures = {}

    for ts_code in constituents:
        for statement_type in SUPPORTED_STATEMENT_TYPES:
            try:
                source_api = tushare_api_name_for_statement_type(statement_type)
                raw_rows = fetch_financial_rows_func(
                    token,
                    statement_type,
                    ts_code,
                    start_date,
                    end_date,
                )
                rows = normalize_financial_statement_rows(
                    statement_type=statement_type,
                    rows=raw_rows,
                    sync_batch_id=sync_batch_id,
                    ingested_at=datetime.now(ZoneInfo("UTC")),
                    source_api=source_api,
                )
                inserted = upsert_financial_rows_func(connection, rows)
                statement_counts[statement_type] += inserted
                row_count += inserted
            except Exception as exc:
                failures[f"{ts_code}:{statement_type}"] = f"{type(exc).__name__}: {exc}"
            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

    return FinancialLoopResult(row_count=row_count, statement_counts=statement_counts, failures=failures)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    token = os.environ.get("TUSHARE_TOKEN")
    if not token:
        print("TUSHARE_TOKEN is required.", file=sys.stderr)
        return 2

    sync_batch_id = f"tushare-hs300-financials-{uuid.uuid4()}"
    started_at = datetime.now(ZoneInfo("UTC"))
    end_date_obj = datetime.strptime(args.end_date, "%Y%m%d").date()

    with connect(args.database_url) as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                build_start_ingestion_run_sql(),
                {
                    "sync_batch_id": sync_batch_id,
                    "source_api": "hs300_financial_statements",
                    "ts_code": "000300.SH",
                    "start_date": args.start_date,
                    "end_date": args.end_date,
                    "started_at": started_at,
                },
            )
        connection.commit()

        try:
            index_weight_raw_rows = fetch_latest_hs300_index_weight_rows(token, end_date_obj)
            if not index_weight_raw_rows:
                raise RuntimeError("no HS300 index_weight rows returned")
            index_weight_rows = normalize_index_weight_rows(
                index_weight_raw_rows,
                sync_batch_id,
                datetime.now(ZoneInfo("UTC")),
            )
            upsert_index_weight_rows(connection, index_weight_rows)

            constituents = latest_index_constituents(index_weight_raw_rows)
            if args.max_constituents is not None:
                constituents = constituents[: args.max_constituents]
            result = ingest_constituent_financial_rows(
                connection=connection,
                token=token,
                constituents=constituents,
                start_date=args.start_date,
                end_date=args.end_date,
                sync_batch_id=sync_batch_id,
                sleep_seconds=args.sleep_seconds,
            )
            status = "completed" if not result.failures else "completed_with_errors"
            error_message = None if not result.failures else str(result.failures)
            row_count = result.row_count
        except Exception as exc:
            status = "failed"
            error_message = f"{type(exc).__name__}: {exc}"
            row_count = 0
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

    print(f"ingested {row_count} financial statement rows for {len(constituents)} current HS300 constituents")
    for statement_type, count in result.statement_counts.items():
        print(f"{statement_type}={count}")
    print(f"sync_batch_id={sync_batch_id}")
    if result.failures:
        print(f"failures={result.failures}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
