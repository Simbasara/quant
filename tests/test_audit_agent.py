from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import AuditAgent
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentStatus
from quant_research.schemas import LookaheadReportSchema
from tests.test_orchestration_protocols import valid_config


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def _context(tmpdir: str, artifact_paths: dict[str, str]) -> AgentContext:
    return AgentContext(
        research_id="research-001",
        config=valid_config(),
        artifact_root=Path(tmpdir),
        metadata={"artifact_paths": artifact_paths},
    )


def _factor_input_payload() -> dict[str, object]:
    return FactorInputBundle(
        research_id="research-001",
        source="test",
        field_availability={
            "date": "as_of_date",
            "asset_id": "as_of_date",
            "open": "as_of_date",
            "close": "as_of_date",
        },
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            }
        ],
    ).to_dict()


def _factor_values_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "research_id": "research-001",
        "rows": [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ],
    }


def test_audit_agent_reads_artifacts_and_emits_real_lookahead_report():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        _write_json(factor_input_path, _factor_input_payload())
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        report = result.artifacts["lookahead_report"]

        assert result.status == AgentStatus.PASSED
        assert isinstance(report, LookaheadReportSchema)
        assert report.validate().passed
        assert report.checks[0].check_name == "input_as_of_date_present"


def test_audit_agent_blocks_missing_factor_input_path():
    with TemporaryDirectory() as tmpdir:
        factor_values_path = Path(tmpdir) / "factor_values.json"
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input"
        assert "missing factor_input artifact path" in result.issues[0].message


def test_audit_agent_blocks_missing_factor_input_path_even_with_research_config_artifact():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        research_config_path = artifact_root / "research_config.json"
        factor_values_path = artifact_root / "factor_values.json"
        _write_json(research_config_path, valid_config().to_dict())
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "research_config": str(research_config_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input"
        assert "missing factor_input artifact path" in result.issues[0].message


def test_audit_agent_blocks_unreadable_factor_values_path():
    with TemporaryDirectory() as tmpdir:
        factor_input_path = Path(tmpdir) / "factor_input.json"
        _write_json(factor_input_path, _factor_input_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(Path(tmpdir) / "missing_factor_values.json"),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_values"
        assert "failed to read factor_values artifact" in result.issues[0].message


def test_audit_agent_blocks_invalid_factor_values_schema_with_prefixed_issue():
    with TemporaryDirectory() as tmpdir:
        factor_input_path = Path(tmpdir) / "factor_input.json"
        factor_values_path = Path(tmpdir) / "factor_values.json"
        _write_json(factor_input_path, _factor_input_payload())
        _write_json(
            factor_values_path,
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "factor_name": "close_to_open_return",
                        "factor_value": "bad",
                        "metadata": {},
                    }
                ],
            },
        )

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_values.rows[0].factor_value"


def test_audit_agent_returns_passed_when_lookahead_report_contains_failed_blocker_check():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_input_payload = _factor_input_payload()
        del factor_input_payload["rows"][0]["as_of_date"]
        _write_json(factor_input_path, factor_input_payload)
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        report = result.artifacts["lookahead_report"]

        assert result.status == AgentStatus.PASSED
        assert report.checks[0].check_name == "input_as_of_date_present"
        assert report.checks[0].severity == "blocker"
        assert report.checks[0].passed is False


def test_audit_agent_blocks_mismatched_factor_input_research_id():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_input_payload = _factor_input_payload()
        factor_input_payload["research_id"] = "other-research"
        _write_json(factor_input_path, factor_input_payload)
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input.research_id"


def test_audit_agent_blocks_mismatched_factor_values_research_id():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_values_payload = _factor_values_payload()
        factor_values_payload["research_id"] = "other-research"
        _write_json(factor_input_path, _factor_input_payload())
        _write_json(factor_values_path, factor_values_payload)

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_values.research_id"


def test_audit_agent_blocks_missing_factor_input_rows():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_input_payload = _factor_input_payload()
        del factor_input_payload["rows"]
        _write_json(factor_input_path, factor_input_payload)
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input.rows"


def test_audit_agent_blocks_non_list_factor_input_rows():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_input_payload = _factor_input_payload()
        factor_input_payload["rows"] = {"date": "2024-01-02"}
        _write_json(factor_input_path, factor_input_payload)
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input.rows"


def test_audit_agent_blocks_non_object_factor_input_row():
    with TemporaryDirectory() as tmpdir:
        artifact_root = Path(tmpdir)
        factor_input_path = artifact_root / "factor_input.json"
        factor_values_path = artifact_root / "factor_values.json"
        factor_input_payload = _factor_input_payload()
        factor_input_payload["rows"] = ["not-a-row-object"]
        _write_json(factor_input_path, factor_input_payload)
        _write_json(factor_values_path, _factor_values_payload())

        result = AuditAgent().run(
            _context(
                tmpdir,
                {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                },
            )
        )

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input.rows.0"


def test_audit_agent_force_blocker_returns_valid_report():
    with TemporaryDirectory() as tmpdir:
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path(tmpdir),
        )

        result = AuditAgent(force_blocker=True).run(context)
        report = result.artifacts["lookahead_report"]

        assert result.status == AgentStatus.PASSED
        assert isinstance(report, LookaheadReportSchema)
        assert report.validate().passed
        assert report.checks[0].check_name == "forced_lookahead_blocker"
        assert report.checks[0].severity == "blocker"
        assert report.checks[0].passed is False
