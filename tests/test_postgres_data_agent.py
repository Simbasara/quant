from pathlib import Path
from decimal import Decimal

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


class LifecycleRecordingConnection(FakeConnection):
    def __init__(self, result_queue=None):
        super().__init__(result_queue)
        self.entered = 0
        self.exited = 0
        self.closed = 0

    def __enter__(self):
        self.entered += 1
        return super().__enter__()

    def __exit__(self, exc_type, exc_value, traceback):
        self.exited += 1
        return super().__exit__(exc_type, exc_value, traceback)

    def close(self):
        self.closed += 1


class QueryAndCloseFailingConnection(FakeConnection):
    def cursor(self, *args, **kwargs):
        del args, kwargs
        raise RuntimeError("query failed")

    def close(self):
        raise RuntimeError("close failed")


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
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )
    connection = FakeConnection(
        result_queue=[
            [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
            ],
        ]
    )
    factory = FakeConnectionFactory(connection)

    result = PostgresDataAgent("postgresql://test/db", connection_factory=factory).run(make_context(config))

    assert factory.urls == ["postgresql://test/db"]
    assert result.status == AgentStatus.PASSED
    assert len(connection.executed) == 4
    sql, params = connection.executed[0]
    assert "FROM fact_stock_daily" in sql
    assert params["asset_ids"] == ["000001.SZ"]
    assert connection.commits == 0

    assert set(result.artifacts) == {"data_quality", "factor_input", "backtest_prices"}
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


def test_connection_lifecycle_does_not_use_context_manager_or_commit_and_closes():
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )
    connection = LifecycleRecordingConnection(
        result_queue=[
            [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
            ],
        ]
    )

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status == AgentStatus.PASSED
    assert connection.entered == 0
    assert connection.exited == 0
    assert connection.commits == 0
    assert connection.closed == 1


def test_query_failure_is_preserved_when_close_also_fails():
    config = valid_config().from_dict(
        {**valid_config().to_dict(), "universe": {"type": "asset", "value": "000001.SZ"}}
    )
    connection = QueryAndCloseFailingConnection()

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status in {AgentStatus.BLOCKED, AgentStatus.FAILED}
    assert result.issues[0].field == "data.postgres"
    assert "query failed" in result.issues[0].message
    assert "close failed" in result.issues[0].message


def test_index_universe_happy_path_preserves_warning_in_issues_and_quality_checks():
    index_rows = [{"con_code": "000001.SZ"}, {"con_code": "000002.SZ"}]
    daily_rows = [
        make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
        make_daily_row(ts_code="000002.SZ", trade_date="20240102", close=Decimal("20.0")),
    ]
    connection = FakeConnection(
        result_queue=[
            index_rows,
            daily_rows,
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000002.SZ", trade_date="20240102", close=Decimal("20.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
                make_daily_row(ts_code="000002.SZ", trade_date="20240103", close=Decimal("21.0")),
            ],
        ]
    )
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status == AgentStatus.PASSED
    assert len(connection.executed) == 5
    assert "FROM dim_index_weight" in connection.executed[0][0]
    assert "FROM fact_stock_daily" in connection.executed[1][0]

    warning_fields = {issue.field for issue in result.issues if issue.severity == Severity.WARNING}
    assert "universe.index_membership" in warning_fields
    assert "data_quality.universe_index_membership" in warning_fields

    quality = result.artifacts["data_quality"]
    warning_checks = [check for check in quality.checks if check.check_name == "universe_index_membership"]
    assert len(warning_checks) == 1
    assert warning_checks[0].severity == "warning"
    assert warning_checks[0].passed is True
    assert warning_checks[0].affected_assets == ["000001.SZ", "000002.SZ"]
    assert warning_checks[0].recommendation


def test_low_coverage_quality_warning_is_returned_as_agent_issue():
    index_rows = [{"con_code": "000001.SZ"}, {"con_code": "000002.SZ"}]
    daily_rows = [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))]
    connection = FakeConnection(
        result_queue=[
            index_rows,
            daily_rows,
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000002.SZ", trade_date="20240102", close=Decimal("20.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
                make_daily_row(ts_code="000002.SZ", trade_date="20240103", close=Decimal("21.0")),
            ],
        ]
    )
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status == AgentStatus.PASSED
    warning_fields = {issue.field for issue in result.issues if issue.severity == Severity.WARNING}
    assert "universe.index_membership" in warning_fields
    assert "data_quality.daily_coverage" in warning_fields


def test_empty_index_universe_blocks_without_daily_reader():
    connection = LifecycleRecordingConnection(result_queue=[[]])

    result = PostgresDataAgent(
        "postgresql://test/db",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context())

    assert result.status == AgentStatus.BLOCKED
    assert len(connection.executed) == 1
    assert "FROM dim_index_weight" in connection.executed[0][0]
    assert result.issues[0].field == "universe.value"
    assert result.issues[0].severity == Severity.BLOCKER
    assert connection.closed == 1


def test_empty_daily_rows_block_with_data_quality_issue():
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )
    connection = FakeConnection(
        result_queue=[
            [],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [],
        ]
    )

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


def test_postgres_data_agent_emits_backtest_prices_with_forward_buffer():
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )
    connection = FakeConnection(
        result_queue=[
            [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
            ],
        ]
    )
    result = PostgresDataAgent(database_url="postgresql://test", connection_factory=FakeConnectionFactory(connection)).run(
        make_context(config)
    )

    assert result.status == AgentStatus.PASSED
    assert "backtest_prices" in result.artifacts
    assert result.artifacts["factor_input"]["rows"][0]["date"] == "2024-01-02"
    assert result.artifacts["backtest_prices"].requested_end_date == "2024-01-02"
    assert result.artifacts["backtest_prices"].buffer_end_date == "2024-01-03"


def test_postgres_data_agent_blocks_when_calendar_omits_requested_end_date():
    config = valid_config().from_dict(
        {
            **valid_config().to_dict(),
            "universe": {"type": "asset", "value": "000001.SZ"},
            "start_date": "2024-01-02",
            "end_date": "2024-01-02",
            "forward_returns": [1],
        }
    )
    connection = FakeConnection(
        result_queue=[
            [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))],
            [{"trade_date": "20240103"}, {"trade_date": "20240104"}],
            [
                make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
                make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
            ],
        ]
    )

    result = PostgresDataAgent(
        database_url="postgresql://test",
        connection_factory=FakeConnectionFactory(connection),
    ).run(make_context(config))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "data.postgres"
    assert "calendar must begin with requested_end_date" in result.issues[0].message
