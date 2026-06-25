from __future__ import annotations

import hashlib
import math
import re
from datetime import date, datetime
from typing import Any, Iterable

from quant_research.stock_daily import parse_tushare_date


SUPPORTED_STATEMENT_TYPES = (
    "income",
    "balancesheet",
    "cashflow",
    "forecast",
    "express",
    "dividend",
    "fina_indicator",
    "fina_audit",
    "fina_mainbz",
    "disclosure_date",
)
REQUIRED_FINANCIAL_FIELDS = ("ts_code", "end_date")
FINANCIAL_STATEMENT_TABLES = {
    "income": "fact_income_statement",
    "balancesheet": "fact_balance_sheet",
    "cashflow": "fact_cash_flow",
    "forecast": "fact_forecast",
    "express": "fact_express",
    "dividend": "fact_dividend",
    "fina_indicator": "fact_fina_indicator",
    "fina_audit": "fact_fina_audit",
    "fina_mainbz": "fact_fina_mainbz",
    "disclosure_date": "fact_disclosure_date",
}
IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9_]*$")


FINANCIAL_STATEMENT_TABLE_COMMENTS = {
    "income": "利润表事实表，原始数据来自 Tushare income_vip 接口",
    "balancesheet": "资产负债表事实表，原始数据来自 Tushare balancesheet_vip 接口",
    "cashflow": "现金流量表事实表，原始数据来自 Tushare cashflow_vip 接口",
    "forecast": "业绩预告事实表，原始数据来自 Tushare forecast_vip 接口",
    "express": "业绩快报事实表，原始数据来自 Tushare express_vip 接口",
    "dividend": "分红送股事实表，原始数据来自 Tushare dividend 接口",
    "fina_indicator": "财务指标事实表，原始数据来自 Tushare fina_indicator_vip 接口",
    "fina_audit": "财务审计意见事实表，原始数据来自 Tushare fina_audit 接口",
    "fina_mainbz": "主营业务构成事实表，原始数据来自 Tushare fina_mainbz 接口",
    "disclosure_date": "财报披露日期事实表，原始数据来自 Tushare disclosure_date 接口",
}


FINANCIAL_STATEMENT_COLUMN_COMMENTS = {
    "statement_uid": "财务记录唯一标识，由表类型、证券代码、报告期、公告日和版本字段生成",
    "statement_type": "财务数据类型，例如 income、balancesheet、cashflow",
    "ts_code": "Tushare 证券代码",
    "ann_date": "公告日期，Tushare yyyyMMdd 格式",
    "ann_date_dt": "公告日期，PostgreSQL DATE 类型，用于时间可得性判断",
    "f_ann_date": "实际公告日期或首次公告日期，Tushare yyyyMMdd 格式",
    "f_ann_date_dt": "实际公告日期或首次公告日期，PostgreSQL DATE 类型",
    "end_date": "报告期截止日期，Tushare yyyyMMdd 格式",
    "end_date_dt": "报告期截止日期，PostgreSQL DATE 类型",
    "report_type": "报告类型，编码口径沿用 Tushare 返回值",
    "comp_type": "公司类型，编码口径沿用 Tushare 返回值",
    "payload": "Tushare 原始返回行 JSONB 兜底，用于追溯未展开字段",
    "source": "数据源名称，例如 tushare",
    "source_api": "数据源接口名称，例如 income_vip、balancesheet_vip、cashflow_vip",
    "sync_batch_id": "同步批次 ID，关联 ingestion_runs.sync_batch_id",
    "ingested_at": "首次入库时间",
    "updated_at": "最近一次更新入库时间",
}


FINANCIAL_STATEMENT_COLUMNS = (
    "statement_uid",
    "statement_type",
    "ts_code",
    "ann_date",
    "ann_date_dt",
    "f_ann_date",
    "f_ann_date_dt",
    "end_date",
    "end_date_dt",
    "report_type",
    "comp_type",
    "payload",
    "source",
    "source_api",
    "sync_batch_id",
    "ingested_at",
    "updated_at",
)


def table_name_for_statement_type(statement_type: str) -> str:
    if statement_type not in FINANCIAL_STATEMENT_TABLES:
        raise ValueError(f"unsupported statement_type: {statement_type}")
    return FINANCIAL_STATEMENT_TABLES[statement_type]


def quote_identifier(identifier: str) -> str:
    if not IDENTIFIER_RE.fullmatch(identifier):
        raise ValueError(f"unsafe SQL identifier: {identifier}")
    return f'"{identifier}"'


def build_create_financial_statement_table_sql(statement_type: str) -> str:
    table_name = table_name_for_statement_type(statement_type)
    return f"""
CREATE TABLE IF NOT EXISTS {table_name} (
    statement_uid TEXT PRIMARY KEY,
    statement_type TEXT NOT NULL,
    ts_code TEXT NOT NULL,
    ann_date TEXT,
    ann_date_dt DATE,
    f_ann_date TEXT,
    f_ann_date_dt DATE,
    end_date TEXT NOT NULL,
    end_date_dt DATE NOT NULL,
    report_type TEXT,
    comp_type TEXT,
    payload JSONB NOT NULL,
    source TEXT NOT NULL,
    source_api TEXT NOT NULL,
    sync_batch_id TEXT NOT NULL REFERENCES ingestion_runs(sync_batch_id),
    ingested_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
"""


