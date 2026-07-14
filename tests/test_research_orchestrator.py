import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import AuditAgent, PostgresDataAgent
from quant_research.agents.stubs import BacktestAgent as StubBacktestAgent
from quant_research.factors import FactorInputBundle, PythonFactorAgent
from quant_research.orchestration import AgentResult, AgentStatus, BaseAgent, ResearchOrchestrator, RunStatus
from quant_research.schemas import (
    BacktestPriceSchema,
    BacktestResultSchema,
    DataQualitySchema,
    FactorValueSchema,
    LookaheadReportSchema,
    ResearchConfigSchema,
    Severity,
    ValidationIssue,
)
from tests.fixtures.fake_postgres import FakeConnection, FakeConnectionFactory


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


def test_successful_run_writes_expected_artifacts():
    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, backtest_agent=StubBacktestAgent()).run(valid_config())

        assert result.status == RunStatus.COMPLETED
        assert set(result.artifact_paths) == {
            "research_config",
            "data_quality",
            "factor_input",
            "factor_values",
            "lookahead_report",
            "backtest_result",
            "stat_test_result",
            "report_manifest",
            "run_state",
        }


def test_config_blocker_prevents_agents_from_running():
    config = ResearchConfigSchema.from_dict({**valid_config().to_dict(), "research_id": ""})

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir).run(config)

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "config"
        assert result.completed_stages == ()


def test_path_unsafe_research_id_blocks_before_agents_and_normal_artifacts():
    config = ResearchConfigSchema.from_dict({**valid_config().to_dict(), "research_id": "bad/id"})
    normal_artifacts = {
        "data_quality",
        "factor_values",
        "lookahead_report",
        "backtest_result",
        "stat_test_result",
        "report_manifest",
    }

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir).run(config)

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "config"
        assert result.completed_stages == ()
        assert normal_artifacts.isdisjoint(result.artifact_paths)
        for artifact_name in normal_artifacts:
            assert not (Path(tmpdir) / "bad" / f"{artifact_name}.json").exists()
        assert not (Path(tmpdir) / "_invalid_research_id" / "data_quality.json").exists()


def test_non_string_research_id_blocks_as_config_validation_without_normal_artifacts():
    config = ResearchConfigSchema.from_dict({**valid_config().to_dict(), "research_id": True})
    normal_artifacts = {
        "data_quality",
        "factor_values",
        "lookahead_report",
        "backtest_result",
        "stat_test_result",
        "report_manifest",
    }

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir).run(config)

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "config"
        assert result.completed_stages == ()
        assert normal_artifacts.isdisjoint(result.artifact_paths)


def test_non_json_serializable_research_id_blocks_with_serializable_audit_state():
    config = replace(ResearchConfigSchema.from_dict(valid_config().to_dict()), research_id=object())
    normal_artifacts = {
        "data_quality",
        "factor_values",
        "lookahead_report",
        "backtest_result",
        "stat_test_result",
        "report_manifest",
    }

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir).run(config)

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "config"
        assert result.completed_stages == ()
        assert normal_artifacts.isdisjoint(result.artifact_paths)
        json.dumps(result.to_dict())


def test_schema_invalid_artifact_is_not_written():
    class BadDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            artifact = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "passed": True,
                            "affected_dates": [],
                            "affected_assets": [],
                            "recommendation": "invalid test artifact",
                        }
                    ],
                }
            )
            return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"data_quality": artifact})

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, data_agent=BadDataAgent()).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "data"
        assert "factor" not in result.completed_stages
        assert "data_quality" not in result.artifact_paths
        assert not (Path(tmpdir) / "research-001" / "data_quality.json").exists()


