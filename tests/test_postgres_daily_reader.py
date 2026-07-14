import unittest
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from psycopg.rows import dict_row

from quant_research.data import PostgresDailyBarReader, normalize_daily_bar_row
from tests.fixtures.fake_postgres import FakeConnection


def make_daily_row(**overrides):
    row = {
        "ts_code": "000001.SZ",
        "trade_date": "20240624",
        "open": Decimal("10.10"),
        "high": Decimal("10.80"),
        "low": Decimal("9.90"),
        "close": Decimal("10.50"),
        "pre_close": Decimal("10.00"),
        "vol": Decimal("123456.78"),
        "amount": Decimal("987654.32"),
        "source": "tushare",
        "source_api": "daily",
        "sync_batch_id": "batch-1",
        "ingested_at": datetime(2026, 6, 29, 8, 30, tzinfo=timezone.utc),
    }
    row.update(overrides)
    return row


class RecordingConnection(FakeConnection):
    def __init__(self, result_queue=None):
        super().__init__(result_queue)
        self.cursor_args = []

    def cursor(self, *args, **kwargs):
        self.cursor_args.append((args, kwargs))
        return super().cursor(*args, **kwargs)


class PostgresDailyBarReaderTests(unittest.TestCase):
    def test_normalizes_decimal_and_datetime_to_json_friendly_values(self):
        self.assertEqual(
            normalize_daily_bar_row(make_daily_row()),
            {
                "date": "2024-06-24",
                "asset_id": "000001.SZ",
                "open": 10.1,
                "high": 10.8,
                "low": 9.9,
                "close": 10.5,
                "pre_close": 10.0,
                "vol": 123456.78,
                "amount": 987654.32,
                "as_of_date": "2024-06-24",
                "source": "postgres.fact_stock_daily",
                "source_api": "daily",
                "sync_batch_id": "batch-1",
                "ingested_at": "2026-06-29T08:30:00+00:00",
            },
        )

    def test_none_ingested_at_becomes_empty_string(self):
        normalized = normalize_daily_bar_row(make_daily_row(ingested_at=None))

        self.assertEqual(normalized["ingested_at"], "")

    def test_fetches_with_parameterized_sql_and_normalizes_rows(self):
        connection = RecordingConnection(result_queue=[[make_daily_row()]])

        result = PostgresDailyBarReader(connection).fetch_daily_bars(
            ("000001.SZ",), "2024-06-01", "2024-06-30"
        )

        sql, params = connection.executed[0]
        self.assertIn(
            "SELECT ts_code, trade_date, open, high, low, close, pre_close, vol, amount, "
            "source, source_api, sync_batch_id, ingested_at",
            " ".join(sql.split()),
        )
        self.assertIn("FROM fact_stock_daily", sql)
        self.assertIn("trade_date >= %(start_date)s", sql)
        self.assertIn("trade_date <= %(end_date)s", sql)
        self.assertIn("ts_code = ANY(%(asset_ids)s)", sql)
        self.assertIn("ORDER BY trade_date, ts_code", sql)
        self.assertEqual(
            params,
            {
                "asset_ids": ["000001.SZ"],
                "start_date": "20240601",
                "end_date": "20240630",
            },
        )
        self.assertEqual(result[0]["date"], "2024-06-24")
        self.assertEqual(result[0]["close"], 10.5)

    def test_fetch_uses_psycopg_dict_row_factory(self):
        connection = RecordingConnection(result_queue=[[]])

        PostgresDailyBarReader(connection).fetch_daily_bars([], "2024-06-01", "2024-06-30")

        self.assertEqual(connection.cursor_args, [((), {"row_factory": dict_row})])

    def test_rejects_rows_with_missing_fields_and_lists_them(self):
        row = make_daily_row()
        del row["source_api"]
        del row["amount"]

        with self.assertRaisesRegex(ValueError, "missing required fields: amount, source_api"):
            normalize_daily_bar_row(row)

    def test_rejects_invalid_tushare_trade_date(self):
        for value in ("20240230", "2024-06-24", "20246124"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_daily_bar_row(make_daily_row(trade_date=value))

    def test_rejects_invalid_iso_query_dates(self):
        reader = PostgresDailyBarReader(RecordingConnection())

        for value in ("2024-02-30", "20240601", "2024-6-01"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    reader.fetch_daily_bars(["000001.SZ"], value, "2024-06-30")

    def test_rejects_invalid_numeric_values(self):
        for value in ("10.5", None, object(), True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_daily_bar_row(make_daily_row(close=value))

    def test_rejects_non_finite_numeric_values(self):
        for value in (Decimal("NaN"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "finite numeric"):
                    normalize_daily_bar_row(make_daily_row(close=value))


if __name__ == "__main__":
    unittest.main()


def test_fetch_backtest_prices_extends_to_trading_day_buffer():
    rows = [
        make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
        make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
        make_daily_row(ts_code="000001.SZ", trade_date="20240104", close=Decimal("12.0")),
    ]
    calendar_rows = [
        {"trade_date": "20240102"},
        {"trade_date": "20240103"},
        {"trade_date": "20240104"},
    ]
    connection = RecordingConnection(result_queue=[calendar_rows, calendar_rows, rows])

    result = PostgresDailyBarReader(connection).fetch_backtest_prices(
        ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
    )

    assert result["research_id"] == "research-001"
    assert result["requested_end_date"] == "2024-01-02"
    assert result["buffer_end_date"] == "2024-01-04"
    assert result["max_horizon"] == 2
    assert result["calendar_dates"] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert result["rows"][0]["close"] == 10.0
    assert set(result["rows"][0]) == {"date", "asset_id", "close", "source", "sync_batch_id"}
    assert connection.executed[0][1] == {"start_date": "20240102", "limit": 3}
    assert connection.executed[1][1] == {"start_date": "20240102", "end_date": "20240104"}


def test_fetch_backtest_prices_preserves_calendar_day_without_selected_asset_prices():
    rows = [
        make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
        make_daily_row(ts_code="000001.SZ", trade_date="20240104", close=Decimal("12.0")),
    ]
    full_calendar = [
        {"trade_date": "20240102"},
        {"trade_date": "20240103"},
        {"trade_date": "20240104"},
    ]
    connection = RecordingConnection(
        result_queue=[
            full_calendar,
            full_calendar,
            rows,
        ]
    )

    result = PostgresDailyBarReader(connection).fetch_backtest_prices(
        ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
    )

    assert result["calendar_dates"] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert {row["date"] for row in result["rows"]} == {"2024-01-02", "2024-01-04"}
    factor_date_index = result["calendar_dates"].index("2024-01-02")
    assert result["calendar_dates"][factor_date_index + 1] == "2024-01-03"
    buffer_sql, buffer_params = connection.executed[0]
    assert "SELECT DISTINCT trade_date" in buffer_sql
    assert "ts_code" not in buffer_sql
    assert buffer_params == {"start_date": "20240102", "limit": 3}
    calendar_sql, calendar_params = connection.executed[1]
    assert "SELECT DISTINCT trade_date" in calendar_sql
    assert "ts_code" not in calendar_sql
    assert calendar_params == {"start_date": "20240102", "end_date": "20240104"}


def test_fetch_backtest_prices_rejects_missing_buffer_calendar():
    connection = RecordingConnection(result_queue=[[{"trade_date": "20240102"}], []])

    with pytest.raises(ValueError, match="not enough trading days"):
        PostgresDailyBarReader(connection).fetch_backtest_prices(
            ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
        )


def test_fetch_backtest_prices_requires_requested_end_date_calendar_anchor():
    connection = RecordingConnection(
        result_queue=[
            [
                {"trade_date": "20240103"},
                {"trade_date": "20240104"},
                {"trade_date": "20240105"},
            ],
            [],
        ]
    )

    with pytest.raises(ValueError, match="calendar.*requested_end_date"):
        PostgresDailyBarReader(connection).fetch_backtest_prices(
            ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
        )
