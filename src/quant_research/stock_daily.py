from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable


REQUIRED_DAILY_FIELDS = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "change",
    "pct_chg",
    "vol",
    "amount",
)


DAILY_COLUMNS = (
    "ts_code",
    "trade_date",
    "trade_date_dt",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "change",
    "pct_chg",
    "vol",
    "amount",
    "source",
    "source_api",
    "sync_batch_id",
    "ingested_at",
    "updated_at",
)


CREATE_INGESTION_RUNS_SQL = """
CREATE TABLE IF NOT EXISTS ingestion_runs (
    sync_batch_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_api TEXT NOT NULL,
    ts_code TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    error_message TEXT
);
"""


CREATE_INGESTION_RUNS_COMMENTS_SQL = """
COMMENT ON TABLE ingestion_runs IS '数据同步批次表，记录每次 Tushare 入库任务的范围、状态和异常信息';
COMMENT ON COLUMN ingestion_runs.sync_batch_id IS '同步批次唯一标识，用于关联本批次写入的事实表记录';
COMMENT ON COLUMN ingestion_runs.source IS '数据源名称，例如 tushare';
COMMENT ON COLUMN ingestion_runs.source_api IS '本批次调用的数据源接口名称';
COMMENT ON COLUMN ingestion_runs.ts_code IS '本批次同步的证券代码或批量任务标识';
COMMENT ON COLUMN ingestion_runs.start_date IS '本批次请求的开始日期，Tushare yyyyMMdd 格式';
COMMENT ON COLUMN ingestion_runs.end_date IS '本批次请求的结束日期，Tushare yyyyMMdd 格式';
COMMENT ON COLUMN ingestion_runs.row_count IS '本批次成功写入或更新的记录数';
COMMENT ON COLUMN ingestion_runs.status IS '本批次状态，例如 running、completed、failed、completed_with_errors';
COMMENT ON COLUMN ingestion_runs.started_at IS '本批次开始执行时间';
COMMENT ON COLUMN ingestion_runs.finished_at IS '本批次结束执行时间';
COMMENT ON COLUMN ingestion_runs.error_message IS '本批次失败或部分失败时的错误摘要';
"""


CREATE_FACT_STOCK_DAILY_SQL = """
CREATE TABLE IF NOT EXISTS fact_stock_daily (
    ts_code TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    trade_date_dt DATE NOT NULL,
    open NUMERIC(18, 6) NOT NULL,
    high NUMERIC(18, 6) NOT NULL,
    low NUMERIC(18, 6) NOT NULL,
    close NUMERIC(18, 6) NOT NULL,
    pre_close NUMERIC(18, 6) NOT NULL,
    change NUMERIC(18, 6) NOT NULL,
    pct_chg NUMERIC(18, 6) NOT NULL,
    vol NUMERIC(24, 6) NOT NULL,
    amount NUMERIC(24, 6) NOT NULL,
    source TEXT NOT NULL,
    source_api TEXT NOT NULL,
    sync_batch_id TEXT NOT NULL REFERENCES ingestion_runs(sync_batch_id),
    ingested_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (ts_code, trade_date)
);
"""


