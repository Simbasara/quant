from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quant_research.orchestration.artifacts import ArtifactStore
from quant_research.orchestration.protocols import AgentContext, AgentResult, BaseAgent
from quant_research.orchestration.state import ResearchRunState
from quant_research.schemas import LookaheadReportSchema, ResearchConfigSchema, Severity, ValidationIssue

RUN_STATE_ARTIFACT = "run_state"
INVALID_RESEARCH_ID_STORAGE_NAME = "_invalid_research_id"


class ResearchOrchestrator:
    def __init__(
        self,
        artifact_root: str | Path,
        *,
        data_agent: BaseAgent | None = None,
        factor_agent: BaseAgent | None = None,
        audit_agent: BaseAgent | None = None,
        backtest_agent: BaseAgent | None = None,
        stat_agent: BaseAgent | None = None,
        report_agent: BaseAgent | None = None,
    ) -> None:
        from quant_research.agents import AuditAgent, BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent

        self.artifact_store = ArtifactStore(artifact_root)
        self.artifact_root = Path(artifact_root)
        self._agents: tuple[BaseAgent, ...] = (
            data_agent or DataAgent(),
            factor_agent or FactorAgent(),
            audit_agent or AuditAgent(),
            backtest_agent or BacktestAgent(),
            stat_agent or StatAgent(),
            report_agent or ReportAgent(),
        )

    def run(self, config: ResearchConfigSchema) -> ResearchRunState:
        state_research_id = config.research_id if isinstance(config.research_id, str) else str(config.research_id)
        state = ResearchRunState.created(state_research_id)
        storage_research_id = INVALID_RESEARCH_ID_STORAGE_NAME

        try:
            validation = config.validate()
            if validation.has_blockers:
                blocker = validation.issues[0]
                state = state.mark_blocked("config", blocker.field, blocker.message)
                return self._write_run_state(storage_research_id, state)

            try:
                self.artifact_store.artifact_path(config.research_id, RUN_STATE_ARTIFACT)
            except ValueError as error:
                state = state.mark_blocked("config", "research_id", str(error))
                return self._write_run_state(INVALID_RESEARCH_ID_STORAGE_NAME, state)

            storage_research_id = config.research_id
            config_path = self.artifact_store.write_json(storage_research_id, "research_config", config.to_dict())
            state = state.with_artifact("research_config", str(config_path))

            for agent in self._agents:
                stage = agent.name
                state = state.mark_running(stage)
                context = AgentContext(
                    research_id=config.research_id,
                    config=config,
                    artifact_root=self.artifact_root,
                    metadata={"artifact_paths": dict(state.artifact_paths)},
                )
                result = agent.run(context)
                state = state.with_non_blocking_issues(stage, result.issues)

                schema_blocker = self._schema_blocker(result)
                if schema_blocker is not None:
                    state = state.mark_blocked(stage, schema_blocker.field, schema_blocker.message)
                    return self._write_run_state(storage_research_id, state)

                state = self._write_result_artifacts(storage_research_id, state, result)

                lookahead_blocker = self._lookahead_blocker(result)
                if lookahead_blocker is not None:
                    state = state.mark_blocked(stage, lookahead_blocker.field, lookahead_blocker.message)
                    return self._write_run_state(storage_research_id, state)

                if result.has_blockers:
                    blocker = self._result_blocker(result)
                    state = state.mark_blocked(stage, blocker.field, blocker.message)
                    return self._write_run_state(storage_research_id, state)

                state = state.mark_stage_completed(stage)

            state = state.mark_completed()
            return self._write_run_state(storage_research_id, state)
        except Exception as error:
            stage = state.current_stage or "orchestrator"
            state = state.mark_failed(stage, str(error))
            return self._write_run_state(storage_research_id, state)

    def _write_result_artifacts(
        self, storage_research_id: str, state: ResearchRunState, result: AgentResult
    ) -> ResearchRunState:
        for artifact_name, artifact in result.artifacts.items():
            payload = _artifact_payload(artifact)
            path = self.artifact_store.write_json(storage_research_id, artifact_name, payload)
            state = state.with_artifact(artifact_name, str(path))
        return state

    def _write_run_state(self, storage_research_id: str, state: ResearchRunState) -> ResearchRunState:
        path = self.artifact_store.artifact_path(storage_research_id, RUN_STATE_ARTIFACT)
        state = state.with_artifact(RUN_STATE_ARTIFACT, str(path))
        self.artifact_store.write_json(storage_research_id, RUN_STATE_ARTIFACT, state.to_dict())
        return state

    def _schema_blocker(self, result: AgentResult) -> ValidationIssue | None:
        for artifact_name, artifact in result.artifacts.items():
            validate = getattr(artifact, "validate", None)
            if validate is None:
                continue
            validation = validate()
            if validation.has_blockers:
                issue = validation.issues[0]
                return ValidationIssue(
                    field=f"{artifact_name}.{issue.field}",
                    severity=Severity.BLOCKER,
                    message=issue.message,
                )
        return None

    def _lookahead_blocker(self, result: AgentResult) -> ValidationIssue | None:
        artifact = result.artifacts.get("lookahead_report")
        if not isinstance(artifact, LookaheadReportSchema):
            return None
        for check in artifact.checks:
            if check.severity == Severity.BLOCKER.value and check.passed is False:
                return ValidationIssue(
                    field=f"lookahead.{check.check_name}",
                    severity=Severity.BLOCKER,
                    message=str(check.evidence),
                )
        return None

    def _result_blocker(self, result: AgentResult) -> ValidationIssue:
        for issue in result.issues:
            if issue.severity == Severity.BLOCKER:
                return issue
        return ValidationIssue(
            field=result.stage,
            severity=Severity.BLOCKER,
            message=result.message or f"{result.stage} blocked",
        )

def _artifact_payload(artifact: Any) -> dict[str, Any]:
    if hasattr(artifact, "to_dict"):
        payload = artifact.to_dict()
    else:
        payload = artifact
    if not isinstance(payload, Mapping):
        raise TypeError("artifact payload must be a JSON object")
    return dict(payload)
