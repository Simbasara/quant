import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from quant_research.agents import BacktestAgent
from quant_research.orchestration import AgentContext, AgentStatus
from quant_research.schemas import Severity
from tests.test_backtest_engine import backtest_prices, factor_values
from tests.test_research_orchestrator import valid_config


def write_json(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def context_with_artifacts(tmpdir, artifact_paths):
    config = valid_config()
    return AgentContext(
        research_id="research-001",
        config=replace(config, rebalance={**config.rebalance, "groups": 2}),
        artifact_root=Path(tmpdir),
        metadata={"artifact_paths": artifact_paths},
    )


def valid_lookahead_report():
    return {
        "schema_version": "1.0",
        "research_id": "research-001",
        "checks": [
            {
                "check_name": "fixture",
                "severity": "info",
                "passed": True,
                "affected_dates": [],
                "affected_assets": [],
                "evidence": "fixture",
                "recommendation": "continue",
            }
        ],
    }


def valid_artifact_paths(tmpdir):
    root = Path(tmpdir)
    return {
        "factor_values": str(write_json(root / "factor_values.json", factor_values().to_dict())),
        "backtest_prices": str(write_json(root / "backtest_prices.json", backtest_prices().to_dict())),
        "lookahead_report": str(write_json(root / "lookahead_report.json", valid_lookahead_report())),
    }


class EngineThatMustNotRun:
    def __init__(self):
        self.called = False

    def run(self, **kwargs):
        del kwargs
        self.called = True
        raise AssertionError("engine must not run for mismatched research artifacts")


def test_backtest_agent_writes_real_result_schema():
    with TemporaryDirectory() as tmpdir:
        result = BacktestAgent().run(context_with_artifacts(tmpdir, valid_artifact_paths(tmpdir)))

    assert result.status == AgentStatus.PASSED
    artifact = result.artifacts["backtest_result"]
    payload = artifact.to_dict()
    assert payload["research_id"] == "research-001"
    assert "stub" not in payload
    assert payload["ic_series"]
    assert payload["rank_ic_series"]
    assert payload["long_short_returns"]
    assert payload["assumptions"]["price_rule"] == "close_to_forward_close"


def test_backtest_agent_blocks_missing_artifact_path():
    with TemporaryDirectory() as tmpdir:
        result = BacktestAgent().run(context_with_artifacts(tmpdir, {}))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "backtest.factor_values"


def test_backtest_agent_blocks_lookahead_blocker():
    with TemporaryDirectory() as tmpdir:
        paths = valid_artifact_paths(tmpdir)
        blocked_report = valid_lookahead_report()
        blocked_report["checks"][0] = {
            **blocked_report["checks"][0],
            "severity": "blocker",
            "passed": False,
            "evidence": "leak",
        }
        paths["lookahead_report"] = str(write_json(Path(tmpdir) / "lookahead_report.json", blocked_report))

        result = BacktestAgent().run(context_with_artifacts(tmpdir, paths))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "lookahead.fixture"
    assert "leak" in result.issues[0].message


@pytest.mark.parametrize(
    "artifact_name",
    ["factor_values", "backtest_prices", "lookahead_report"],
)
def test_backtest_agent_blocks_mismatched_artifact_research_id_before_engine_execution(artifact_name):
    with TemporaryDirectory() as tmpdir:
        paths = valid_artifact_paths(tmpdir)
        artifact_path = Path(paths[artifact_name])
        payload = json.loads(artifact_path.read_text(encoding="utf-8"))
        payload["research_id"] = "research-other"
        write_json(artifact_path, payload)
        engine = EngineThatMustNotRun()

        result = BacktestAgent(engine=engine).run(context_with_artifacts(tmpdir, paths))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == f"backtest.{artifact_name}.research_id"
    assert "research-other" in result.issues[0].message
    assert engine.called is False
