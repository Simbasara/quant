from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import psycopg

from quant_research.stock_daily import (
    CREATE_FACT_STOCK_DAILY_DATE_INDEX_SQL,
    CREATE_FACT_STOCK_DAILY_SQL,
    CREATE_INGESTION_RUNS_SQL,
    build_daily_upsert_sql,
)


def connect(database_url: str) -> psycopg.Connection:
    return psycopg.connect(database_url)


def ensure_schema(connection: psycopg.Connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(CREATE_INGESTION_RUNS_SQL)
        cursor.execute(CREATE_FACT_STOCK_DAILY_SQL)
        cursor.execute(CREATE_FACT_STOCK_DAILY_DATE_INDEX_SQL)
    connection.commit()


def upsert_daily_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(build_daily_upsert_sql(), rows)
    connection.commit()
    return len(rows)

