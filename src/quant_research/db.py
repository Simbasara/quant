from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from quant_research.financial_statement import (
    CREATE_FACT_FINANCIAL_STATEMENT_SQL,
    CREATE_FINANCIAL_STATEMENT_LOOKUP_INDEX_SQL,
    build_financial_statement_upsert_sql,
)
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
        cursor.execute(CREATE_FACT_FINANCIAL_STATEMENT_SQL)
        cursor.execute(CREATE_FINANCIAL_STATEMENT_LOOKUP_INDEX_SQL)
    connection.commit()


def upsert_daily_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(build_daily_upsert_sql(), rows)
    connection.commit()
    return len(rows)


def upsert_financial_statement_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    adapted_rows = []
    for row in rows:
        adapted = dict(row)
        adapted["payload"] = Jsonb(adapted["payload"])
        adapted_rows.append(adapted)
    with connection.cursor() as cursor:
        cursor.executemany(build_financial_statement_upsert_sql(), adapted_rows)
    connection.commit()
    return len(rows)
