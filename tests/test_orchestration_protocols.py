import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.schemas import ResearchConfigSchema, Severity, ValidationIssue
from quant_research.orchestration import ResearchRunState, RunStatus
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent


def valid_config() -> ResearchConfigSchema:
    return ResearchConfigSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "research_name": "Five day reversal",
            "hypothesis": "Recent losers mean revert over one week",
            "market": "cn_a",
            "universe": {"type": "index", "value": "000300.SH"},
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "frequency": "1d",
            "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
            "forward_returns": [1, 5, 20],
            "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
            "rebalance": {"frequency": "5d", "groups": 5},
            "neutralization": {"industry": True, "market_cap": False},
        }
    )


class ProtocolTests(unittest.TestCase):
    def test_agent_result_reports_blockers(self):
        result = AgentResult(
            stage="audit",
            status=AgentStatus.BLOCKED,
            issues=[
                ValidationIssue(
                    field="lookahead",
                    severity=Severity.BLOCKER,
                    message="future return leakage",
                )
            ],
        )

        self.assertTrue(result.has_blockers)
        self.assertEqual(result.to_dict()["status"], "blocked")

    def test_failed_agent_result_reports_blockers(self):
        result = AgentResult(stage="backtest", status=AgentStatus.FAILED)

        self.assertTrue(result.has_blockers)

    def test_agent_context_carries_run_inputs(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
                metadata={"seed": 7},
            )

            self.assertEqual(context.research_id, "research-001")
            self.assertEqual(context.metadata["seed"], 7)

    def test_agent_context_metadata_is_defensively_immutable(self):
        metadata = {"seed": 7}
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path("."),
            metadata=metadata,
        )

        metadata["seed"] = 11

        self.assertEqual(context.metadata["seed"], 7)
        with self.assertRaises(TypeError):
            context.metadata["seed"] = 13

    def test_agent_result_collections_are_defensively_immutable(self):
        artifacts = {"data_quality": {"passed": True}}
        issues = [
            ValidationIssue(
                field="coverage",
                severity=Severity.WARNING,
                message="low coverage",
            )
        ]
        result = AgentResult(
            stage="data",
            status=AgentStatus.PASSED,
            artifacts=artifacts,
            issues=issues,
        )

        artifacts["data_quality"] = {"passed": False}
        issues.append(
            ValidationIssue(
                field="lookahead",
                severity=Severity.BLOCKER,
                message="future data",
            )
        )

        self.assertEqual(result.artifacts["data_quality"], {"passed": True})
        self.assertEqual(len(result.issues), 1)
        with self.assertRaises(TypeError):
            result.artifacts["data_quality"] = {"passed": False}
        with self.assertRaises(AttributeError):
            result.issues.append(issues[1])

    def test_agent_result_to_dict_serializes_artifact_objects(self):
        class Artifact:
            def to_dict(self):
                return {"passed": True, "windows": (1, 5)}

        result = AgentResult(
            stage="data",
            status=AgentStatus.PASSED,
            artifacts={"quality": Artifact()},
        )

        self.assertEqual(result.to_dict()["artifacts"]["quality"], {"passed": True, "windows": [1, 5]})

    def test_base_agent_requires_run(self):
        class EmptyAgent(BaseAgent):
            name = "empty"

        with self.assertRaises(NotImplementedError):
            EmptyAgent().run(
                AgentContext(
                    research_id="research-001",
                    config=valid_config(),
                    artifact_root=Path("."),
                )
            )

    def test_run_state_records_completion_and_blockers(self):
        state = (
            ResearchRunState.created("research-001")
            .mark_running("data")
            .mark_stage_completed("data", "data_quality", "artifacts/research-001/data_quality.json")
            .mark_running("audit")
            .mark_blocked(stage="audit", field="lookahead", message="future leakage")
        )

        self.assertEqual(state.status, RunStatus.BLOCKED)
        self.assertEqual(state.blocked_stage, "audit")
        self.assertIsNone(state.current_stage)
        self.assertEqual(state.completed_stages, ("data",))
        self.assertEqual(state.artifact_paths["data_quality"], "artifacts/research-001/data_quality.json")
        self.assertEqual(state.blockers[0]["field"], "lookahead")
        self.assertEqual(state.blockers[0]["stage"], "audit")
        self.assertEqual(state.blockers[0]["message"], "future leakage")

    def test_run_state_serializes_failure(self):
        state = ResearchRunState.created("research-001").mark_running("factor").mark_failed("factor", "boom")

        self.assertEqual(state.status, RunStatus.FAILED)
        self.assertIsNone(state.current_stage)
        self.assertEqual(state.blocked_stage, "factor")
        self.assertEqual(state.to_dict()["error_message"], "boom")

    def test_run_state_defensively_copies_input_collections(self):
        completed_stages = ["data"]
        blockers = [{"stage": "audit", "field": "lookahead", "message": "future leakage"}]
        artifact_paths = {"data_quality": "artifacts/research-001/data_quality.json"}
        state = ResearchRunState(
            research_id="research-001",
            status=RunStatus.BLOCKED,
            completed_stages=completed_stages,
            blocked_stage="audit",
            blockers=blockers,
            artifact_paths=artifact_paths,
        )

        completed_stages.append("factor")
        blockers[0]["field"] = "changed"
        artifact_paths["data_quality"] = "changed.json"

        self.assertEqual(state.to_dict()["completed_stages"], ["data"])
        self.assertEqual(state.to_dict()["blockers"][0]["field"], "lookahead")
        self.assertEqual(
            state.to_dict()["artifact_paths"]["data_quality"],
            "artifacts/research-001/data_quality.json",
        )

    def test_run_state_exposes_immutable_audit_collections(self):
        state = (
            ResearchRunState.created("research-001")
            .mark_running("data")
            .mark_stage_completed("data", "data_quality", "artifacts/research-001/data_quality.json")
            .mark_blocked("audit", "lookahead", "future leakage")
        )

        with self.assertRaises(AttributeError):
            state.completed_stages.append("factor")
        with self.assertRaises(TypeError):
            state.artifact_paths["data_quality"] = "changed.json"
        with self.assertRaises(TypeError):
            state.blockers[0]["field"] = "changed"

        self.assertEqual(state.to_dict()["completed_stages"], ["data"])
        self.assertEqual(state.to_dict()["artifact_paths"]["data_quality"], "artifacts/research-001/data_quality.json")
        self.assertEqual(state.to_dict()["blockers"][0]["field"], "lookahead")

    def test_run_state_running_clears_terminal_metadata(self):
        state = (
            ResearchRunState.created("research-001")
            .mark_blocked("audit", "lookahead", "future leakage")
            .mark_failed("factor", "boom")
            .mark_running("report")
        )

        self.assertEqual(state.status, RunStatus.RUNNING)
        self.assertEqual(state.current_stage, "report")
        self.assertIsNone(state.blocked_stage)
        self.assertEqual(state.blockers, ())
        self.assertIsNone(state.error_message)

    def test_run_state_completed_clears_terminal_metadata(self):
        state = (
            ResearchRunState.created("research-001")
            .mark_blocked("audit", "lookahead", "future leakage")
            .mark_failed("factor", "boom")
            .mark_completed()
        )

        self.assertEqual(state.status, RunStatus.COMPLETED)
        self.assertIsNone(state.blocked_stage)
        self.assertEqual(state.blockers, ())
        self.assertIsNone(state.error_message)


if __name__ == "__main__":
    unittest.main()
