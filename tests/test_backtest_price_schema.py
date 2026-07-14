import math

from quant_research.schemas import BacktestPriceSchema


def valid_payload():
    return {
        "schema_version": "1.0",
        "research_id": "research-001",
        "start_date": "2024-01-02",
        "requested_end_date": "2024-01-03",
        "buffer_end_date": "2024-01-05",
        "max_horizon": 2,
        "calendar_dates": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
        "rows": [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "close": 10.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
            {
                "date": "2024-01-03",
                "asset_id": "000001.SZ",
                "close": 11.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
            {
                "date": "2024-01-04",
                "asset_id": "000001.SZ",
                "close": 12.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
        ],
    }


def fields_for(payload):
    return {issue.field for issue in BacktestPriceSchema.from_dict(payload).validate().issues}


def test_backtest_price_schema_round_trips_valid_payload():
    schema = BacktestPriceSchema.from_dict(valid_payload())

    assert schema.validate().passed
    assert schema.to_dict() == valid_payload()


def test_backtest_price_schema_blocks_bad_calendar():
    payload = {**valid_payload(), "calendar_dates": ["2024-01-03", "2024-01-02", "2024-01-02"]}

    fields = fields_for(payload)

    assert "calendar_dates" in fields


def test_backtest_price_schema_blocks_bad_prices():
    for value in (0.0, -1.0, math.inf, math.nan, "10.0", True):
        payload = valid_payload()
        payload["rows"][0] = {**payload["rows"][0], "close": value}

        assert "rows[0].close" in fields_for(payload)


def test_backtest_price_schema_blocks_invalid_dates_and_horizon():
    payload = {
        **valid_payload(),
        "start_date": "2024-01-04",
        "requested_end_date": "2024-01-03",
        "buffer_end_date": "2024-01-01",
        "max_horizon": 0,
    }

    fields = fields_for(payload)

    assert "date_range" in fields
    assert "buffer_end_date" in fields
    assert "max_horizon" in fields


def test_backtest_price_schema_blocks_empty_rows():
    payload = {**valid_payload(), "rows": []}

    assert "rows" in fields_for(payload)


def test_backtest_price_schema_blocks_duplicate_date_asset_rows():
    payload = valid_payload()
    payload["rows"].append(dict(payload["rows"][0]))

    assert "rows[3]" in fields_for(payload)


def test_backtest_price_schema_blocks_row_date_outside_calendar():
    payload = valid_payload()
    payload["rows"][0] = {**payload["rows"][0], "date": "2024-01-01"}

    assert "rows[0].date" in fields_for(payload)


def test_backtest_price_schema_requires_requested_end_date_in_calendar():
    payload = valid_payload()
    payload["calendar_dates"].remove(payload["requested_end_date"])

    assert "requested_end_date" in fields_for(payload)


def test_backtest_price_schema_requires_buffer_end_date_in_calendar():
    payload = valid_payload()
    payload["calendar_dates"].remove(payload["buffer_end_date"])

    assert "buffer_end_date" in fields_for(payload)


def test_backtest_price_schema_allows_non_trading_start_date():
    payload = {**valid_payload(), "start_date": "2024-01-01"}

    assert BacktestPriceSchema.from_dict(payload).validate().passed
