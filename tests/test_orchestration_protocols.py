import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.schemas import ResearchConfigSchema, Severity, ValidationIssue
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


if __name__ == "__main__":
    unittest.main()
