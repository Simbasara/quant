from __future__ import annotations

from typing import Any


DAILY_FIELDS = (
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


def fetch_daily_rows(
    token: str,
    ts_code: str,
    start_date: str,
    end_date: str,
) -> list[dict[str, Any]]:
    import tushare as ts

    ts.set_token(token)
    pro = ts.pro_api()
    frame = pro.daily(
        ts_code=ts_code,
        start_date=start_date,
        end_date=end_date,
        fields=",".join(DAILY_FIELDS),
    )
    if frame.empty:
        return []
    frame = frame.sort_values(["trade_date", "ts_code"])
    return frame.to_dict(orient="records")

