import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import DataAgent, FactorAgent, ReportAgent, StatAgent
from quant_research.agents.audit import AuditAgent
from quant_research.agents.stubs import AuditAgent as StubAuditAgent, BacktestAgent as StubBacktestAgent
from quant_research.orchestration.protocols import AgentContext, AgentStatus
from quant_research.schemas import DataQualitySchema, FactorValueSchema, LookaheadReportSchema, ReportManifestSchema
from tests.test_orchestration_protocols import valid_config


class StubAgentTests(unittest.TestCase):
    def test_stub_agents_emit_expected_artifacts(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
                metadata={
                    "artifact_paths": {
                        "research_config": "artifacts/research-001/research_config.yaml",
                        "data_quality": "artifacts/research-001/data_quality.json",
                        "factor_values": "artifacts/research-001/factor_values.parquet",
                        "lookahead_report": "artifacts/research-001/lookahead_report.json",
                    }
                },
            )

            cases = (
                (DataAgent(), "data_quality", DataQualitySchema),
                (FactorAgent(), "factor_values", FactorValueSchema),
                (StubAuditAgent(), "lookahead_report", LookaheadReportSchema),
                (StubBacktestAgent(), "backtest_result", dict),
                (StatAgent(), "stat_test_result", dict),
                (ReportAgent(), "report_manifest", ReportManifestSchema),
            )

            for agent, artifact_key, expected_type in cases:
                with self.subTest(agent=agent.name):
                    result = agent.run(context)
                    artifact = result.artifacts[artifact_key]

                    self.assertEqual(result.status, AgentStatus.PASSED)
                    self.assertIsInstance(artifact, expected_type)
                    self.assertEqual(artifact.research_id if hasattr(artifact, "research_id") else artifact["research_id"], "research-001")
                    if hasattr(artifact, "validate"):
                        self.assertTrue(artifact.validate().passed)

            data_artifacts = DataAgent().run(context).artifacts
            self.assertTrue(data_artifacts["data_quality"].checks[0].evidence.startswith("stub=True"))
            self.assertIn("factor_input", data_artifacts)
            self.assertEqual(data_artifacts["factor_input"]["rows"][0]["asset_id"], "STUB_ASSET")
            self.assertTrue(FactorAgent().run(context).artifacts["factor_values"].rows[0].metadata["stub"])
            self.assertTrue(StubBacktestAgent().run(context).artifacts["backtest_result"]["stub"])
            self.assertTrue(StatAgent().run(context).artifacts["stat_test_result"]["stub"])
            self.assertTrue(ReportAgent().run(context).artifacts["report_manifest"].summary["stub"])

    def test_audit_agent_can_force_blocker_for_gate_tests(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
            )

            result = AuditAgent(force_blocker=True).run(context)
            report = result.artifacts["lookahead_report"]

            self.assertEqual(result.status, AgentStatus.PASSED)
            self.assertIsInstance(report, LookaheadReportSchema)
            self.assertTrue(report.validate().passed)
            self.assertEqual(report.checks[0].severity, "blocker")
            self.assertFalse(report.checks[0].passed)

    def test_data_agent_always_emits_factor_input(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
                metadata={"artifact_paths": {"research_config": "artifacts/research-001/research_config.json"}},
            )

            artifacts = DataAgent().run(context).artifacts

            self.assertIn("data_quality", artifacts)
            self.assertIn("factor_input", artifacts)
            self.assertEqual(artifacts["factor_input"]["rows"][0]["asset_id"], "STUB_ASSET")

    def test_report_agent_fallback_manifest_paths_match_json_artifacts(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
            )

            manifest = ReportAgent().run(context).artifacts["report_manifest"]

            self.assertTrue(manifest.config_path.endswith("research_config.json"))
            self.assertTrue(manifest.artifact_paths["factor_values"].endswith("factor_values.json"))


if __name__ == "__main__":
    unittest.main()
