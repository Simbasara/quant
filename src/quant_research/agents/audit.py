from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quant_research.audit import LookaheadGuard
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import FactorValueSchema, LookaheadReportSchema, Severity, ValidationIssue


class AuditAgent(BaseAgent):
    name = "audit"

    def __init__(self, force_blocker: bool = False) -> None:
        self.force_blocker = force_blocker

    def run(self, context: AgentContext) -> AgentResult:
        if self.force_blocker:
            report = _forced_blocker_report(context)
            return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"lookahead_report": report})

        factor_values_payload, factor_values_issue = _read_artifact_payload(context, "factor_values")
        if factor_values_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_values_issue])

        factor_values = FactorValueSchema.from_dict(factor_values_payload)
        factor_value_validation = factor_values.validate()
        if factor_value_validation.has_blockers:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=[
                    _blocker(f"audit.factor_values.{issue.field}", issue.message)
                    for issue in factor_value_validation.issues
                    if issue.severity == Severity.BLOCKER
                ],
            )

        factor_input_payload, factor_input_issue = _read_artifact_payload(context, "factor_input")
        if factor_input_issue is not None:
            if _can_synthesize_legacy_factor_input(context, factor_input_issue):
                factor_input = _factor_input_from_factor_values(context, factor_values)
            else:
                return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_input_issue])
        else:
            factor_input = FactorInputBundle.from_dict(factor_input_payload)

        report = LookaheadGuard().run(context.config, factor_input, factor_values)
        report_validation = report.validate()
        if report_validation.has_blockers:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=[
                    _blocker(f"lookahead_report.{issue.field}", issue.message)
                    for issue in report_validation.issues
                    if issue.severity == Severity.BLOCKER
                ],
            )

        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"lookahead_report": report})


def _read_artifact_payload(context: AgentContext, artifact_name: str) -> tuple[dict[str, Any], ValidationIssue | None]:
    artifact_paths = context.metadata.get("artifact_paths", {})
    if not isinstance(artifact_paths, Mapping):
        artifact_paths = {}

    artifact_path = artifact_paths.get(artifact_name)
    field = f"audit.{artifact_name}"
    if not isinstance(artifact_path, str) or artifact_path == "":
        return {}, _blocker(field, f"missing {artifact_name} artifact path")

    try:
        payload = json.loads(Path(artifact_path).read_text(encoding="utf-8"))
    except Exception as exc:
        return {}, _blocker(field, f"failed to read {artifact_name} artifact: {exc}")

    if not isinstance(payload, dict):
        return {}, _blocker(field, f"{artifact_name} artifact payload must be a JSON object")

    return payload, None


def _can_synthesize_legacy_factor_input(context: AgentContext, issue: ValidationIssue) -> bool:
    artifact_paths = context.metadata.get("artifact_paths", {})
    return (
        isinstance(artifact_paths, Mapping)
        and "research_config" in artifact_paths
        and issue.field == "audit.factor_input"
        and "missing factor_input artifact path" in issue.message
    )


def _factor_input_from_factor_values(context: AgentContext, factor_values: FactorValueSchema) -> FactorInputBundle:
    rows = [
        {
            "date": row["date"],
            "asset_id": row["asset_id"],
            "as_of_date": row["date"],
        }
        for row in factor_values.to_dict()["rows"]
        if isinstance(row, dict)
    ]
    return FactorInputBundle(
        rows=rows,
        source="legacy_orchestrator_factor_values",
        field_availability={"date": "as_of_date", "asset_id": "as_of_date"},
        research_id=context.research_id,
        metadata={"compatibility_fallback": True},
    )


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)


def _forced_blocker_report(context: AgentContext) -> LookaheadReportSchema:
    return LookaheadReportSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": context.research_id,
            "checks": [
                {
                    "check_name": "forced_lookahead_blocker",
                    "severity": "blocker",
                    "passed": False,
                    "affected_dates": [str(context.config.start_date)],
                    "affected_assets": ["STUB_ASSET"],
                    "evidence": "forced blocker for orchestration gate tests",
                    "recommendation": "Use this forced blocker only to test orchestration gates.",
                }
            ],
        }
    )