def test_orchestrator_blocks_invalid_downstream_schema_before_artifact_write():
    class BadBacktestAgent(BaseAgent):
        name = "backtest"

        def run(self, context):
            artifact = BacktestResultSchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "factor_name": "",
                    "forward_return_horizons": [],
                    "ic_series": [],
                    "rank_ic_series": [],
                    "summary_metrics": {},
                    "group_returns": [],
                    "long_short_returns": [],
                    "turnover": [],
                    "coverage": [],
                    "assumptions": {},
                    "warnings": [],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={"backtest_result": artifact},
            )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, backtest_agent=BadBacktestAgent()).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "backtest"
        assert "backtest_result" not in result.artifact_paths
        assert not (Path(tmpdir) / "research-001" / "backtest_result.json").exists()


def test_blocked_agent_valid_artifact_is_written_for_audit():
    class BlockingDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            artifact = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "check_name": "daily_rows_present",
                            "severity": "blocker",
                            "passed": False,
                            "affected_dates": [],
                            "affected_assets": ["000001.SZ"],
                            "evidence": "row_count=0",
                            "recommendation": "load daily bars before research",
                        }
                    ],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                artifacts={"data_quality": artifact},
                issues=[
                    ValidationIssue(
                        field="data_quality.daily_rows_present",
                        severity=Severity.BLOCKER,
                        message="row_count=0",
                    )
                ],
            )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, data_agent=BlockingDataAgent()).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "data"
        assert "factor" not in result.completed_stages
        assert "data_quality" in result.artifact_paths
        data_quality = json.loads(Path(result.artifact_paths["data_quality"]).read_text())
        assert data_quality["checks"][0]["check_name"] == "daily_rows_present"
        assert data_quality["checks"][0]["passed"] is False


def test_non_blocking_agent_issues_are_persisted_without_stopping_run():
    class WarningDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            artifact = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "check_name": "coverage",
                            "severity": "warning",
                            "passed": True,
                            "affected_dates": [],
                            "affected_assets": [],
                            "evidence": "coverage=0.5",
                            "recommendation": "review coverage before approval",
                        }
                    ],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={
                    "data_quality": artifact,
                    "factor_input": FactorInputBundle(
                        research_id=context.research_id,
                        rows=[
                            {
                                "date": str(context.config.start_date),
                                "asset_id": "STUB_ASSET",
                                "open": 1.0,
                                "close": 1.0,
                                "as_of_date": str(context.config.start_date),
                            }
                        ],
                    ).to_dict(),
                },
                issues=[
                    ValidationIssue(
                        field="coverage",
                        severity=Severity.WARNING,
                        message="low coverage",
                    )
                ],
            )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=WarningDataAgent(),
            backtest_agent=StubBacktestAgent(),
        ).run(valid_config())

        assert result.status == RunStatus.COMPLETED
        expected_issue = {
            "stage": "data",
            "field": "coverage",
            "severity": "warning",
            "message": "low coverage",
        }
        assert expected_issue in result.to_dict()["issues"]

        run_state_path = Path(result.artifact_paths["run_state"])
        run_state = json.loads(run_state_path.read_text())
        assert expected_issue in run_state["issues"]


def test_factor_exception_fails_run_and_preserves_data_artifact():
    class ExplodingFactorAgent(BaseAgent):
        name = "factor"

        def run(self, context):
            raise RuntimeError("factor exploded")

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, factor_agent=ExplodingFactorAgent()).run(valid_config())

        assert result.status == RunStatus.FAILED
        assert result.blocked_stage == "factor"
        assert result.completed_stages == ("data",)
        assert "data_quality" in result.artifact_paths
        data_quality_path = Path(result.artifact_paths["data_quality"])
        assert data_quality_path.exists()
        data_quality = json.loads(data_quality_path.read_text())
        assert data_quality["research_id"] == "research-001"
        assert data_quality["checks"][0]["check_name"] == "stub_data_quality"
        assert result.error_message == "factor exploded"


def test_lookahead_blocker_stops_before_backtest():
    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, audit_agent=AuditAgent(force_blocker=True)).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "audit"
        assert "backtest" not in result.completed_stages
        assert "backtest_result" not in result.artifact_paths


