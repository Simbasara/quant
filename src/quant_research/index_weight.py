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


CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL = """
COMMENT ON TABLE dim_index_weight IS '指数成分及权重维表，当前用于记录沪深 300 历史成分股快照';
COMMENT ON COLUMN dim_index_weight.index_code IS '指数代码，例如 000300.SH';
COMMENT ON COLUMN dim_index_weight.con_code IS '指数成分证券代码';
COMMENT ON COLUMN dim_index_weight.trade_date IS '成分权重生效或发布日期，Tushare yyyyMMdd 格式';
COMMENT ON COLUMN dim_index_weight.trade_date_dt IS '成分权重日期，PostgreSQL DATE 类型，用于日期过滤和索引';
COMMENT ON COLUMN dim_index_weight.weight IS '指数成分权重，单位沿用 Tushare index_weight 返回口径';
COMMENT ON COLUMN dim_index_weight.source IS '数据源名称，例如 tushare';
COMMENT ON COLUMN dim_index_weight.source_api IS '数据源接口名称，当前为 index_weight';
COMMENT ON COLUMN dim_index_weight.sync_batch_id IS '同步批次 ID，关联 ingestion_runs.sync_batch_id';
COMMENT ON COLUMN dim_index_weight.ingested_at IS '首次入库时间';
COMMENT ON COLUMN dim_index_weight.updated_at IS '最近一次更新入库时间';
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
