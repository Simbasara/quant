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

        factor_input_payload, factor_input_issue = _read_artifact_payload(context, "factor_input")
        if factor_input_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_input_issue])
        factor_input_boundary_issue = _artifact_research_id_issue(context, factor_input_payload, "factor_input")
        if factor_input_boundary_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_input_boundary_issue])
        factor_input_rows_issue = _factor_input_rows_issue(factor_input_payload)
        if factor_input_rows_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_input_rows_issue])

        factor_values_payload, factor_values_issue = _read_artifact_payload(context, "factor_values")
        if factor_values_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_values_issue])
        factor_values_boundary_issue = _artifact_research_id_issue(context, factor_values_payload, "factor_values")
        if factor_values_boundary_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=[factor_values_boundary_issue])

        factor_input = FactorInputBundle.from_dict(factor_input_payload)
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


def _artifact_research_id_issue(
    context: AgentContext, payload: Mapping[str, Any], artifact_name: str
) -> ValidationIssue | None:
    if payload.get("research_id") != context.research_id:
        return _blocker(
            f"audit.{artifact_name}.research_id",
            f"{artifact_name} research_id must match current research_id",
        )
    return None


def _factor_input_rows_issue(payload: Mapping[str, Any]) -> ValidationIssue | None:
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows:
        return _blocker("audit.factor_input.rows", "factor_input rows must be a non-empty list")

    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            return _blocker(
                f"audit.factor_input.rows.{index}",
                "factor_input rows must contain row objects",
            )
    return None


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
