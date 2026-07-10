import json
from dataclasses import FrozenInstanceError

import pytest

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
        "evaluation_date": "",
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


def test_factor_input_bundle_serializes_and_round_trips_with_copied_payload():
    payload = {
        "schema_version": "1.0",
        "research_id": "research-001",
        "rows": [{"date": "2024-01-02", "asset_id": "000001.SZ", "close": 11.0}],
        "source": "postgres.fact_stock_daily",
        "field_availability": {"close": "2024-01-02"},
        "metadata": {"query": "daily_prices"},
    }

    bundle = FactorInputBundle.from_dict(payload)
    serialized = bundle.to_dict()

    assert serialized == payload
    assert bundle.rows_as_dicts() == payload["rows"]
    assert FactorInputBundle.from_dict(serialized).to_dict() == serialized

    payload["rows"][0]["close"] = 99.0
    payload["field_availability"]["close"] = "2099-01-01"
    payload["metadata"]["query"] = "changed"

    assert bundle.rows_as_dicts() == [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "close": 11.0}
    ]
    assert dict(bundle.field_availability) == {"close": "2024-01-02"}
    assert dict(bundle.metadata) == {"query": "daily_prices"}


def test_factor_input_bundle_accepts_research_id_and_metadata():
    source_metadata = {"dataset": "daily"}
    bundle = FactorInputBundle(
        research_id="research-001",
        metadata=source_metadata,
    )
    source_metadata["dataset"] = "changed"

    assert bundle.research_id == "research-001"
    assert dict(bundle.metadata) == {"dataset": "daily"}


def test_factor_input_bundle_is_frozen_with_immutable_mappings():
    bundle = FactorInputBundle(
        rows=[{"asset_id": "000001.SZ", "close": 11.0}],
        field_availability={"close": "2024-01-02"},
        metadata={"dataset": "daily"},
    )

    with pytest.raises(FrozenInstanceError):
        bundle.research_id = "changed"
    with pytest.raises(TypeError):
        bundle.rows[0]["close"] = 99.0
    with pytest.raises(TypeError):
        bundle.field_availability["close"] = "2099-01-01"
    with pytest.raises(TypeError):
        bundle.metadata["dataset"] = "changed"


def test_factor_input_bundle_copies_nested_input_containers():
    source_rows = [
        {
            "asset_id": "000001.SZ",
            "details": {"tags": ["liquid"], "limits": {"lower": 10.0}},
        }
    ]
    source_metadata = {"query": {"columns": ["close"], "filters": {"active": True}}}
    bundle = FactorInputBundle(rows=source_rows, metadata=source_metadata)

    source_rows[0]["details"]["tags"].append("changed")
    source_rows[0]["details"]["limits"]["lower"] = 0.0
    source_metadata["query"]["columns"].append("open")
    source_metadata["query"]["filters"]["active"] = False

    assert bundle.rows_as_dicts()[0]["details"] == {
        "tags": ["liquid"],
        "limits": {"lower": 10.0},
    }
    assert bundle.to_dict()["metadata"] == {
        "query": {"columns": ["close"], "filters": {"active": True}}
    }


def test_factor_input_bundle_nested_containers_are_immutable():
    bundle = FactorInputBundle(
        rows=[{"details": {"tags": ["liquid"]}}],
        metadata={"query": {"filters": {"active": True}}},
    )

    with pytest.raises(TypeError):
        bundle.rows[0]["details"]["tags"][0] = "changed"
    with pytest.raises(TypeError):
        bundle.metadata["query"]["filters"]["active"] = False


def test_factor_input_bundle_serialized_nested_containers_are_independent_and_json_safe():
    bundle = FactorInputBundle(
        rows=[{"details": {"tags": ["liquid"]}}],
        metadata={"query": {"columns": ("close",)}},
    )

    payload = bundle.to_dict()
    payload["rows"][0]["details"]["tags"].append("changed")
    payload["metadata"]["query"]["columns"].append("open")

    assert bundle.to_dict()["rows"][0]["details"]["tags"] == ["liquid"]
    assert bundle.to_dict()["metadata"]["query"]["columns"] == ["close"]
    json.dumps(bundle.to_dict())


def test_factor_input_bundle_from_dict_uses_safe_defaults_for_invalid_fields():
    assert FactorInputBundle.from_dict(None).to_dict() == {
        "schema_version": "1.0",
        "research_id": "",
        "rows": [],
        "source": "artifact",
        "field_availability": {},
        "metadata": {},
    }

    bundle = FactorInputBundle.from_dict(
        {
            "research_id": 123,
            "rows": "invalid",
            "source": None,
            "field_availability": [],
            "metadata": "invalid",
        }
    )

    assert bundle.to_dict() == {
        "schema_version": "1.0",
        "research_id": "",
        "rows": [],
        "source": "artifact",
        "field_availability": {},
        "metadata": {},
    }


def test_reserved_leakage_fields_are_explicit():
    assert RESERVED_LEAKAGE_FIELDS == frozenset(
        {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
    )
