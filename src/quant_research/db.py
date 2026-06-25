from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from quant_research.financial_statement import (
    SUPPORTED_STATEMENT_TYPES,
    build_add_financial_statement_column_sql,
    build_financial_statement_comments_sql,
    build_create_financial_statement_table_sql,
    build_financial_statement_lookup_index_sql,
    build_financial_statement_upsert_sql,
    expanded_payload_columns,
    infer_payload_column_type,
)
from quant_research.index_weight import (
    CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL,
    CREATE_DIM_INDEX_WEIGHT_DATE_INDEX_SQL,
    CREATE_DIM_INDEX_WEIGHT_SQL,
    build_index_weight_upsert_sql,
)
from quant_research.stock_daily import (
    CREATE_FACT_STOCK_DAILY_DATE_INDEX_SQL,
    CREATE_FACT_STOCK_DAILY_COMMENTS_SQL,
    CREATE_FACT_STOCK_DAILY_SQL,
    CREATE_INGESTION_RUNS_COMMENTS_SQL,
    CREATE_INGESTION_RUNS_SQL,
    build_daily_upsert_sql,
)


def connect(database_url: str) -> psycopg.Connection:
    return psycopg.connect(database_url)


def ensure_schema(connection: psycopg.Connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(CREATE_INGESTION_RUNS_SQL)
        cursor.execute(CREATE_INGESTION_RUNS_COMMENTS_SQL)
        cursor.execute(CREATE_FACT_STOCK_DAILY_SQL)
        cursor.execute(CREATE_FACT_STOCK_DAILY_COMMENTS_SQL)
        cursor.execute(CREATE_FACT_STOCK_DAILY_DATE_INDEX_SQL)
        cursor.execute(CREATE_DIM_INDEX_WEIGHT_SQL)
        cursor.execute(CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL)
        cursor.execute(CREATE_DIM_INDEX_WEIGHT_DATE_INDEX_SQL)
        for statement_type in SUPPORTED_STATEMENT_TYPES:
            cursor.execute(build_create_financial_statement_table_sql(statement_type))
            cursor.execute(build_financial_statement_comments_sql(statement_type))
            cursor.execute(build_financial_statement_lookup_index_sql(statement_type))
    connection.commit()


def upsert_daily_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(build_daily_upsert_sql(), rows)
    connection.commit()
    return len(rows)


def upsert_index_weight_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    with connection.cursor() as cursor:
        cursor.executemany(build_index_weight_upsert_sql(), rows)
    connection.commit()
    return len(rows)


def upsert_financial_statement_rows(connection: psycopg.Connection, rows: Sequence[dict[str, Any]]) -> int:
    if not rows:
        return 0
    statement_types = {row["statement_type"] for row in rows}
    if len(statement_types) != 1:
        raise ValueError(f"expected one statement_type per upsert batch, got: {sorted(statement_types)}")
    statement_type = next(iter(statement_types))
    expanded_columns = expanded_payload_columns(rows)
    with connection.cursor() as cursor:
        for column in expanded_columns:
            cursor.execute(
                build_add_financial_statement_column_sql(
                    statement_type,
                    column,
                    infer_payload_column_type(rows, column),
                )
            )
    connection.commit()

    adapted_rows = []
    for row in rows:
        adapted = dict(row)
        adapted["payload"] = Jsonb(adapted["payload"])
        payload = row.get("payload") or {}
        for column in expanded_columns:
            adapted[column] = payload.get(column)
        adapted_rows.append(adapted)
    with connection.cursor() as cursor:
        cursor.executemany(build_financial_statement_upsert_sql(statement_type, expanded_columns), adapted_rows)
    connection.commit()
    return len(rows)