def test_real_audit_blocker_stops_before_backtest_and_writes_report():
    class FutureAsOfDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            quality = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "check_name": "daily_rows_present",
                            "severity": "info",
                            "passed": True,
                            "affected_dates": [],
                            "affected_assets": [],
                            "evidence": "row_count=1",
                            "recommendation": "continue",
                        }
                    ],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={
                    "data_quality": quality,
                    "factor_input": {
                        "schema_version": "1.0",
                        "research_id": context.research_id,
                        "rows": [
                            {
                                "date": "2024-01-02",
                                "asset_id": "000001.SZ",
                                "open": 10.0,
                                "close": 11.0,
                                "as_of_date": "2024-01-03",
                            }
                        ],
                        "source": "unit-test",
                        "field_availability": {"close": "as_of_date"},
                        "metadata": {},
                    },
                },
            )

    class CleanFactorAgent(BaseAgent):
        name = "factor"

        def run(self, context):
            artifact = FactorValueSchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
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
            )
            return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=FutureAsOfDataAgent(),
            factor_agent=CleanFactorAgent(),
        ).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "audit"
        assert "lookahead_report" in result.artifact_paths
        assert "backtest" not in result.completed_stages
        assert "backtest_result" not in result.artifact_paths

        report = json.loads(Path(result.artifact_paths["lookahead_report"]).read_text())
        checks = {check["check_name"]: check for check in report["checks"]}
        assert checks["input_as_of_date_not_future"]["passed"] is False
        assert checks["input_as_of_date_not_future"]["severity"] == "blocker"


def test_orchestrator_runs_with_python_factor_agent_and_writes_real_factor_values():
    rows = [
        {
            "date": "2024-01-02",
            "asset_id": "000001.SZ",
            "open": 10.0,
            "close": 11.0,
            "as_of_date": "2024-01-02",
        },
        {
            "date": "2024-01-02",
            "asset_id": "000002.SZ",
            "open": 20.0,
            "close": 19.0,
            "as_of_date": "2024-01-02",
        },
    ]
    factor_input = FactorInputBundle(rows=rows, research_id="research-001")

    class FactorInputDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            quality = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "check_name": "injected_factor_input",
                            "severity": "info",
                            "passed": True,
                            "affected_dates": [],
                            "affected_assets": [],
                            "evidence": "row_count=2",
                            "recommendation": "continue",
                        }
                    ],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={"data_quality": quality, "factor_input": factor_input.to_dict()},
            )

    config = ResearchConfigSchema.from_dict(
        {
            **valid_config().to_dict(),
            "factor": {
                "module": "tests.fixtures.sample_factors",
                "function": "close_to_open_return",
                "parameters": {},
            },
        }
    )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=FactorInputDataAgent(),
            factor_agent=PythonFactorAgent(input_bundle=factor_input),
            backtest_agent=StubBacktestAgent(),
        ).run(config)

        factor_values = json.loads(Path(result.artifact_paths["factor_values"]).read_text())

    assert result.status == RunStatus.COMPLETED
    assert factor_values["rows"][0]["factor_name"] == "close_to_open_return"
    assert [row["factor_value"] for row in factor_values["rows"]] == [0.1, -0.05]
    assert factor_values["rows"][0]["metadata"]["source"] == "python_factor_agent_fixture"


