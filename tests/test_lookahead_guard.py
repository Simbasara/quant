from __future__ import annotations

from datetime import date, datetime

from quant_research.audit import LookaheadGuard
from quant_research.factors import FactorInputBundle
from quant_research.schemas import FactorValueSchema, ResearchConfigSchema


def _config(**overrides):
    payload = {
        "schema_version": "1.0",
        "research_id": "research-001",
        "research_name": "Five day reversal",
        "hypothesis": "Recent losers mean revert over one week",
        "market": "cn_a",
        "universe": {"type": "index", "value": "000300.SH"},
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "frequency": "1d",
        "factor": {
            "module": "tests.fixtures.sample_factors",
            "function": "close_to_open_return",
            "parameters": {},
        },
        "forward_returns": [1, 5, 20],
        "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
        "rebalance": {"frequency": "5d", "groups": 5},
        "neutralization": {"industry": True, "market_cap": False},
    }
    payload.update(overrides)
    return ResearchConfigSchema.from_dict(payload)


def _factor_values(rows):
    return FactorValueSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "rows": rows,
        }
    )


def _check(report, check_name):
    matches = [check for check in report.checks if check.check_name == check_name]
    assert len(matches) == 1
    return matches[0]


def test_lookahead_guard_passes_clean_daily_price_inputs_with_membership_warning():
    factor_input = FactorInputBundle(
        research_id="research-001",
        source="postgres.fact_stock_daily",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            },
            {
                "date": "2024-01-02",
                "asset_id": "000002.SZ",
                "open": 20.0,
                "close": 19.0,
                "as_of_date": "2024-01-02",
            },
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            },
            {
                "date": "2024-01-02",
                "asset_id": "000002.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": -0.05,
                "metadata": {},
            },
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)

    assert report.validate().passed
    assert report.research_id == "research-001"
    assert _check(report, "input_as_of_date_present").passed is True
    assert _check(report, "input_as_of_date_not_future").passed is True
    assert _check(report, "reserved_leakage_fields_absent").passed is True
    assert _check(report, "factor_output_dates_in_window").passed is True
    assert _check(report, "factor_output_assets_in_input").passed is True
    membership = _check(report, "historical_membership_reconstruction")
    assert membership.severity == "warning"
    assert membership.passed is True
    assert "current index membership" in membership.evidence


def test_lookahead_guard_blocks_missing_as_of_date():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_present")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2024-01-02"]
    assert check.affected_assets == ["000001.SZ"]
    assert "missing as_of_date" in check.evidence


def test_lookahead_guard_blocks_missing_as_of_date_without_identifiers():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": 20240102,
                "asset_id": 1,
                "open": 10.0,
                "close": 11.0,
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_present")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == []
    assert check.affected_assets == []
    assert "missing as_of_date" in check.evidence
    assert "unknown date" in check.evidence
    assert "unknown asset" in check.evidence


def test_lookahead_guard_rejects_datetime_as_of_date_without_crashing():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": datetime(2024, 1, 3, 9, 30),
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_present")

    assert report.validate().passed
    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2024-01-02"]
    assert check.affected_assets == ["000001.SZ"]
    assert "invalid ISO as_of_date" in check.evidence


def test_lookahead_guard_blocks_future_as_of_date():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-03",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_not_future")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2024-01-02"]
    assert check.affected_assets == ["000001.SZ"]
    assert "as_of_date after factor date" in check.evidence


def test_lookahead_guard_blocks_future_as_of_date_without_identifiers():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": date(2024, 1, 2),
                "asset_id": 1,
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-03",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_not_future")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == []
    assert check.affected_assets == []
    assert "as_of_date after factor date" in check.evidence


def test_lookahead_guard_blocks_reserved_leakage_fields():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
                "forward_return": 0.2,
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "reserved_leakage_fields_absent")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_assets == ["000001.SZ"]
    assert "forward_return" in check.evidence


def test_lookahead_guard_blocks_factor_output_outside_config_window():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2025-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "factor_output_dates_in_window")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2025-01-02"]
    assert "outside configured research window" in check.evidence


def test_lookahead_guard_blocks_factor_output_assets_not_in_input():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000999.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "factor_output_assets_in_input")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_assets == ["000999.SZ"]
    assert "missing from factor input" in check.evidence
