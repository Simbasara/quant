from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
from typing import Any

from quant_research.backtest import CrossSectionalBacktestEngine
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import BacktestPriceSchema, FactorValueSchema, LookaheadReportSchema, Severity, ValidationIssue


class BacktestAgent(BaseAgent):
    name = "backtest"

    def __init__(self, engine: CrossSectionalBacktestEngine | None = None) -> None:
        self.engine = engine or CrossSectionalBacktestEngine()

    def run(self, context: AgentContext) -> AgentResult:
        artifact_paths = context.metadata.get("artifact_paths", {})
        if not isinstance(artifact_paths, Mapping):
            artifact_paths = {}

        factor_values, issue = _load_schema_artifact(
            artifact_paths,
            "factor_values",
            FactorValueSchema,
            "backtest.factor_values",
            context.research_id,
        )
        if issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(issue,))

        backtest_prices, issue = _load_schema_artifact(
            artifact_paths,
            "backtest_prices",
            BacktestPriceSchema,
            "backtest.backtest_prices",
            context.research_id,
        )
        if issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(issue,))

        lookahead_report, issue = _load_schema_artifact(
            artifact_paths,
            "lookahead_report",
            LookaheadReportSchema,
            "backtest.lookahead_report",
            context.research_id,
        )
        if issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(issue,))

        blocker_issue = _lookahead_blocker(lookahead_report)
        if blocker_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(blocker_issue,))

        factor_name = _factor_name(factor_values)
        try:
            result = self.engine.run(
                research_id=context.research_id,
                factor_name=factor_name,
                forward_return_horizons=list(context.config.forward_returns),
                group_count=int(context.config.rebalance["groups"]),
                costs=dict(context.config.costs),
                factor_values=factor_values,
                backtest_prices=backtest_prices,
            )
        except Exception as error:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    ValidationIssue(
                        field="backtest.execution",
                        severity=Severity.BLOCKER,
                        message=f"{error.__class__.__name__}: {error}",
                    ),
                ),
            )

        validation = result.validate()
        if validation.has_blockers:
            first_issue = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    ValidationIssue(
                        field=f"backtest_result.{first_issue.field}",
                        severity=Severity.BLOCKER,
                        message=first_issue.message,
                    ),
                ),
            )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"backtest_result": result})


def _load_schema_artifact(
    artifact_paths: Mapping[str, Any],
    artifact_name: str,
    schema_cls: type,
    issue_field: str,
    expected_research_id: str,
) -> tuple[Any, ValidationIssue | None]:
    path = artifact_paths.get(artifact_name)
    if not isinstance(path, str) or not path:
        return None, _blocker(issue_field, f"missing {artifact_name} artifact path")
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as error:
        return None, _blocker(issue_field, f"failed to read {artifact_name}: {error.__class__.__name__}: {error}")
    artifact = schema_cls.from_dict(payload)
    validation = artifact.validate()
    if validation.has_blockers:
        first_issue = validation.issues[0]
        return None, _blocker(f"{issue_field}.{first_issue.field}", first_issue.message)
    if artifact.research_id != expected_research_id:
        return None, _blocker(
            f"{issue_field}.research_id",
            f"{artifact_name} research_id {artifact.research_id!r} does not match {expected_research_id!r}",
        )
    return artifact, None


def _lookahead_blocker(report: LookaheadReportSchema) -> ValidationIssue | None:
    for check in report.checks:
        if check.severity == Severity.BLOCKER.value and check.passed is False:
            return _blocker(f"lookahead.{check.check_name}", str(check.evidence))
    return None


def _factor_name(factor_values: FactorValueSchema) -> str:
    rows = factor_values.to_dict()["rows"]
    if rows and isinstance(rows[0].get("factor_name"), str):
        return rows[0]["factor_name"]
    return "python_factor"


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
