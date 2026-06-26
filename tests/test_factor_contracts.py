from dataclasses import FrozenInstanceError

from quant_research.factors import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS


def test_factor_execution_context_is_serializable_and_frozen():
    context = FactorExecutionContext(
        research_id="research-001",
        start_date="2024-01-01",
        end_date="2024-12-31",
        frequency="1d",
        factor_name="close_to_open_return",
        module="tests.fixtures.sample_factors",
        function="close_to_open_return",
    )

    assert context.to_dict() == {
        "research_id": "research-001",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "frequency": "1d",
        "factor_name": "close_to_open_return",
        "module": "tests.fixtures.sample_factors",
        "function": "close_to_open_return",
    }

    try:
        context.research_id = "changed"
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("FactorExecutionContext must be frozen")


def test_factor_input_bundle_copies_rows_and_metadata():
    source_rows = [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0}]
    source_availability = {"open": "2024-01-02", "close": "2024-01-02"}

    bundle = FactorInputBundle(rows=source_rows, source="unit-test", field_availability=source_availability)
    source_rows[0]["close"] = 99.0
    source_availability["close"] = "2099-01-01"

    assert bundle.rows == ({"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},)
    assert bundle.source == "unit-test"
    assert dict(bundle.field_availability) == {"open": "2024-01-02", "close": "2024-01-02"}


def test_reserved_leakage_fields_are_explicit():
    assert RESERVED_LEAKAGE_FIELDS == frozenset(
        {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
    )
