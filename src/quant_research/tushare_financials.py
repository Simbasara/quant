from __future__ import annotations

from typing import Any

from quant_research.financial_statement import SUPPORTED_STATEMENT_TYPES


FINANCIAL_STATEMENT_API_NAMES = {
    "income": "income_vip",
    "balancesheet": "balancesheet_vip",
    "cashflow": "cashflow_vip",
    "forecast": "forecast_vip",
    "express": "express_vip",
    "dividend": "dividend",
    "fina_indicator": "fina_indicator_vip",
    "fina_audit": "fina_audit",
    "fina_mainbz": "fina_mainbz",
    "disclosure_date": "disclosure_date",
}
FULL_HISTORY_BY_TS_CODE_APIS = {"dividend", "disclosure_date"}


def tushare_api_name_for_statement_type(statement_type: str) -> str:
    if statement_type not in FINANCIAL_STATEMENT_API_NAMES:
        raise ValueError(f"unsupported statement_type: {statement_type}")
    return FINANCIAL_STATEMENT_API_NAMES[statement_type]


def tushare_params_for_statement_type(
    statement_type: str,
    ts_code: str,
    start_date: str,
    end_date: str,
) -> dict[str, str]:
    if statement_type not in FINANCIAL_STATEMENT_API_NAMES:
        raise ValueError(f"unsupported statement_type: {statement_type}")
    if statement_type in FULL_HISTORY_BY_TS_CODE_APIS:
        return {"ts_code": ts_code}
    return {"ts_code": ts_code, "start_date": start_date, "end_date": end_date}


def _filter_rows_by_end_date(
    rows: list[dict[str, Any]],
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    filtered = []
    for row in rows:
        row_end_date = row.get("end_date")
        if not row_end_date or start_date <= row_end_date <= end_date:
            filtered.append(row)
    return filtered


def fetch_financial_statement_rows(
    token: str,
    statement_type: str,
    ts_code: str,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    if statement_type not in SUPPORTED_STATEMENT_TYPES:
        raise ValueError(f"unsupported statement_type: {statement_type}")

    import tushare as ts

    ts.set_token(token)
    pro = ts.pro_api()
    api_name = tushare_api_name_for_statement_type(statement_type)
    params = tushare_params_for_statement_type(statement_type, ts_code, start_date, end_date)
    api = getattr(pro, api_name, None)
    if callable(api):
        frame = api(**params)
    else:
        frame = pro.query(api_name, **params)
    if frame.empty:
        return []

    sort_columns = [column for column in ("end_date", "ann_date", "f_ann_date") if column in frame.columns]
    if sort_columns:
        frame = frame.sort_values(sort_columns)
    rows = frame.to_dict(orient="records")
    if statement_type in FULL_HISTORY_BY_TS_CODE_APIS:
        return _filter_rows_by_end_date(rows, start_date, end_date)
    return rows
