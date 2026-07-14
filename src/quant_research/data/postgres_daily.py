from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from typing import Any, Iterable, Mapping

from psycopg.rows import dict_row


REQUIRED_DAILY_BAR_FIELDS = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "vol",
    "amount",
    "source",
    "source_api",
    "sync_batch_id",
    "ingested_at",
)

NUMERIC_FIELDS = ("open", "high", "low", "close", "pre_close", "vol", "amount")

DAILY_BAR_SQL = """
SELECT ts_code, trade_date, open, high, low, close, pre_close, vol, amount,
       source, source_api, sync_batch_id, ingested_at
FROM fact_stock_daily
WHERE trade_date >= %(start_date)s
  AND trade_date <= %(end_date)s
  AND ts_code = ANY(%(asset_ids)s)
ORDER BY trade_date, ts_code
"""

BACKTEST_BUFFER_CALENDAR_SQL = """
SELECT DISTINCT trade_date
FROM fact_stock_daily
WHERE trade_date >= %(start_date)s
ORDER BY trade_date
LIMIT %(limit)s
"""

BACKTEST_CALENDAR_SQL = """
SELECT DISTINCT trade_date
FROM fact_stock_daily
WHERE trade_date >= %(start_date)s
  AND trade_date <= %(end_date)s
ORDER BY trade_date
"""


def _parse_tushare_date(value: str) -> date:
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        raise ValueError(f"invalid Tushare date: {value!r}")
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"invalid Tushare date: {value!r}") from exc


def _iso_to_tushare_date(value: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 10
        or value[4] != "-"
        or value[7] != "-"
    ):
        raise ValueError(f"invalid ISO date: {value!r}")
    try:
        return date.fromisoformat(value).strftime("%Y%m%d")
    except ValueError as exc:
        raise ValueError(f"invalid ISO date: {value!r}") from exc


def _to_float(field: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        raise ValueError(f"invalid numeric value for {field}: {value!r}")
    try:
        converted = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid numeric value for {field}: {value!r}") from exc
    if not isfinite(converted):
        raise ValueError(f"expected finite numeric value for {field}: {value!r}")
    return converted


def normalize_daily_bar_row(row: Mapping[str, Any]) -> dict[str, Any]:
    missing = [field for field in REQUIRED_DAILY_BAR_FIELDS if field not in row]
    if missing:
        raise ValueError(f"missing required fields: {', '.join(missing)}")

    trade_date = _parse_tushare_date(row["trade_date"]).isoformat()
    numeric_values = {field: _to_float(field, row[field]) for field in NUMERIC_FIELDS}
    ingested_at = row["ingested_at"]

    return {
        "date": trade_date,
        "asset_id": row["ts_code"],
        **numeric_values,
        "as_of_date": trade_date,
        "source": "postgres.fact_stock_daily",
        "source_api": row["source_api"],
        "sync_batch_id": row["sync_batch_id"],
        "ingested_at": "" if ingested_at is None else ingested_at.isoformat(),
    }


def normalize_backtest_price_row(row: Mapping[str, Any]) -> dict[str, Any]:
    daily = normalize_daily_bar_row(row) if "ts_code" in row else row
    return {
        "date": daily["date"],
        "asset_id": daily["asset_id"],
        "close": daily["close"],
        "source": daily["source"],
        "sync_batch_id": daily["sync_batch_id"],
    }


class PostgresDailyBarReader:
    def __init__(self, connection: Any):
        self.connection = connection

    def fetch_daily_bars(
        self,
        asset_ids: Iterable[str],
        start_date: str,
        end_date: str,
    ) -> list[dict[str, Any]]:
        params = {
            "asset_ids": list(asset_ids),
            "start_date": _iso_to_tushare_date(start_date),
            "end_date": _iso_to_tushare_date(end_date),
        }
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(DAILY_BAR_SQL, params)
            rows = cursor.fetchall()
        return [normalize_daily_bar_row(row) for row in rows]

    def fetch_backtest_prices(
        self,
        asset_ids: Iterable[str],
        start_date: str,
        requested_end_date: str,
        max_horizon: int,
        research_id: str,
    ) -> dict[str, Any]:
        if isinstance(max_horizon, bool) or not isinstance(max_horizon, int) or max_horizon < 1:
            raise ValueError(f"max_horizon must be a positive integer: {max_horizon!r}")

        normalized_asset_ids = list(asset_ids)
        start_tushare = _iso_to_tushare_date(start_date)
        requested_end_tushare = _iso_to_tushare_date(requested_end_date)
        calendar_limit = max_horizon + 1

        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                BACKTEST_BUFFER_CALENDAR_SQL,
                {
                    "start_date": requested_end_tushare,
                    "limit": calendar_limit,
                },
            )
            calendar_buffer_rows = cursor.fetchall()

        calendar_buffer = [_parse_tushare_date(row["trade_date"]).isoformat() for row in calendar_buffer_rows]
        if len(calendar_buffer) < calendar_limit:
            raise ValueError(
                "not enough trading days after requested_end_date "
                f"for max_horizon={max_horizon}: got {len(calendar_buffer)} days"
            )
        if calendar_buffer[0] != requested_end_date:
            raise ValueError(
                "calendar must begin with requested_end_date "
                f"{requested_end_date!r}: got {calendar_buffer[0]!r}"
            )

        buffer_end_date = calendar_buffer[max_horizon]
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                BACKTEST_CALENDAR_SQL,
                {
                    "start_date": start_tushare,
                    "end_date": _iso_to_tushare_date(buffer_end_date),
                },
            )
            calendar_rows = cursor.fetchall()

        calendar_dates = [_parse_tushare_date(row["trade_date"]).isoformat() for row in calendar_rows]
        rows = self.fetch_daily_bars(normalized_asset_ids, start_date, buffer_end_date)

        return {
            "schema_version": "1.0",
            "research_id": research_id,
            "start_date": start_date,
            "requested_end_date": requested_end_date,
            "buffer_end_date": buffer_end_date,
            "max_horizon": max_horizon,
            "calendar_dates": calendar_dates,
            "rows": [normalize_backtest_price_row(row) for row in rows],
        }