def test_orchestrator_passes_postgres_factor_input_artifact_to_python_factor_agent():
    from tests.test_postgres_daily_reader import make_daily_row

    config = ResearchConfigSchema.from_dict(
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "factor": {
                "module": "tests.fixtures.sample_factors",
                "function": "close_to_open_return",
                "parameters": {},
            },
        }
    )
    calendar_rows = [
        {"trade_date": "20241231"},
        {"trade_date": "20250102"},
        {"trade_date": "20250103"},
        {"trade_date": "20250106"},
        {"trade_date": "20250107"},
        {"trade_date": "20250108"},
        {"trade_date": "20250109"},
        {"trade_date": "20250110"},
        {"trade_date": "20250113"},
        {"trade_date": "20250114"},
        {"trade_date": "20250115"},
        {"trade_date": "20250116"},
        {"trade_date": "20250117"},
        {"trade_date": "20250120"},
        {"trade_date": "20250121"},
        {"trade_date": "20250122"},
        {"trade_date": "20250123"},
        {"trade_date": "20250124"},
        {"trade_date": "20250127"},
        {"trade_date": "20250128"},
        {"trade_date": "20250129"},
    ]
    connection = FakeConnection(
        result_queue=[
            [
                make_daily_row(
                    ts_code="000001.SZ",
                    open=Decimal("10.00"),
                    close=Decimal("10.50"),
                )
            ],
            calendar_rows,
            list(calendar_rows),
            [
                make_daily_row(
                    ts_code="000001.SZ",
                    trade_date="20241231",
                    open=Decimal("10.00"),
                    close=Decimal("10.50"),
                ),
                make_daily_row(
                    ts_code="000001.SZ",
                    trade_date="20250129",
                    open=Decimal("10.50"),
                    close=Decimal("11.00"),
                ),
            ],
        ]
    )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=PostgresDataAgent(
                "postgresql://test/db",
                connection_factory=FakeConnectionFactory(connection),
            ),
            factor_agent=PythonFactorAgent(),
            backtest_agent=StubBacktestAgent(),
        ).run(config)

        assert result.status == RunStatus.COMPLETED
        assert set(result.artifact_paths) == {
            "research_config",
            "data_quality",
            "factor_input",
            "backtest_prices",
            "factor_values",
            "lookahead_report",
            "backtest_result",
            "stat_test_result",
            "report_manifest",
            "run_state",
        }

        factor_input = json.loads(Path(result.artifact_paths["factor_input"]).read_text())
        assert factor_input["source"] == "postgres.fact_stock_daily"
        assert factor_input["rows"][0]["asset_id"] == "000001.SZ"

        backtest_prices = json.loads(Path(result.artifact_paths["backtest_prices"]).read_text())
        assert backtest_prices["requested_end_date"] == "2024-12-31"
        assert backtest_prices["buffer_end_date"] == "2025-01-29"
        assert backtest_prices["calendar_dates"] == [
            "2024-12-31",
            "2025-01-02",
            "2025-01-03",
            "2025-01-06",
            "2025-01-07",
            "2025-01-08",
            "2025-01-09",
            "2025-01-10",
            "2025-01-13",
            "2025-01-14",
            "2025-01-15",
            "2025-01-16",
            "2025-01-17",
            "2025-01-20",
            "2025-01-21",
            "2025-01-22",
            "2025-01-23",
            "2025-01-24",
            "2025-01-27",
            "2025-01-28",
            "2025-01-29",
        ]
        assert [row["date"] for row in backtest_prices["rows"]] == ["2024-12-31", "2025-01-29"]

        factor_values = json.loads(Path(result.artifact_paths["factor_values"]).read_text())
        assert factor_values["rows"][0]["factor_name"] == "close_to_open_return"
        assert factor_values["rows"][0]["factor_value"] == 0.05
        assert factor_values["rows"][0]["metadata"]["source"] == "python_factor_agent_fixture"

    assert len(connection.executed) == 4
    assert "FROM fact_stock_daily" in connection.executed[0][0]
    assert "SELECT DISTINCT trade_date" in connection.executed[1][0]
    assert connection.executed[1][1] == {
        "start_date": "20241231",
        "limit": 21,
    }
    assert "SELECT DISTINCT trade_date" in connection.executed[2][0]
    assert connection.executed[2][1] == {
        "start_date": "20240101",
        "end_date": "20250129",
    }
    assert "FROM fact_stock_daily" in connection.executed[3][0]
    assert connection.executed[3][1] == {
        "asset_ids": ["000001.SZ"],
        "start_date": "20240101",
        "end_date": "20250129",
    }


