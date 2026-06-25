from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from quant_research.db import connect, ensure_schema


DEFAULT_DATABASE_URL = "postgresql://simba@localhost:5432/quant_research"
DEFAULT_START_DATE = "20110101"
DEFAULT_FINANCIAL_LOOKBACK_DAYS = 730


def today_yyyymmdd() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")


def parse_yyyymmdd(value: str) -> date:
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def format_yyyymmdd(value: date) -> str:
    return value.strftime("%Y%m%d")


def daily_start_date_from_max_trade_date(
    max_trade_date: str | None,
    default_start_date: str,
    end_date: str,
) -> str:
    if not max_trade_date:
        return default_start_date
    next_date = parse_yyyymmdd(max_trade_date) + timedelta(days=1)
    end_date_obj = parse_yyyymmdd(end_date)
    return format_yyyymmdd(min(next_date, end_date_obj))


def financial_start_date_for_lookback(
    end_date: date,
    lookback_days: int,
    default_start_date: str,
) -> str:
    lookback_start = end_date - timedelta(days=lookback_days)
    default_start = parse_yyyymmdd(default_start_date)
    return format_yyyymmdd(max(lookback_start, default_start))


def fetch_max_stock_daily_trade_date(connection) -> str | None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(trade_date) FROM fact_stock_daily;")
        return cursor.fetchone()[0]


def build_sync_commands(
    python_executable: str,
    daily_start_date: str,
    financial_start_date: str,
    end_date: str,
    sleep_seconds: float,
    database_url: str,
) -> list[list[str]]:
    common = [
        "--end-date",
        end_date,
        "--sleep-seconds",
        str(sleep_seconds),
        "--database-url",
        database_url,
    ]
    return [
        [
            python_executable,
            "-m",
            "quant_research.ingest_hs300_daily",
            "--start-date",
            daily_start_date,
            *common,
        ],
        [
            python_executable,
            "-m",
            "quant_research.ingest_hs300_financials",
            "--start-date",
            financial_start_date,
            *common,
        ],
    ]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run incremental HS300 daily and financial data ingestion.")
    parser.add_argument("--end-date", default=today_yyyymmdd())
    parser.add_argument("--default-start-date", default=DEFAULT_START_DATE)
    parser.add_argument("--financial-lookback-days", type=int, default=DEFAULT_FINANCIAL_LOOKBACK_DAYS)
    parser.add_argument("--sleep-seconds", type=float, default=0.2)
    parser.add_argument("--database-url", default=os.environ.get("QUANT_DATABASE_URL", DEFAULT_DATABASE_URL))
    parser.add_argument("--python-executable", default=sys.executable)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    with connect(args.database_url) as connection:
        ensure_schema(connection)
        daily_start_date = daily_start_date_from_max_trade_date(
            fetch_max_stock_daily_trade_date(connection),
            args.default_start_date,
            args.end_date,
        )

    financial_start_date = financial_start_date_for_lookback(
        parse_yyyymmdd(args.end_date),
        args.financial_lookback_days,
        args.default_start_date,
    )
    commands = build_sync_commands(
        python_executable=args.python_executable,
        daily_start_date=daily_start_date,
        financial_start_date=financial_start_date,
        end_date=args.end_date,
        sleep_seconds=args.sleep_seconds,
        database_url=args.database_url,
    )

    print(f"daily_start_date={daily_start_date}")
    print(f"financial_start_date={financial_start_date}")
    for command in commands:
        print(f"running={' '.join(command)}")
        completed = subprocess.run(command, check=False)
        if completed.returncode != 0:
            return completed.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
