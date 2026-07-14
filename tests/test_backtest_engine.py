import pytest

from quant_research.backtest import CrossSectionalBacktestEngine
from quant_research.schemas import BacktestPriceSchema, FactorValueSchema


def factor_values():
    return FactorValueSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "rows": [
                {"date": "2024-01-02", "asset_id": "A", "factor_name": "toy", "factor_value": 1.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "B", "factor_name": "toy", "factor_value": 2.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "C", "factor_name": "toy", "factor_value": 3.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "D", "factor_name": "toy", "factor_value": 4.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "A", "factor_name": "toy", "factor_value": 4.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "B", "factor_name": "toy", "factor_value": 3.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "C", "factor_name": "toy", "factor_value": 2.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "D", "factor_name": "toy", "factor_value": 1.0, "metadata": {}},
            ],
        }
    )


def backtest_prices():
    closes = {
        ("2024-01-02", "A"): 10.0, ("2024-01-02", "B"): 10.0, ("2024-01-02", "C"): 10.0, ("2024-01-02", "D"): 10.0,
        ("2024-01-03", "A"): 11.0, ("2024-01-03", "B"): 12.0, ("2024-01-03", "C"): 13.0, ("2024-01-03", "D"): 14.0,
        ("2024-01-04", "A"): 12.0, ("2024-01-04", "B"): 12.0, ("2024-01-04", "C"): 12.0, ("2024-01-04", "D"): 12.0,
    }
    rows = [
        {"date": date, "asset_id": asset, "close": close, "source": "fixture", "sync_batch_id": "batch"}
        for (date, asset), close in sorted(closes.items())
    ]
    return BacktestPriceSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "start_date": "2024-01-02",
            "requested_end_date": "2024-01-03",
            "buffer_end_date": "2024-01-04",
            "max_horizon": 1,
            "calendar_dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "rows": rows,
        }
    )


def test_engine_computes_ic_groups_dual_long_short_coverage_and_turnover():
    result = CrossSectionalBacktestEngine().run(
        research_id="research-001",
        factor_name="toy",
        forward_return_horizons=[1],
        group_count=2,
        costs={"commission_bps": 3.0, "slippage_bps": 5.0},
        factor_values=factor_values(),
        backtest_prices=backtest_prices(),
    )

    payload = result.to_dict()
    assert result.validate().passed
    assert payload["forward_return_horizons"] == [1]
    assert payload["ic_series"][0]["date"] == "2024-01-02"
    assert payload["ic_series"][0]["value"] == pytest.approx(1.0)
    assert payload["rank_ic_series"][0]["value"] == pytest.approx(1.0)
    assert payload["group_returns"][0] == {"date": "2024-01-02", "horizon": 1, "group": 1, "return": 0.15, "asset_count": 2}
    assert payload["group_returns"][1] == {"date": "2024-01-02", "horizon": 1, "group": 2, "return": 0.35, "asset_count": 2}
    assert {"date": "2024-01-02", "horizon": 1, "return": 0.2, "long_group": 2, "short_group": 1} in payload["long_short_returns"]
    assert {"date": "2024-01-02", "horizon": 1, "return": -0.2, "long_group": 1, "short_group": 2} in payload["long_short_returns"]
    assert payload["coverage"][0] == {"date": "2024-01-02", "asset_count": 4, "factor_count": 4, "coverage": 1.0}
    assert any(row["portfolio"] == "high_minus_low" for row in payload["turnover"])
    assert payload["assumptions"]["price_rule"] == "close_to_forward_close"
    assert payload["assumptions"]["cost_application"] == "gross_returns_only"
    assert payload["warnings"]


def test_engine_blocks_when_no_forward_pairs_exist():
    prices = BacktestPriceSchema.from_dict({**backtest_prices().to_dict(), "rows": backtest_prices().to_dict()["rows"][:4]})

    with pytest.raises(ValueError, match="no valid forward return pairs"):
        CrossSectionalBacktestEngine().run(
            research_id="research-001",
            factor_name="toy",
            forward_return_horizons=[1],
            group_count=2,
            costs={},
            factor_values=factor_values(),
            backtest_prices=prices,
        )


