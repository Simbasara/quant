from pathlib import Path

from quant_research.agents import PostgresDataAgent
from quant_research.orchestration.protocols import AgentContext, AgentStatus
from quant_research.schemas import Severity
from tests.fixtures.fake_postgres import FakeConnection, FakeConnectionFactory
from tests.test_postgres_daily_reader import make_daily_row
from tests.test_research_orchestrator import valid_config


def make_context(config=None):
    config = config or valid_config()
    return AgentContext(
        research_id=config.research_id,
        config=config,
        artifact_root=Path("/tmp/quant-test"),
    )


def test_missing_database_url_blocks_and_does_not_call_factory(monkeypatch):
    monkeypatch.delenv("QUANT_DATABASE_URL", raising=False)
    calls = []

    def factory(database_url):
        calls.append(database_url)
        raise AssertionError("connection factory should not be called")

    result = PostgresDataAgent(connection_factory=factory).run(make_context())

    assert result.status == AgentStatus.BLOCKED
    assert result.stage == "data"
    assert calls == []
    assert len(result.issues) == 1
    assert result.issues[0].field == "database_url"
    assert result.issues[0].severity == Severity.BLOCKER


def test_explicit_empty_database_url_blocks_even_when_environment_is_set(monkeypatch):
    monkeypatch.setenv("QUANT_DATABASE_URL", "postgresql://env/db")
    calls = []

    def factory(database_url):
        calls.append(database_url)
        raise AssertionError("connection factory should not be called")

    result = PostgresDataAgent(database_url="", connection_factory=factory).run(make_context())

    assert result.status == AgentStatus.BLOCKED
    assert calls == []
    assert result.issues[0].field == "database_url"


def test_asset_universe_happy_path_reads_daily_rows_and_returns_factor_input():
    config = valid_config().from_dict(
        {**valid_config().to_dict(), "universe": {"type": "asset", "value": "000001.SZ"}}
    )
    connection = FakeConnection(result_queue=[[make_daily_row()]])
    factory = FakeConnectionFactory(connection)

    result = PostgresDataAgent("postgresql://test/db", connection_factory=factory).run(make_context(config))

    assert factory.urls == ["postgresql://test/db"]
    assert result.status == AgentStatus.PASSED
    assert len(connection.executed) == 1
    sql, params = connection.executed[0]
    assert "FROM fact_stock_daily" in sql
    assert params["asset_ids"] == ["000001.SZ"]
    assert connection.commits == 0

    assert set(result.artifacts) == {"data_quality", "factor_input"}
    factor_input = result.artifacts["factor_input"]
    assert factor_input["rows"][0]["asset_id"] == "000001.SZ"
    assert factor_input["source"] == "postgres.fact_stock_daily"
    assert factor_input["research_id"] == config.research_id
    assert factor_input["metadata"] == {
        "row_count": 1,
        "asset_count": 1,
        "date_count": 1,
    }
    assert factor_input["field_availability"]["close"] == "as_of_date"
    assert factor_input["field_availability"]["date"] == "as_of_date"


def test_index_universe_happy_path_preserves_warning_in_issues_and_quality_checks():
    index_rows = [{"con_code": "000001.SZ"}, {"con_code": "000002.SZ"}]
    daily_rows = [
        make_daily_row(ts_code="000001.SZ"),
        make_daily_row(ts_code="000002.SZ"),
    ]
    connection = FakeConnection(result_queue=[index_rows, daily_rows])

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context())

    assert result.status == AgentStatus.PASSED
    assert len(connection.executed) == 2
    assert "FROM dim_index_weight" in connection.executed[0][0]
    assert "FROM fact_stock_daily" in connection.executed[1][0]

    assert [issue.field for issue in result.issues] == ["universe.index_membership"]
    assert result.issues[0].severity == Severity.WARNING

    quality = result.artifacts["data_quality"]
    warning_checks = [check for check in quality.checks if check.check_name == "universe_index_membership"]
    assert len(warning_checks) == 1
    assert warning_checks[0].severity == "warning"
    assert warning_checks[0].passed is True
    assert warning_checks[0].affected_assets == ["000001.SZ", "000002.SZ"]
    assert warning_checks[0].recommendation


def test_empty_index_universe_blocks_without_daily_reader():
    connection = FakeConnection(result_queue=[[]])

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context())

    assert result.status == AgentStatus.BLOCKED
    assert len(connection.executed) == 1
    assert "FROM dim_index_weight" in connection.executed[0][0]
    assert result.issues[0].field == "universe.value"
    assert result.issues[0].severity == Severity.BLOCKER


def test_empty_daily_rows_block_with_data_quality_issue():
    config = valid_config().from_dict(
        {**valid_config().to_dict(), "universe": {"type": "asset", "value": "000001.SZ"}}
    )
    connection = FakeConnection(result_queue=[[]])

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "data_quality.daily_rows_present"
    assert result.issues[0].severity == Severity.BLOCKER
    assert "data_quality" in result.artifacts


def test_postgres_data_agent_is_exported():
    from quant_research.agents import PostgresDataAgent as ExportedPostgresDataAgent

    assert ExportedPostgresDataAgent is PostgresDataAgent