def test_orchestrator_blocks_python_factor_mixed_metadata_key_types_before_artifact_write():
    from quant_research.factors import FactorInputBundle, PythonFactorAgent
    from quant_research.factors.loader import FactorFunctionLoadResult

    class InjectedLoader:
        def load(self, module_name, function_name):
            del module_name, function_name
            return FactorFunctionLoadResult(callable=mixed_key_metadata_factor)

    def mixed_key_metadata_factor(*, rows, parameters, context):
        del rows, parameters
        return [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": context.factor_name,
                "factor_value": 1.0,
                "metadata": {1: "int-key", "b": "str-key"},
            }
        ]

    rows = [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0}]
    config = ResearchConfigSchema.from_dict(
        {
            **valid_config().to_dict(),
            "factor": {
                "module": "tests.fixtures.sample_factors",
                "function": "mixed_key_metadata_factor",
                "parameters": {},
            },
        }
    )

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            factor_agent=PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows), loader=InjectedLoader()),
        ).run(config)

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "factor"
        assert result.blockers[0]["field"] == "factor_values.serialization"
        assert "factor_values.serialization" in json.dumps(result.to_dict())
        assert "factor_values" not in result.artifact_paths
        assert not (Path(tmpdir) / "research-001" / "factor_values.json").exists()


class FixtureDataAgent(BaseAgent):
    name = "data"

    def run(self, context):
        factor_input = FactorInputBundle(
            rows=[
                {"date": "2024-01-02", "asset_id": "A", "open": 8.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "B", "open": 9.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "C", "open": 10.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "D", "open": 11.0, "close": 10.0, "as_of_date": "2024-01-02"},
            ],
            research_id=context.research_id,
        )
        backtest_prices = BacktestPriceSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": context.research_id,
                "start_date": "2024-01-02",
                "requested_end_date": "2024-01-02",
                "buffer_end_date": "2024-01-03",
                "max_horizon": 1,
                "calendar_dates": ["2024-01-02", "2024-01-03"],
                "rows": [
                    {"date": "2024-01-02", "asset_id": "A", "close": 10.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-02", "asset_id": "B", "close": 10.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-02", "asset_id": "C", "close": 10.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-02", "asset_id": "D", "close": 10.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-03", "asset_id": "A", "close": 11.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-03", "asset_id": "B", "close": 12.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-03", "asset_id": "C", "close": 13.0, "source": "fixture", "sync_batch_id": "batch"},
                    {"date": "2024-01-03", "asset_id": "D", "close": 14.0, "source": "fixture", "sync_batch_id": "batch"},
                ],
            }
        )
        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={
                "data_quality": DataQualitySchema.from_dict(
                    {
                        "schema_version": "1.0",
                        "research_id": context.research_id,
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
                ),
                "factor_input": factor_input.to_dict(),
                "backtest_prices": backtest_prices,
            },
        )


class FixtureAuditAgent(BaseAgent):
    name = "audit"

    def run(self, context):
        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={
                "lookahead_report": LookaheadReportSchema.from_dict(
                    {
                        "schema_version": "1.0",
                        "research_id": context.research_id,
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
                )
            },
        )


def test_orchestrator_writes_real_backtest_result_with_data_price_artifact():
    config = ResearchConfigSchema.from_dict(
        {
            **valid_config().to_dict(),
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
            "factor": {
                "module": "tests.fixtures.sample_factors",
                "function": "point_in_time_close_to_open",
                "parameters": {},
            },
            "rebalance": {"frequency": "1d", "groups": 2},
        }
    )
    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=FixtureDataAgent(),
            factor_agent=PythonFactorAgent(input_bundle=None),
            audit_agent=FixtureAuditAgent(),
        ).run(config)
        payload = json.loads(Path(result.artifact_paths["backtest_result"]).read_text())

    assert result.status == RunStatus.COMPLETED
    assert "stub" not in payload
    assert payload["ic_series"]
    assert payload["long_short_returns"]
