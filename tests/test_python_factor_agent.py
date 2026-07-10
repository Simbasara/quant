import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from quant_research.factors import FactorExecutionContext, FactorInputBundle, PythonFactorAgent
from quant_research.factors.loader import FactorFunctionLoadResult
from quant_research.orchestration import AgentContext, AgentStatus
from quant_research.schemas import FactorValueSchema, Severity
from tests.fixtures import sample_factors
from tests.fixtures.sample_factors import bad_shape_factor, close_to_open_return, missing_field_factor
from tests.test_research_orchestrator import valid_config

_DEFAULT_PARAMETERS = object()
_OMIT_PARAMETERS = object()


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


class _InjectedLoader:
    def __init__(self, factor_callable):
        self.factor_callable = factor_callable

    def load(self, module_name, function_name):
        del module_name, function_name
        return FactorFunctionLoadResult(callable=self.factor_callable)


def test_factor_context_returns_expected_context():
    assert factor_context().to_dict() == {
        "research_id": "research-001",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "frequency": "1d",
        "factor_name": "close_to_open_return",
        "module": "tests.fixtures.sample_factors",
        "function": "close_to_open_return",
        "evaluation_date": "",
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


def agent_context(tmpdir, function="close_to_open_return", parameters=_DEFAULT_PARAMETERS, metadata=None):
    config = valid_config()
    factor_config = {
        "module": "tests.fixtures.sample_factors",
        "function": function,
    }
    if parameters is _DEFAULT_PARAMETERS:
        factor_config["parameters"] = {}
    elif parameters is not _OMIT_PARAMETERS:
        factor_config["parameters"] = parameters
    config = type(config).from_dict(
        {
            **config.to_dict(),
            "factor": factor_config,
        }
    )
    return AgentContext(research_id="research-001", config=config, artifact_root=Path(tmpdir), metadata=metadata or {})


def write_factor_input_artifact(tmpdir, payload):
    path = Path(tmpdir) / "factor_input.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_python_factor_agent_emits_valid_factor_value_schema():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(agent_context(tmpdir))

    artifact = result.artifacts["factor_values"]
    assert result.status == AgentStatus.PASSED
    assert isinstance(artifact, FactorValueSchema)
    assert artifact.validate().passed
    assert [row.factor_value for row in artifact.rows] == [0.1, -0.05]


def test_python_factor_agent_loads_factor_input_artifact_when_bundle_is_omitted():
    with TemporaryDirectory() as tmpdir:
        artifact_path = write_factor_input_artifact(
            tmpdir,
            FactorInputBundle(rows=sample_rows(), source="data-agent", research_id="research-001").to_dict(),
        )
        result = PythonFactorAgent().run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    artifact = result.artifacts["factor_values"]
    assert result.status == AgentStatus.PASSED
    assert [row.factor_value for row in artifact.rows] == [0.1, -0.05]


def test_python_factor_agent_blocks_missing_factor_input_artifact_path_when_bundle_is_omitted():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent().run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input"
    assert "missing factor_input artifact" in result.issues[0].message


@pytest.mark.parametrize("factor_input_path", [123, ""])
def test_python_factor_agent_blocks_invalid_factor_input_artifact_path_when_bundle_is_omitted(factor_input_path):
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent().run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": factor_input_path}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input"
    assert "missing factor_input artifact" in result.issues[0].message


def test_python_factor_agent_blocks_missing_factor_input_artifact_file_when_bundle_is_omitted():
    with TemporaryDirectory() as tmpdir:
        missing_path = Path(tmpdir) / "missing-factor-input.json"
        result = PythonFactorAgent().run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(missing_path)}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input"
    assert "No such file" in result.issues[0].message or "not found" in result.issues[0].message


def test_python_factor_agent_blocks_malformed_factor_input_artifact_json_when_bundle_is_omitted():
    with TemporaryDirectory() as tmpdir:
        artifact_path = Path(tmpdir) / "factor_input.json"
        artifact_path.write_text("{malformed", encoding="utf-8")
        result = PythonFactorAgent().run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input"
    assert "JSON" in result.issues[0].message or "Expecting" in result.issues[0].message


def _row_ignoring_factor(*, rows, parameters, context):
    del rows, parameters
    return [
        {
            "date": "2024-01-02",
            "asset_id": "000001.SZ",
            "factor_name": context.factor_name,
            "factor_value": 1.0,
            "metadata": {},
        }
    ]


@pytest.mark.parametrize("payload", [{"source": "data-agent"}, {"rows": "invalid"}])
def test_python_factor_agent_blocks_factor_input_artifact_without_row_list(payload):
    with TemporaryDirectory() as tmpdir:
        artifact_path = write_factor_input_artifact(tmpdir, payload)
        result = PythonFactorAgent(loader=_InjectedLoader(_row_ignoring_factor)).run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field.startswith("factor.input.rows")
    assert "rows must be a list of row objects" in result.issues[0].message


def test_python_factor_agent_blocks_factor_input_artifact_with_non_object_row():
    with TemporaryDirectory() as tmpdir:
        artifact_path = write_factor_input_artifact(tmpdir, {"rows": [sample_rows()[0], "invalid"]})
        result = PythonFactorAgent(loader=_InjectedLoader(_row_ignoring_factor)).run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field.startswith("factor.input.rows")
    assert "rows must be a list of row objects" in result.issues[0].message


