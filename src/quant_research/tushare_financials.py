from __future__ import annotations

from typing import Any

from quant_research.financial_statement import SUPPORTED_STATEMENT_TYPES


FINANCIAL_STATEMENT_API_NAMES = {
    "income": "income_vip",
    "balancesheet": "balancesheet_vip",
    "cashflow": "cashflow_vip",
}


def tushare_api_name_for_statement_type(statement_type: str) -> str:
    if statement_type not in FINANCIAL_STATEMENT_API_NAMES:
        raise ValueError(f"unsupported statement_type: {statement_type}")
    return FINANCIAL_STATEMENT_API_NAMES[statement_type]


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
    api = getattr(pro, api_name, None)
    if callable(api):
        frame = api(ts_code=ts_code, start_date=start_date, end_date=end_date)
    else:
        frame = pro.query(api_name, ts_code=ts_code, start_date=start_date, end_date=end_date)
    if frame.empty:
        return []

    sort_columns = [column for column in ("end_date", "ann_date", "f_ann_date") if column in frame.columns]
    if sort_columns:
        frame = frame.sort_values(sort_columns)
    return frame.to_dict(orient="records")