def build_financial_statement_lookup_index_sql(statement_type: str) -> str:
    table_name = table_name_for_statement_type(statement_type)
    return f"""
CREATE INDEX IF NOT EXISTS idx_{table_name}_lookup
ON {table_name} (ts_code, end_date_dt);
"""


def build_financial_statement_comments_sql(statement_type: str) -> str:
    table_name = table_name_for_statement_type(statement_type)
    table_comment = FINANCIAL_STATEMENT_TABLE_COMMENTS[statement_type]
    column_comments = "\n".join(
        f"COMMENT ON COLUMN {table_name}.{column} IS '{comment}';"
        for column, comment in FINANCIAL_STATEMENT_COLUMN_COMMENTS.items()
    )
    return f"""
COMMENT ON TABLE {table_name} IS '{table_comment}';
{column_comments}
"""


def expanded_payload_columns(rows: Iterable[dict[str, Any]]) -> list[str]:
    base_columns = set(FINANCIAL_STATEMENT_COLUMNS)
    columns = []
    seen = set()
    for row in rows:
        payload = row.get("payload") or {}
        for column in payload:
            if column in base_columns or column in seen:
                continue
            quote_identifier(column)
            seen.add(column)
            columns.append(column)
    return columns


def infer_payload_column_type(rows: Iterable[dict[str, Any]], column: str) -> str:
    values = []
    for row in rows:
        payload = row.get("payload") or {}
        value = payload.get(column)
        if value is not None:
            values.append(value)
    if values and all(isinstance(value, bool) for value in values):
        return "BOOLEAN"
    if values and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
        return "NUMERIC"
    return "TEXT"


def build_add_financial_statement_column_sql(statement_type: str, column: str, column_type: str) -> str:
    table_name = table_name_for_statement_type(statement_type)
    quoted_column = quote_identifier(column)
    allowed_types = {"BOOLEAN", "NUMERIC", "TEXT"}
    if column_type not in allowed_types:
        raise ValueError(f"unsupported PostgreSQL column type: {column_type}")
    return f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {quoted_column} {column_type};"


def _optional_tushare_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    return parse_tushare_date(str(value))


def _json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except ValueError:
            return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _build_statement_uid(row: dict[str, Any], statement_type: str) -> str:
    identity = "|".join(
        str(row.get(field) or "")
        for field in (
            "ts_code",
            "end_date",
            "ann_date",
            "f_ann_date",
            "report_type",
            "comp_type",
            "end_type",
            "update_flag",
            "type",
            "bz_item",
            "curr_type",
            "div_proc",
            "record_date",
            "ex_date",
            "pay_date",
            "imp_ann_date",
            "base_date",
            "pre_date",
            "actual_date",
            "modify_date",
        )
    )
    digest = hashlib.sha256(f"{statement_type}|{identity}".encode("utf-8")).hexdigest()[:20]
    return f"{statement_type}:{row['ts_code']}:{row['end_date']}:{digest}"


def normalize_financial_statement_rows(
    statement_type: str,
    rows: Iterable[dict[str, Any]],
    sync_batch_id: str,
    ingested_at: datetime,
    source_api: str | None = None,
) -> list[dict[str, Any]]:
    if statement_type not in SUPPORTED_STATEMENT_TYPES:
        raise ValueError(f"unsupported statement_type: {statement_type}")

    normalized = []
    for row in rows:
        missing = [field for field in REQUIRED_FINANCIAL_FIELDS if not row.get(field)]
        if missing:
            raise ValueError(f"missing required fields: {', '.join(missing)}")

        payload = {key: _json_safe(value) for key, value in row.items()}
        ann_date = payload.get("ann_date")
        f_ann_date = payload.get("f_ann_date")
        end_date = payload["end_date"]
        report_type = payload.get("report_type")
        comp_type = payload.get("comp_type")

        normalized.append(
            {
                "statement_uid": _build_statement_uid(payload, statement_type),
                "statement_type": statement_type,
                "ts_code": payload["ts_code"],
                "ann_date": ann_date,
                "ann_date_dt": _optional_tushare_date(ann_date),
                "f_ann_date": f_ann_date,
                "f_ann_date_dt": _optional_tushare_date(f_ann_date),
                "end_date": end_date,
                "end_date_dt": parse_tushare_date(end_date),
                "report_type": report_type,
                "comp_type": comp_type,
                "payload": payload,
                "source": "tushare",
                "source_api": source_api or statement_type,
                "sync_batch_id": sync_batch_id,
                "ingested_at": ingested_at,
                "updated_at": ingested_at,
            }
        )
    return normalized


def build_financial_statement_upsert_sql(
    statement_type: str,
    expanded_columns: Iterable[str] = (),
) -> str:
    table_name = table_name_for_statement_type(statement_type)
    all_columns = list(FINANCIAL_STATEMENT_COLUMNS)
    for column in expanded_columns:
        quote_identifier(column)
        if column not in all_columns:
            all_columns.append(column)
    columns = ", ".join(quote_identifier(column) for column in all_columns)
    placeholders = ", ".join(f"%({column})s" for column in all_columns)
    update_columns = [
        column
        for column in all_columns
        if column not in ("statement_uid", "ingested_at")
    ]
    updates = ", ".join(
        f"{quote_identifier(column)} = EXCLUDED.{quote_identifier(column)}"
        for column in update_columns
    )
    return f"""
INSERT INTO {table_name} ({columns})
VALUES ({placeholders})
ON CONFLICT (statement_uid)
DO UPDATE SET {updates};
"""
