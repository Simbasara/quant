from __future__ import annotations

from collections.abc import Mapping

from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import DataQualitySchema, FactorValueSchema, LookaheadReportSchema, ReportManifestSchema

SCHEMA_VERSION = "1.0"
NOT_FOR_RESEARCH_USE = "not_for_research_use"


class DataAgent(BaseAgent):
    name = "data"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = DataQualitySchema.from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "research_id": context.research_id,
                "checks": [
                    {
                        "check_name": "stub_data_quality",
                        "severity": "info",
                        "passed": True,
                        "affected_dates": [],
                        "affected_assets": [],
                        "evidence": "stub=True; not_for_research_use",
                        "recommendation": "Replace DataAgent with Tushare-backed data validation before research use.",
                    }
                ],
            }
        )
        factor_input = FactorInputBundle(
            rows=[
                {
                    "date": str(context.config.start_date),
                    "asset_id": "STUB_ASSET",
                    "open": 1.0,
                    "close": 1.0,
                    "as_of_date": str(context.config.start_date),
                }
            ],
            source="stub",
            field_availability={
                "date": "as_of_date",
                "asset_id": "as_of_date",
                "open": "as_of_date",
                "close": "as_of_date",
            },
            research_id=context.research_id,
            metadata={"stub": True, "note": NOT_FOR_RESEARCH_USE},
        )
        artifacts = {"data_quality": artifact}
        if _should_emit_factor_input_artifact(context):
            artifacts["factor_input"] = factor_input.to_dict()
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts=artifacts)


class FactorAgent(BaseAgent):
    name = "factor"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = FactorValueSchema.from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "research_id": context.research_id,
                "rows": [
                    {
                        "date": str(context.config.start_date),
                        "asset_id": "STUB_ASSET",
                        "factor_name": "stub_factor",
                        "factor_value": 0.0,
                        "metadata": {"stub": True, "note": NOT_FOR_RESEARCH_USE},
                    }
                ],
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})


def _should_emit_factor_input_artifact(context: AgentContext) -> bool:
    artifact_paths = context.metadata.get("artifact_paths", {})
    return not (isinstance(artifact_paths, Mapping) and set(artifact_paths) == {"research_config"})


class AuditAgent(BaseAgent):
    name = "audit"

    def __init__(self, force_blocker: bool = False) -> None:
        self.force_blocker = force_blocker

    def run(self, context: AgentContext) -> AgentResult:
        artifact = LookaheadReportSchema.from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "research_id": context.research_id,
                "checks": [
                    {
                        "check_name": "stub_lookahead_gate",
                        "severity": "blocker" if self.force_blocker else "info",
                        "passed": not self.force_blocker,
                        "affected_dates": [str(context.config.start_date)] if self.force_blocker else [],
                        "affected_assets": ["STUB_ASSET"] if self.force_blocker else [],
                        "evidence": "stub=True; forced blocker for gate tests"
                        if self.force_blocker
                        else "stub=True; not_for_research_use",
                        "recommendation": "Use this forced blocker only to test orchestration gates."
                        if self.force_blocker
                        else "Replace AuditAgent with real lookahead checks before research use.",
                    }
                ],
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"lookahead_report": artifact})


class BacktestAgent(BaseAgent):
    name = "backtest"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = {
            "schema_version": SCHEMA_VERSION,
            "research_id": context.research_id,
            "stub": True,
            "metrics": {
                "ic": 0.0,
                "rank_ic": 0.0,
                "long_short_return": 0.0,
                "note": NOT_FOR_RESEARCH_USE,
            },
        }
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"backtest_result": artifact})


class StatAgent(BaseAgent):
    name = "stat"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = {
            "schema_version": SCHEMA_VERSION,
            "research_id": context.research_id,
            "stub": True,
            "tests": [
                {
                    "method": "stub_ic_t_test",
                    "statistic": 0.0,
                    "p_value": 1.0,
                    "interpretation": NOT_FOR_RESEARCH_USE,
                }
            ],
        }
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"stat_test_result": artifact})


class ReportAgent(BaseAgent):
    name = "report"

    def run(self, context: AgentContext) -> AgentResult:
        artifact_paths = dict(context.metadata.get("artifact_paths", {}))
        markdown_path = artifact_paths.get("research_report", str(context.artifact_root / context.research_id / "research_report.md"))
        config_path = artifact_paths.get("research_config", str(context.artifact_root / context.research_id / "research_config.json"))
        artifact_paths.setdefault("data_quality", str(context.artifact_root / context.research_id / "data_quality.json"))
        artifact_paths.setdefault("factor_values", str(context.artifact_root / context.research_id / "factor_values.json"))
        artifact_paths.setdefault("lookahead_report", str(context.artifact_root / context.research_id / "lookahead_report.json"))

        artifact = ReportManifestSchema.from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "research_id": context.research_id,
                "markdown_path": markdown_path,
                "config_path": config_path,
                "artifact_paths": artifact_paths,
                "summary": {"stub": True, "note": NOT_FOR_RESEARCH_USE},
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"report_manifest": artifact})