CREATE_FACT_STOCK_DAILY_COMMENTS_SQL = """
COMMENT ON TABLE fact_stock_daily IS 'A 股日频行情事实表，当前由 Tushare daily 接口入库';
COMMENT ON COLUMN fact_stock_daily.ts_code IS 'Tushare 证券代码';
COMMENT ON COLUMN fact_stock_daily.trade_date IS '交易日期，Tushare yyyyMMdd 格式';
COMMENT ON COLUMN fact_stock_daily.trade_date_dt IS '交易日期，PostgreSQL DATE 类型，用于日期过滤和索引';
COMMENT ON COLUMN fact_stock_daily.open IS '开盘价';
COMMENT ON COLUMN fact_stock_daily.high IS '最高价';
COMMENT ON COLUMN fact_stock_daily.low IS '最低价';
COMMENT ON COLUMN fact_stock_daily.close IS '收盘价';
COMMENT ON COLUMN fact_stock_daily.pre_close IS '前收盘价';
COMMENT ON COLUMN fact_stock_daily.change IS '涨跌额';
COMMENT ON COLUMN fact_stock_daily.pct_chg IS '涨跌幅，单位为百分比';
COMMENT ON COLUMN fact_stock_daily.vol IS '成交量，单位沿用 Tushare daily 返回口径';
COMMENT ON COLUMN fact_stock_daily.amount IS '成交额，单位沿用 Tushare daily 返回口径';
COMMENT ON COLUMN fact_stock_daily.source IS '数据源名称，例如 tushare';
COMMENT ON COLUMN fact_stock_daily.source_api IS '数据源接口名称，当前为 daily';
COMMENT ON COLUMN fact_stock_daily.sync_batch_id IS '同步批次 ID，关联 ingestion_runs.sync_batch_id';
COMMENT ON COLUMN fact_stock_daily.ingested_at IS '首次入库时间';
COMMENT ON COLUMN fact_stock_daily.updated_at IS '最近一次更新入库时间';
"""


CREATE_FACT_STOCK_DAILY_DATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_fact_stock_daily_trade_date_dt
ON fact_stock_daily (trade_date_dt);
"""


def parse_tushare_date(value: str) -> date:
    if len(value) != 8 or not value.isdigit():
        raise ValueError(f"invalid Tushare date: {value!r}")
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def normalize_tushare_daily_rows(
    rows: Iterable[dict[str, Any]],
    sync_batch_id: str,
    ingested_at: datetime,
) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        missing = [field for field in REQUIRED_DAILY_FIELDS if field not in row]
        if missing:
            raise ValueError(f"missing required fields: {', '.join(missing)}")

        normalized.append(
            {
                "ts_code": row["ts_code"],
                "trade_date": row["trade_date"],
                "trade_date_dt": parse_tushare_date(row["trade_date"]),
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "pre_close": row["pre_close"],
                "change": row["change"],
                "pct_chg": row["pct_chg"],
                "vol": row["vol"],
                "amount": row["amount"],
                "source": "tushare",
                "source_api": "daily",
                "sync_batch_id": sync_batch_id,
                "ingested_at": ingested_at,
                "updated_at": ingested_at,
            }
        )
    return normalized


def build_daily_upsert_sql() -> str:
    columns = ", ".join(DAILY_COLUMNS)
    placeholders = ", ".join(f"%({column})s" for column in DAILY_COLUMNS)
    update_columns = [column for column in DAILY_COLUMNS if column not in ("ts_code", "trade_date", "ingested_at")]
    updates = ", ".join(f"{column} = EXCLUDED.{column}" for column in update_columns)
    return f"""
INSERT INTO fact_stock_daily ({columns})
VALUES ({placeholders})
ON CONFLICT (ts_code, trade_date)
DO UPDATE SET {updates};
"""


def build_start_ingestion_run_sql() -> str:
    return """
INSERT INTO ingestion_runs (
    sync_batch_id,
    source,
    source_api,
    ts_code,
    start_date,
    end_date,
    row_count,
    status,
    started_at
)
VALUES (
    %(sync_batch_id)s,
    'tushare',
    %(source_api)s,
    %(ts_code)s,
    %(start_date)s,
    %(end_date)s,
    0,
    'running',
    %(started_at)s
)
ON CONFLICT (sync_batch_id) DO NOTHING;
"""


def build_finish_ingestion_run_sql() -> str:
    return """
UPDATE ingestion_runs
SET row_count = %(row_count)s,
    status = %(status)s,
    finished_at = %(finished_at)s,
    error_message = %(error_message)s
WHERE sync_batch_id = %(sync_batch_id)s;
"""
