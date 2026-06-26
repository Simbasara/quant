import pytest

from quant_research.factors import FactorExecutionContext
from tests.fixtures.sample_factors import bad_shape_factor, close_to_open_return, missing_field_factor


def factor_context() -> FactorExecutionContext:
    return FactorExecutionContext(
        research_id="research-001",
        start_date="2024-01-01",
        end_date="2024-12-31",
        frequency="1d",
        factor_name="close_to_open_return",
        module="tests.fixtures.sample_factors",
        function="close_to_open_return",
    )


def sample_rows():
    return [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-02", "asset_id": "000002.SZ", "open": 20.0, "close": 19.0},
    ]


def test_factor_context_returns_expected_context():
    assert factor_context().to_dict() == {
        "research_id": "research-001",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "frequency": "1d",
        "factor_name": "close_to_open_return",
        "module": "tests.fixtures.sample_factors",
        "function": "close_to_open_return",
    }


def test_sample_rows_returns_expected_rows():
    assert sample_rows() == [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-02", "asset_id": "000002.SZ", "open": 20.0, "close": 19.0},
    ]


def test_close_to_open_fixture_returns_factor_rows():
    rows = close_to_open_return(rows=sample_rows(), parameters={}, context=factor_context())

    assert rows == [
        {
            "date": "2024-01-02",
            "asset_id": "000001.SZ",
            "factor_name": "close_to_open_return",
            "factor_value": 0.1,
            "metadata": {
                "dependencies": ["open", "close"],
                "source": "python_factor_agent_fixture",
                "research_id": "research-001",
            },
        },
        {
            "date": "2024-01-02",
            "asset_id": "000002.SZ",
            "factor_name": "close_to_open_return",
            "factor_value": -0.05,
            "metadata": {
                "dependencies": ["open", "close"],
                "source": "python_factor_agent_fixture",
                "research_id": "research-001",
            },
        },
    ]


def test_missing_field_fixture_raises_key_error():
    with pytest.raises(KeyError, match="close"):
        missing_field_factor(
            rows=[{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0}],
            parameters={},
            context=factor_context(),
        )


def test_bad_shape_fixture_returns_invalid_shape():
    assert bad_shape_factor(rows=sample_rows(), parameters={}, context=factor_context()) == {"invalid": "shape"}