def test_python_factor_agent_uses_explicit_input_bundle_before_bad_artifact_path():
    with TemporaryDirectory() as tmpdir:
        artifact_path = write_factor_input_artifact(tmpdir, {"rows": "invalid"})
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    assert result.status == AgentStatus.PASSED
    assert [row.factor_value for row in result.artifacts["factor_values"].rows] == [0.1, -0.05]


def test_python_factor_agent_blocks_reserved_leakage_fields_from_factor_input_artifact():
    rows = [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0, "forward_return": 0.2}
    ]

    with TemporaryDirectory() as tmpdir:
        artifact_path = write_factor_input_artifact(tmpdir, FactorInputBundle(rows=rows).to_dict())
        result = PythonFactorAgent().run(
            agent_context(tmpdir, metadata={"artifact_paths": {"factor_input": str(artifact_path)}})
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input.forward_return"


def test_python_factor_agent_allows_omitted_parameters():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, parameters=_OMIT_PARAMETERS)
        )

    assert result.status == AgentStatus.PASSED
    assert [row.factor_value for row in result.artifacts["factor_values"].rows] == [0.1, -0.05]


def test_python_factor_agent_blocks_none_parameters():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, parameters=None)
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.parameters"
    assert "factor.parameters must be a dict" in result.issues[0].message


def test_python_factor_agent_blocks_scalar_parameters():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, parameters="invalid")
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.parameters"
    assert "factor.parameters must be a dict" in result.issues[0].message


def test_python_factor_agent_blocks_reserved_leakage_fields():
    rows = [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0, "forward_return": 0.2}
    ]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input.forward_return"


def test_python_factor_agent_blocks_invalid_return_shape():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, function="bad_shape_factor")
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.output"
    assert "list" in result.issues[0].message
    assert "evaluation_date '2024-01-02'" in result.issues[0].message


def test_python_factor_agent_blocks_callable_exception():
    rows = [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(
            agent_context(tmpdir, function="missing_field_factor")
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.execution"
    assert "KeyError" in result.issues[0].message
    assert "evaluation_date '2024-01-02'" in result.issues[0].message


def test_python_factor_agent_blocks_schema_invalid_rows():
    rows = [{"date": "2024-01-02", "asset_id": "", "open": 10.0, "close": 11.0}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field.startswith("factor_values.")


def test_python_factor_agent_blocks_non_json_serializable_factor_values():
    def non_serializable_metadata_factor(*, rows, parameters, context):
        del rows, parameters
        return [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": context.factor_name,
                "factor_value": 1.0,
                "metadata": {"bad": {"not-json"}},
            }
        ]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=sample_rows()),
            loader=_InjectedLoader(non_serializable_metadata_factor),
        ).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor_values.serialization"
    assert "JSON serializable" in result.issues[0].message or "serialization" in result.issues[0].message


def test_python_factor_agent_blocks_mixed_metadata_key_types_for_sorted_json():
    def mixed_key_metadata_factor(*, rows, parameters, context):
        del rows, parameters
        return [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": context.factor_name,
                "factor_value": 1.0,
                "metadata": {1: "int-key", "b": "str-key"},
            }
        ]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=sample_rows()),
            loader=_InjectedLoader(mixed_key_metadata_factor),
        ).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor_values.serialization"


def multi_date_rows():
    return [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-03", "asset_id": "000001.SZ", "open": 11.0, "close": 10.0},
    ]


def test_python_factor_agent_executes_with_point_in_time_prefix_rows():
    sample_factors.CALL_COUNTS.clear()
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=multi_date_rows()),
            loader=_InjectedLoader(sample_factors.point_in_time_close_to_open),
        ).run(agent_context(tmpdir, function="point_in_time_close_to_open"))

    assert result.status == AgentStatus.PASSED
    assert sample_factors.CALL_COUNTS == [
        {"evaluation_date": "2024-01-02", "row_dates": ["2024-01-02"]},
        {"evaluation_date": "2024-01-03", "row_dates": ["2024-01-02", "2024-01-03"]},
    ]
    assert [row.date for row in result.artifacts["factor_values"].rows] == ["2024-01-02", "2024-01-03"]
    assert all(row.metadata["execution_mode"] == "point_in_time_prefix" for row in result.artifacts["factor_values"].rows)


def test_python_factor_agent_blocks_future_output_date():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=multi_date_rows()[:1]),
            loader=_InjectedLoader(sample_factors.future_date_factor),
        ).run(agent_context(tmpdir, function="future_date_factor"))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.output.date"
    assert "evaluation_date" in result.issues[0].message


def test_python_factor_agent_blocks_invalid_factor_output_metadata():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=sample_rows()),
            loader=_InjectedLoader(sample_factors.invalid_metadata_factor),
        ).run(agent_context(tmpdir, function="invalid_metadata_factor"))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor_values.rows[0].metadata"


def test_python_factor_agent_blocks_non_string_input_date():
    rows = [{"date": 20240102, "asset_id": "000001.SZ", "open": 10.0, "close": 11.0}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.input.rows.0.date"
    assert "ISO date" in result.issues[0].message


def test_python_factor_agent_blocks_invalid_iso_input_date():
    rows = [{"date": "2024-02-30", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.input.rows.0.date"
    assert "ISO date" in result.issues[0].message
