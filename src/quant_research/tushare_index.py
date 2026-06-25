from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from quant_research.index_weight import month_start


INDEX_WEIGHT_FIELDS = ("index_code", "con_code", "trade_date", "weight")
HS300_INDEX_CODES = ("000300.SH", "399300.SZ")


def fetch_index_weight_rows(
    token: str,
    index_code: str,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    import tushare as ts

    ts.set_token(token)
    pro = ts.pro_api()
    frame = pro.index_weight(
        index_code=index_code,
        start_date=start_date,
        end_date=end_date,
        fields=",".join(INDEX_WEIGHT_FIELDS),
    )
    if frame.empty:
        return []
    frame = frame.sort_values(["trade_date", "con_code"])
    return frame.to_dict(orient="records")


def fetch_latest_hs300_index_weight_rows(
    token: str,
    end: date,
    lookback_days: int = 120,
) -> list[dict[str, Any]]:
    start = end - timedelta(days=lookback_days)
    start_date = month_start(start)
    end_date = end.strftime("%Y%m%d")
    last_rows = []
    for index_code in HS300_INDEX_CODES:
        rows = fetch_index_weight_rows(token, index_code, start_date, end_date)
        if rows:
            return rows
        last_rows = rows
    return last_rows

