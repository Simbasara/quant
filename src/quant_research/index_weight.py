from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable

from quant_research.stock_daily import parse_tushare_date


INDEX_WEIGHT_COLUMNS = (
    "index_code",
    "con_code",
    "trade_date",
    "trade_date_dt",
    "weight",
    "source",
    "source_api",
    "sync_batch_id",
    "ingested_at",
    "updated_at",
)


CREATE_DIM_INDEX_WEIGHT_SQL = """
CREATE TABLE IF NOT EXISTS dim_index_weight (
    index_code TEXT NOT NULL,
    con_code TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    trade_date_dt DATE NOT NULL,
    weight NUMERIC(18, 6),
    source TEXT NOT NULL,
    source_api TEXT NOT NULL,
    sync_batch_id TEXT NOT NULL REFERENCES ingestion_runs(sync_batch_id),
    ingested_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (index_code, con_code, trade_date)
);
"""


CREATE_DIM_INDEX_WEIGHT_DATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_dim_index_weight_date
ON dim_index_weight (index_code, trade_date_dt);
"""


def latest_index_constituents(rows: Iterable[dict[str, Any]]) -> list[str]:
    materialized = list(rows)
    if not materialized:
        return []
    latest_trade_date = max(str(row["trade_date"]) for row in materialized)
    return sorted({row["con_code"] for row in materialized if str(row["trade_date"]) == latest_trade_date})


def normalize_index_weight_rows(
    rows: Iterable[dict[str, Any]],
    sync_batch_id: str,
    ingested_at: datetime,
) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        missing = [field for field in ("index_code", "con_code", "trade_date") if not row.get(field)]
        if missing:
            raise ValueError(f"missing required fields: {', '.join(missing)}")
        normalized.append(
            {
                "index_code": row["index_code"],
                "con_code": row["con_code"],
                "trade_date": row["trade_date"],
                "trade_date_dt": parse_tushare_date(row["trade_date"]),
                "weight": row.get("weight"),
                "source": "tushare",
                "source_api": "index_weight",
                "sync_batch_id": sync_batch_id,
                "ingested_at": ingested_at,
                "updated_at": ingested_at,
            }
        )
    return normalized


def build_index_weight_upsert_sql() -> str:
    columns = ", ".join(INDEX_WEIGHT_COLUMNS)
    placeholders = ", ".join(f"%({column})s" for column in INDEX_WEIGHT_COLUMNS)
    update_columns = [
        column
        for column in INDEX_WEIGHT_COLUMNS
        if column not in ("index_code", "con_code", "trade_date", "ingested_at")
    ]
    updates = ", ".join(f"{column} = EXCLUDED.{column}" for column in update_columns)
    return f"""
INSERT INTO dim_index_weight ({columns})
VALUES ({placeholders})
ON CONFLICT (index_code, con_code, trade_date)
DO UPDATE SET {updates};
"""


def month_start(value: date) -> str:
    return value.replace(day=1).strftime("%Y%m%d")

