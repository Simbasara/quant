from __future__ import annotations

import hashlib
import math
from datetime import date, datetime
from typing import Any, Iterable

from quant_research.stock_daily import parse_tushare_date


SUPPORTED_STATEMENT_TYPES = ("income", "balancesheet", "cashflow")
REQUIRED_FINANCIAL_FIELDS = ("ts_code", "end_date")
FINANCIAL_STATEMENT_TABLES = {
    "income": "fact_income_statement",
    "balancesheet": "fact_balance_sheet",
    "cashflow": "fact_cash_flow",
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


def build_financial_statement_upsert_sql(statement_type: str) -> str:
    table_name = table_name_for_statement_type(statement_type)
    columns = ", ".join(FINANCIAL_STATEMENT_COLUMNS)
    placeholders = ", ".join(f"%({column})s" for column in FINANCIAL_STATEMENT_COLUMNS)
    update_columns = [
        column
        for column in FINANCIAL_STATEMENT_COLUMNS
        if column not in ("statement_uid", "ingested_at")
    ]
    updates = ", ".join(f"{column} = EXCLUDED.{column}" for column in update_columns)
    return f"""
INSERT INTO {table_name} ({columns})
VALUES ({placeholders})
ON CONFLICT (statement_uid)
DO UPDATE SET {updates};
"""