def multi_horizon_prices():
    payload = backtest_prices().to_dict()
    payload["max_horizon"] = 2
    payload["buffer_end_date"] = "2024-01-05"
    payload["calendar_dates"] = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    payload["rows"].extend(
        [
            {"date": "2024-01-05", "asset_id": "A", "close": 13.0, "source": "fixture", "sync_batch_id": "batch"},
            {"date": "2024-01-05", "asset_id": "B", "close": 13.0, "source": "fixture", "sync_batch_id": "batch"},
            {"date": "2024-01-05", "asset_id": "C", "close": 13.0, "source": "fixture", "sync_batch_id": "batch"},
            {"date": "2024-01-05", "asset_id": "D", "close": 13.0, "source": "fixture", "sync_batch_id": "batch"},
        ]
    )
    return BacktestPriceSchema.from_dict(payload)


def test_engine_turnover_uses_one_rebalance_sequence_per_date_across_horizons():
    result = CrossSectionalBacktestEngine().run(
        research_id="research-001",
        factor_name="toy",
        forward_return_horizons=[1, 2],
        group_count=2,
        costs={},
        factor_values=factor_values(),
        backtest_prices=multi_horizon_prices(),
    )

    turnover = result.to_dict()["turnover"]
    assert turnover == [
        {"date": "2024-01-03", "portfolio": "high_minus_low", "value": 2.0},
        {"date": "2024-01-03", "portfolio": "low_minus_high", "value": 2.0},
    ]
    assert result.to_dict()["summary_metrics"]["high_minus_low.turnover_mean"] == 2.0
    assert result.to_dict()["summary_metrics"]["low_minus_high.turnover_mean"] == 2.0


def constant_factor_values():
    payload = factor_values().to_dict()
    for row in payload["rows"]:
        row["factor_value"] = 1.0
    return FactorValueSchema.from_dict(payload)


def test_engine_blocks_when_all_cross_sections_have_undefined_ic():
    with pytest.raises(ValueError, match="no valid IC or Rank IC samples"):
        CrossSectionalBacktestEngine().run(
            research_id="research-001",
            factor_name="toy",
            forward_return_horizons=[1],
            group_count=2,
            costs={},
            factor_values=constant_factor_values(),
            backtest_prices=backtest_prices(),
        )


def mixed_factor_values():
    payload = factor_values().to_dict()
    payload["rows"].extend(
        [
            {**row, "factor_name": "other", "factor_value": -float(row["factor_value"])}
            for row in payload["rows"]
        ]
    )
    return FactorValueSchema.from_dict(payload)


def test_engine_uses_only_the_requested_factor_rows():
    engine = CrossSectionalBacktestEngine()
    expected = engine.run(
        research_id="research-001",
        factor_name="toy",
        forward_return_horizons=[1],
        group_count=2,
        costs={},
        factor_values=factor_values(),
        backtest_prices=backtest_prices(),
    )
    actual = engine.run(
        research_id="research-001",
        factor_name="toy",
        forward_return_horizons=[1],
        group_count=2,
        costs={},
        factor_values=mixed_factor_values(),
        backtest_prices=backtest_prices(),
    )

    assert actual.to_dict() == expected.to_dict()


def duplicate_factor_values():
    payload = factor_values().to_dict()
    payload["rows"].append(dict(payload["rows"][0]))
    return FactorValueSchema.from_dict(payload)


def test_engine_blocks_duplicate_selected_factor_rows():
    with pytest.raises(ValueError, match="duplicate factor rows"):
        CrossSectionalBacktestEngine().run(
            research_id="research-001",
            factor_name="toy",
            forward_return_horizons=[1],
            group_count=2,
            costs={},
            factor_values=duplicate_factor_values(),
            backtest_prices=backtest_prices(),
        )


@pytest.mark.parametrize("invalid_value", [float("nan"), float("inf"), float("-inf")])
def test_engine_blocks_non_finite_selected_factor_values(invalid_value):
    payload = factor_values().to_dict()
    payload["rows"][0]["factor_value"] = invalid_value

    with pytest.raises(ValueError, match="non-finite factor value"):
        CrossSectionalBacktestEngine().run(
            research_id="research-001",
            factor_name="toy",
            forward_return_horizons=[1],
            group_count=2,
            costs={},
            factor_values=FactorValueSchema.from_dict(payload),
            backtest_prices=backtest_prices(),
        )
