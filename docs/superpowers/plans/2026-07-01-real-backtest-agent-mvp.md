# Real BacktestAgent MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Stage 3: a real daily cross-sectional `BacktestAgent` that consumes structured artifacts and writes a strict `BacktestResultSchema` result.

**Architecture:** Add a `BacktestPriceSchema` artifact emitted by `PostgresDataAgent`, isolate factor execution by evaluation date, and implement a pure Python `CrossSectionalBacktestEngine`. The real `BacktestAgent` loads artifacts, checks blockers, delegates calculations to the engine, validates the result, and remains independent of PostgreSQL.

**Tech Stack:** Python stdlib, dataclasses, existing schema validation helpers, existing orchestration protocols, pytest/unittest, fake PostgreSQL fixtures.

---

## File Structure

- Create `src/quant_research/schemas/backtest_prices.py`
  - Strict schema for the `backtest_prices` artifact.
  - Keeps validation separate from `BacktestResultSchema`.
- Modify `src/quant_research/schemas/__init__.py`
  - Export `BacktestPriceSchema`.
- Modify `src/quant_research/data/postgres_daily.py`
  - Add backtest-price row normalization and trading-day buffer query.
- Modify `src/quant_research/data/__init__.py`
  - Export the new price reader helper.
- Modify `src/quant_research/agents/postgres_data.py`
  - Emit `backtest_prices` alongside `data_quality` and `factor_input`.
- Modify `src/quant_research/factors/contracts.py`
  - Add optional `evaluation_date` to `FactorExecutionContext`.
- Modify `src/quant_research/factors/python_agent.py`
  - Execute factor function one evaluation date at a time with prefix-only rows.
- Create `src/quant_research/backtest/__init__.py`
  - Export the calculation engine.
- Create `src/quant_research/backtest/engine.py`
  - Pure Python forward returns, Pearson IC, average-rank Spearman Rank IC, group returns, dual long-short returns, coverage, and turnover.
- Create `src/quant_research/agents/backtest.py`
  - Real `BacktestAgent` that loads artifacts and writes a `BacktestResultSchema`.
- Modify `src/quant_research/agents/__init__.py`
  - Export real `BacktestAgent` while keeping other stubs.
- Modify `src/quant_research/agents/stubs.py`
  - Remove or stop exporting the stub `BacktestAgent` from the package path.
- Modify `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md`
  - Mark Stage 3 complete after implementation and verification.
- Add tests:
  - `tests/test_backtest_price_schema.py`
  - `tests/test_backtest_engine.py`
  - `tests/test_backtest_agent.py`
  - Extend `tests/test_postgres_daily_reader.py`
  - Extend `tests/test_postgres_data_agent.py`
  - Extend `tests/test_python_factor_agent.py`
  - Extend `tests/test_research_orchestrator.py`

## Task 1: BacktestPriceSchema

**Files:**
- Create: `src/quant_research/schemas/backtest_prices.py`
- Modify: `src/quant_research/schemas/__init__.py`
- Test: `tests/test_backtest_price_schema.py`

- [ ] **Step 1: Write the failing schema tests**

Create `tests/test_backtest_price_schema.py`:

```python
import math

from quant_research.schemas import BacktestPriceSchema


def valid_payload():
    return {
        "schema_version": "1.0",
        "research_id": "research-001",
        "start_date": "2024-01-02",
        "requested_end_date": "2024-01-03",
        "buffer_end_date": "2024-01-05",
        "max_horizon": 2,
        "calendar_dates": ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"],
        "rows": [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "close": 10.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
            {
                "date": "2024-01-03",
                "asset_id": "000001.SZ",
                "close": 11.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
            {
                "date": "2024-01-04",
                "asset_id": "000001.SZ",
                "close": 12.0,
                "source": "postgres.fact_stock_daily",
                "sync_batch_id": "batch-1",
            },
        ],
    }


def fields_for(payload):
    return {issue.field for issue in BacktestPriceSchema.from_dict(payload).validate().issues}


def test_backtest_price_schema_round_trips_valid_payload():
    schema = BacktestPriceSchema.from_dict(valid_payload())

    assert schema.validate().passed
    assert schema.to_dict() == valid_payload()


def test_backtest_price_schema_blocks_bad_calendar():
    payload = {**valid_payload(), "calendar_dates": ["2024-01-03", "2024-01-02", "2024-01-02"]}

    fields = fields_for(payload)

    assert "calendar_dates" in fields


def test_backtest_price_schema_blocks_bad_prices():
    for value in (0.0, -1.0, math.inf, math.nan, "10.0", True):
        payload = valid_payload()
        payload["rows"][0] = {**payload["rows"][0], "close": value}

        assert "rows[0].close" in fields_for(payload)


def test_backtest_price_schema_blocks_invalid_dates_and_horizon():
    payload = {
        **valid_payload(),
        "start_date": "2024-01-04",
        "requested_end_date": "2024-01-03",
        "buffer_end_date": "2024-01-01",
        "max_horizon": 0,
    }

    fields = fields_for(payload)

    assert "date_range" in fields
    assert "buffer_end_date" in fields
    assert "max_horizon" in fields


def test_backtest_price_schema_blocks_empty_rows():
    payload = {**valid_payload(), "rows": []}

    assert "rows" in fields_for(payload)
```

- [ ] **Step 2: Run the new tests and verify they fail**

Run:

```bash
pytest tests/test_backtest_price_schema.py -q
```

Expected:

```text
ImportError: cannot import name 'BacktestPriceSchema'
```

- [ ] **Step 3: Implement the schema**

Create `src/quant_research/schemas/backtest_prices.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


def _snapshot(value: object) -> object:
    if isinstance(value, dict):
        return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_snapshot(item) for item in value]
    return value


def _list_or_empty(value: object) -> list[object]:
    return _snapshot(value) if isinstance(value, list) else []


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _require_positive_finite_number(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a positive finite number"))
        return
    if isinstance(value, float) and not math.isfinite(value):
        issues.append(blocker(field_name, f"{field_name} must be a positive finite number"))
        return
    if value <= 0:
        issues.append(blocker(field_name, f"{field_name} must be greater than 0"))


def _validate_calendar(value: object, issues: list[ValidationIssue]) -> list[str]:
    if not isinstance(value, list) or not value:
        issues.append(blocker("calendar_dates", "calendar_dates must be a non-empty list"))
        return []

    parsed: list[str] = []
    for index, item in enumerate(value):
        parsed_date = parse_iso_date(f"calendar_dates[{index}]", item, issues)
        if parsed_date is not None:
            parsed.append(parsed_date.isoformat())

    if parsed != sorted(parsed) or len(set(parsed)) != len(parsed):
        issues.append(blocker("calendar_dates", "calendar_dates must be sorted and unique"))
    return parsed


def _validate_rows(value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker("rows", "rows must be a non-empty list"))
        return
    for index, row in enumerate(value):
        prefix = f"rows[{index}]"
        parse_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_non_empty_string(f"{prefix}.asset_id", _mapping_value(row, "asset_id"), issues)
        _require_positive_finite_number(f"{prefix}.close", _mapping_value(row, "close"), issues)
        _require_non_empty_string(f"{prefix}.source", _mapping_value(row, "source"), issues)
        _require_non_empty_string(f"{prefix}.sync_batch_id", _mapping_value(row, "sync_batch_id"), issues)


@dataclass(frozen=True)
class BacktestPriceSchema:
    schema_version: object
    research_id: object
    start_date: object
    requested_end_date: object
    buffer_end_date: object
    max_horizon: object
    calendar_dates: object = field(default_factory=list)
    rows: object = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: object) -> "BacktestPriceSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            start_date=payload.get("start_date", ""),
            requested_end_date=payload.get("requested_end_date", ""),
            buffer_end_date=payload.get("buffer_end_date", ""),
            max_horizon=payload.get("max_horizon", 0),
            calendar_dates=_list_or_empty(payload.get("calendar_dates")),
            rows=_list_or_empty(payload.get("rows")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "start_date": self.start_date,
            "requested_end_date": self.requested_end_date,
            "buffer_end_date": self.buffer_end_date,
            "max_horizon": self.max_horizon,
            "calendar_dates": _snapshot(self.calendar_dates),
            "rows": _snapshot(self.rows),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        start = parse_iso_date("start_date", self.start_date, issues)
        requested_end = parse_iso_date("requested_end_date", self.requested_end_date, issues)
        buffer_end = parse_iso_date("buffer_end_date", self.buffer_end_date, issues)
        _require_positive_int("max_horizon", self.max_horizon, issues)
        _validate_calendar(self.calendar_dates, issues)
        _validate_rows(self.rows, issues)

        if start is not None and requested_end is not None and start > requested_end:
            issues.append(blocker("date_range", "start_date must be on or before requested_end_date"))
        if requested_end is not None and buffer_end is not None and buffer_end < requested_end:
            issues.append(blocker("buffer_end_date", "buffer_end_date must be on or after requested_end_date"))
        return ValidationResult(tuple(issues))
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.backtest_prices import BacktestPriceSchema
```

Add `"BacktestPriceSchema"` to `__all__`.

- [ ] **Step 4: Run schema tests and verify they pass**

Run:

```bash
pytest tests/test_backtest_price_schema.py -q
```

Expected:

```text
5 passed
```

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/schemas/backtest_prices.py src/quant_research/schemas/__init__.py tests/test_backtest_price_schema.py
git commit -m "feat: add backtest price schema"
```

## Task 2: Backtest Price Reader and DataAgent Artifact

**Files:**
- Modify: `src/quant_research/data/postgres_daily.py`
- Modify: `src/quant_research/data/__init__.py`
- Modify: `src/quant_research/agents/postgres_data.py`
- Test: `tests/test_postgres_daily_reader.py`
- Test: `tests/test_postgres_data_agent.py`

- [ ] **Step 1: Add failing reader tests**

Append to `tests/test_postgres_daily_reader.py`:

```python
def test_fetch_backtest_prices_extends_to_trading_day_buffer():
    rows = [
        make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
        make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
        make_daily_row(ts_code="000001.SZ", trade_date="20240104", close=Decimal("12.0")),
    ]
    connection = RecordingConnection(result_queue=[[{"trade_date": "20240102"}, {"trade_date": "20240103"}, {"trade_date": "20240104"}], rows])

    result = PostgresDailyBarReader(connection).fetch_backtest_prices(
        ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
    )

    assert result["research_id"] == "research-001"
    assert result["requested_end_date"] == "2024-01-02"
    assert result["buffer_end_date"] == "2024-01-04"
    assert result["max_horizon"] == 2
    assert result["calendar_dates"] == ["2024-01-02", "2024-01-03", "2024-01-04"]
    assert result["rows"][0]["close"] == 10.0
    assert set(result["rows"][0]) == {"date", "asset_id", "close", "source", "sync_batch_id"}


def test_fetch_backtest_prices_rejects_missing_buffer_calendar():
    connection = RecordingConnection(result_queue=[[{"trade_date": "20240102"}], []])

    with pytest.raises(ValueError, match="not enough trading days"):
        PostgresDailyBarReader(connection).fetch_backtest_prices(
            ("000001.SZ",), "2024-01-02", "2024-01-02", 2, "research-001"
        )
```

Add `import pytest` at the top of the file.

- [ ] **Step 2: Run reader tests and verify they fail**

Run:

```bash
pytest tests/test_postgres_daily_reader.py::test_fetch_backtest_prices_extends_to_trading_day_buffer tests/test_postgres_daily_reader.py::test_fetch_backtest_prices_rejects_missing_buffer_calendar -q
```

Expected:

```text
AttributeError: 'PostgresDailyBarReader' object has no attribute 'fetch_backtest_prices'
```

- [ ] **Step 3: Implement the reader method**

Add to `src/quant_research/data/postgres_daily.py`:

```python
BACKTEST_CALENDAR_SQL = """
SELECT DISTINCT trade_date
FROM fact_stock_daily
WHERE trade_date >= %(start_date)s
  AND ts_code = ANY(%(asset_ids)s)
ORDER BY trade_date
LIMIT %(limit)s
"""


def normalize_backtest_price_row(row: Mapping[str, Any]) -> dict[str, Any]:
    daily = normalize_daily_bar_row(row)
    return {
        "date": daily["date"],
        "asset_id": daily["asset_id"],
        "close": daily["close"],
        "source": daily["source"],
        "sync_batch_id": daily["sync_batch_id"],
    }
```

Add this method inside `PostgresDailyBarReader`:

```python
    def fetch_backtest_prices(
        self,
        asset_ids: Iterable[str],
        start_date: str,
        requested_end_date: str,
        max_horizon: int,
        research_id: str,
    ) -> dict[str, Any]:
        if isinstance(max_horizon, bool) or not isinstance(max_horizon, int) or max_horizon < 1:
            raise ValueError(f"max_horizon must be a positive integer: {max_horizon!r}")

        normalized_asset_ids = list(asset_ids)
        start_tushare = _iso_to_tushare_date(start_date)
        requested_end_tushare = _iso_to_tushare_date(requested_end_date)
        calendar_limit = max_horizon + 1

        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                BACKTEST_CALENDAR_SQL,
                {"asset_ids": normalized_asset_ids, "start_date": requested_end_tushare, "limit": calendar_limit},
            )
            calendar_buffer_rows = cursor.fetchall()

        calendar_buffer = [_parse_tushare_date(row["trade_date"]).isoformat() for row in calendar_buffer_rows]
        if len(calendar_buffer) < calendar_limit:
            raise ValueError(
                "not enough trading days after requested_end_date "
                f"for max_horizon={max_horizon}: got {len(calendar_buffer)} days"
            )

        buffer_end_date = calendar_buffer[max_horizon]
        rows = self.fetch_daily_bars(normalized_asset_ids, start_date, buffer_end_date)
        calendar_dates = sorted({row["date"] for row in rows})
        if start_date not in calendar_dates:
            calendar_dates.insert(0, start_date)
        if buffer_end_date not in calendar_dates:
            calendar_dates.append(buffer_end_date)
        calendar_dates = sorted(set(calendar_dates))

        return {
            "schema_version": "1.0",
            "research_id": research_id,
            "start_date": start_date,
            "requested_end_date": requested_end_date,
            "buffer_end_date": buffer_end_date,
            "max_horizon": max_horizon,
            "calendar_dates": calendar_dates,
            "rows": [normalize_backtest_price_row(row) for row in rows],
        }
```

Modify `src/quant_research/data/__init__.py` to export `normalize_backtest_price_row`.

- [ ] **Step 4: Run reader tests and verify they pass**

Run:

```bash
pytest tests/test_postgres_daily_reader.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 5: Add failing DataAgent artifact test**

Append to `tests/test_postgres_data_agent.py`:

```python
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
```

- [ ] **Step 6: Run the DataAgent test and verify it fails**

Run:

```bash
pytest tests/test_postgres_data_agent.py::test_postgres_data_agent_emits_backtest_prices_with_forward_buffer -q
```

Expected:

```text
AssertionError: assert 'backtest_prices' in ...
```

- [ ] **Step 7: Emit and validate backtest_prices**

Modify imports in `src/quant_research/agents/postgres_data.py`:

```python
from quant_research.schemas import BacktestPriceSchema, DataQualityCheck, Severity, ValidationIssue
```

Inside `run`, after `rows = PostgresDailyBarReader(...).fetch_daily_bars(...)`, create one reader and fetch both surfaces:

```python
                    reader = PostgresDailyBarReader(connection)
                    rows = reader.fetch_daily_bars(
                        resolution.asset_ids,
                        str(context.config.start_date),
                        str(context.config.end_date),
                    )
                    backtest_prices_payload = reader.fetch_backtest_prices(
                        resolution.asset_ids,
                        str(context.config.start_date),
                        str(context.config.end_date),
                        max(context.config.forward_returns),
                        context.research_id,
                    )
```

After quality validation, create and validate:

```python
        backtest_prices = BacktestPriceSchema.from_dict(backtest_prices_payload)
        backtest_price_validation = backtest_prices.validate()
        if backtest_price_validation.has_blockers:
            first_issue = backtest_price_validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                artifacts={"data_quality": quality},
                issues=(
                    ValidationIssue(
                        field=f"backtest_prices.{first_issue.field}",
                        severity=Severity.BLOCKER,
                        message=first_issue.message,
                    ),
                ),
            )
```

Return:

```python
            artifacts={
                "data_quality": quality,
                "factor_input": bundle.to_dict(),
                "backtest_prices": backtest_prices,
            },
```

- [ ] **Step 8: Update existing DataAgent tests for the extra reader queries**

Existing `PostgresDataAgent` tests that expect only one daily query must add the calendar and buffered price query results to their `FakeConnection(result_queue=...)`.

For asset-universe happy path tests, use this queue shape:

```python
connection = FakeConnection(
    result_queue=[
        [make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0"))],
        [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
        [
            make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
            make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
        ],
    ]
)
```

For index-universe happy path tests, use this queue shape:

```python
connection = FakeConnection(
    result_queue=[
        [{"con_code": "000001.SZ"}, {"con_code": "000002.SZ"}],
        [
            make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
            make_daily_row(ts_code="000002.SZ", trade_date="20240102", close=Decimal("20.0")),
        ],
        [{"trade_date": "20240102"}, {"trade_date": "20240103"}],
        [
            make_daily_row(ts_code="000001.SZ", trade_date="20240102", close=Decimal("10.0")),
            make_daily_row(ts_code="000002.SZ", trade_date="20240102", close=Decimal("20.0")),
            make_daily_row(ts_code="000001.SZ", trade_date="20240103", close=Decimal("11.0")),
            make_daily_row(ts_code="000002.SZ", trade_date="20240103", close=Decimal("21.0")),
        ],
    ]
)
```

Where a test uses `valid_config()` unchanged, also override `forward_returns` to `[1]` so the fake calendar only needs one buffer day:

```python
config = valid_config().from_dict({**valid_config().to_dict(), "forward_returns": [1]})
```

Update assertions that previously expected:

```python
assert set(result.artifacts) == {"data_quality", "factor_input"}
```

to:

```python
assert set(result.artifacts) == {"data_quality", "factor_input", "backtest_prices"}
```

- [ ] **Step 9: Run DataAgent tests**

Run:

```bash
pytest tests/test_postgres_data_agent.py tests/test_postgres_daily_reader.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 10: Commit**

Run:

```bash
git add src/quant_research/data/postgres_daily.py src/quant_research/data/__init__.py src/quant_research/agents/postgres_data.py tests/test_postgres_daily_reader.py tests/test_postgres_data_agent.py
git commit -m "feat: emit backtest price artifact"
```

## Task 3: Point-in-Time PythonFactorAgent

**Files:**
- Modify: `src/quant_research/factors/contracts.py`
- Modify: `src/quant_research/factors/python_agent.py`
- Modify: `tests/fixtures/sample_factors.py`
- Test: `tests/test_python_factor_agent.py`

- [ ] **Step 1: Add failing point-in-time tests**

Append to `tests/fixtures/sample_factors.py`:

```python
CALL_COUNTS = []


def point_in_time_close_to_open(*, rows, parameters, context):
    del parameters
    CALL_COUNTS.append({"evaluation_date": context.evaluation_date, "row_dates": sorted({row["date"] for row in rows})})
    return [
        {
            "date": row["date"],
            "asset_id": row["asset_id"],
            "factor_name": context.factor_name,
            "factor_value": round(row["close"] / row["open"] - 1.0, 10),
            "metadata": {"source": "point_in_time_fixture"},
        }
        for row in rows
        if row["date"] == context.evaluation_date
    ]


def future_date_factor(*, rows, parameters, context):
    del rows, parameters
    return [
        {
            "date": "2024-01-03",
            "asset_id": "000001.SZ",
            "factor_name": context.factor_name,
            "factor_value": 1.0,
            "metadata": {},
        }
    ]
```

Append to `tests/test_python_factor_agent.py`:

```python
from tests.fixtures import sample_factors


def multi_date_rows():
    return [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-03", "asset_id": "000001.SZ", "open": 11.0, "close": 10.0},
    ]


def test_python_factor_agent_executes_with_point_in_time_prefix_rows():
    sample_factors.CALL_COUNTS.clear()
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=multi_date_rows()),
            loader=_InjectedLoader(sample_factors.point_in_time_close_to_open),
        ).run(agent_context(tmpdir, function="point_in_time_close_to_open"))

    assert result.status == AgentStatus.PASSED
    assert sample_factors.CALL_COUNTS == [
        {"evaluation_date": "2024-01-02", "row_dates": ["2024-01-02"]},
        {"evaluation_date": "2024-01-03", "row_dates": ["2024-01-02", "2024-01-03"]},
    ]
    assert [row.date for row in result.artifacts["factor_values"].rows] == ["2024-01-02", "2024-01-03"]
    assert all(row.metadata["execution_mode"] == "point_in_time_prefix" for row in result.artifacts["factor_values"].rows)


def test_python_factor_agent_blocks_future_output_date():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(
            input_bundle=FactorInputBundle(rows=multi_date_rows()[:1]),
            loader=_InjectedLoader(sample_factors.future_date_factor),
        ).run(agent_context(tmpdir, function="future_date_factor"))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.output.date"
    assert "evaluation_date" in result.issues[0].message
```

- [ ] **Step 2: Run point-in-time tests and verify they fail**

Run:

```bash
pytest tests/test_python_factor_agent.py::test_python_factor_agent_executes_with_point_in_time_prefix_rows tests/test_python_factor_agent.py::test_python_factor_agent_blocks_future_output_date -q
```

Expected:

```text
AttributeError: 'FactorExecutionContext' object has no attribute 'evaluation_date'
```

- [ ] **Step 3: Add evaluation_date to the context**

Modify `src/quant_research/factors/contracts.py`:

```python
@dataclass(frozen=True)
class FactorExecutionContext:
    research_id: str
    start_date: str
    end_date: str
    frequency: str
    factor_name: str
    module: str
    function: str
    evaluation_date: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "research_id": self.research_id,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor_name": self.factor_name,
            "module": self.module,
            "function": self.function,
            "evaluation_date": self.evaluation_date,
        }
```

Update `test_factor_context_returns_expected_context` to include `"evaluation_date": ""`.

- [ ] **Step 4: Implement point-in-time execution loop**

In `src/quant_research/factors/python_agent.py`, replace the single callable invocation with:

```python
        all_rows = resolved_bundle.rows_as_dicts()
        evaluation_dates = sorted(
            {
                row.get("date")
                for row in all_rows
                if isinstance(row.get("date"), str)
                and str(context.config.start_date) <= row.get("date") <= str(context.config.end_date)
            }
        )
        output_rows = []
        for evaluation_date in evaluation_dates:
            date_context = FactorExecutionContext(
                research_id=context.research_id,
                start_date=context.config.start_date,
                end_date=context.config.end_date,
                frequency=context.config.frequency,
                factor_name=factor_name,
                module=str(module_name) if isinstance(module_name, str) else "",
                function=str(function_name) if isinstance(function_name, str) else "",
                evaluation_date=evaluation_date,
            )
            prefix_rows = [row for row in all_rows if isinstance(row.get("date"), str) and row["date"] <= evaluation_date]
            try:
                daily_rows = load_result.callable(
                    rows=prefix_rows,
                    parameters=dict(raw_parameters),
                    context=date_context,
                )
            except Exception as error:
                return AgentResult(
                    stage=self.name,
                    status=AgentStatus.BLOCKED,
                    issues=(
                        _blocker(
                            "factor.execution",
                            f"factor function raised {error.__class__.__name__}: {error}",
                        ),
                    ),
                )
            if not isinstance(daily_rows, list):
                return AgentResult(
                    stage=self.name,
                    status=AgentStatus.BLOCKED,
                    issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
                )
            for row in daily_rows:
                if not isinstance(row, Mapping):
                    return AgentResult(
                        stage=self.name,
                        status=AgentStatus.BLOCKED,
                        issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
                    )
                if row.get("date") != evaluation_date:
                    return AgentResult(
                        stage=self.name,
                        status=AgentStatus.BLOCKED,
                        issues=(
                            _blocker(
                                "factor.output.date",
                                f"factor output date {row.get('date')!r} must equal evaluation_date {evaluation_date!r}",
                            ),
                        ),
                    )
                metadata = row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {}
                output_rows.append(
                    {
                        **row,
                        "metadata": {
                            **dict(metadata),
                            "execution_mode": "point_in_time_prefix",
                            "evaluation_date": evaluation_date,
                        },
                    }
                )
```

Remove the old single-call block and keep the existing `FactorValueSchema` validation after `output_rows` is built.

- [ ] **Step 5: Run factor tests**

Run:

```bash
pytest tests/test_python_factor_agent.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 6: Commit**

Run:

```bash
git add src/quant_research/factors/contracts.py src/quant_research/factors/python_agent.py tests/fixtures/sample_factors.py tests/test_python_factor_agent.py
git commit -m "feat: isolate factor execution by evaluation date"
```

## Task 4: CrossSectionalBacktestEngine

**Files:**
- Create: `src/quant_research/backtest/__init__.py`
- Create: `src/quant_research/backtest/engine.py`
- Test: `tests/test_backtest_engine.py`

- [ ] **Step 1: Write failing engine tests**

Create `tests/test_backtest_engine.py`:

```python
import pytest

from quant_research.backtest import CrossSectionalBacktestEngine
from quant_research.schemas import BacktestPriceSchema, FactorValueSchema


def factor_values():
    return FactorValueSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "rows": [
                {"date": "2024-01-02", "asset_id": "A", "factor_name": "toy", "factor_value": 1.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "B", "factor_name": "toy", "factor_value": 2.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "C", "factor_name": "toy", "factor_value": 3.0, "metadata": {}},
                {"date": "2024-01-02", "asset_id": "D", "factor_name": "toy", "factor_value": 4.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "A", "factor_name": "toy", "factor_value": 4.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "B", "factor_name": "toy", "factor_value": 3.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "C", "factor_name": "toy", "factor_value": 2.0, "metadata": {}},
                {"date": "2024-01-03", "asset_id": "D", "factor_name": "toy", "factor_value": 1.0, "metadata": {}},
            ],
        }
    )


def backtest_prices():
    closes = {
        ("2024-01-02", "A"): 10.0, ("2024-01-02", "B"): 10.0, ("2024-01-02", "C"): 10.0, ("2024-01-02", "D"): 10.0,
        ("2024-01-03", "A"): 11.0, ("2024-01-03", "B"): 12.0, ("2024-01-03", "C"): 13.0, ("2024-01-03", "D"): 14.0,
        ("2024-01-04", "A"): 12.0, ("2024-01-04", "B"): 12.0, ("2024-01-04", "C"): 12.0, ("2024-01-04", "D"): 12.0,
    }
    rows = [
        {"date": date, "asset_id": asset, "close": close, "source": "fixture", "sync_batch_id": "batch"}
        for (date, asset), close in sorted(closes.items())
    ]
    return BacktestPriceSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "start_date": "2024-01-02",
            "requested_end_date": "2024-01-03",
            "buffer_end_date": "2024-01-04",
            "max_horizon": 1,
            "calendar_dates": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "rows": rows,
        }
    )


def test_engine_computes_ic_groups_dual_long_short_coverage_and_turnover():
    result = CrossSectionalBacktestEngine().run(
        research_id="research-001",
        factor_name="toy",
        forward_return_horizons=[1],
        group_count=2,
        costs={"commission_bps": 3.0, "slippage_bps": 5.0},
        factor_values=factor_values(),
        backtest_prices=backtest_prices(),
    )

    payload = result.to_dict()
    assert result.validate().passed
    assert payload["forward_return_horizons"] == [1]
    assert payload["ic_series"][0]["date"] == "2024-01-02"
    assert payload["ic_series"][0]["value"] == pytest.approx(1.0)
    assert payload["rank_ic_series"][0]["value"] == pytest.approx(1.0)
    assert payload["group_returns"][0] == {"date": "2024-01-02", "horizon": 1, "group": 1, "return": 0.15, "asset_count": 2}
    assert payload["group_returns"][1] == {"date": "2024-01-02", "horizon": 1, "group": 2, "return": 0.35, "asset_count": 2}
    assert {"date": "2024-01-02", "horizon": 1, "return": 0.2, "long_group": 2, "short_group": 1} in payload["long_short_returns"]
    assert {"date": "2024-01-02", "horizon": 1, "return": -0.2, "long_group": 1, "short_group": 2} in payload["long_short_returns"]
    assert payload["coverage"][0] == {"date": "2024-01-02", "asset_count": 4, "factor_count": 4, "coverage": 1.0}
    assert any(row["portfolio"] == "high_minus_low" for row in payload["turnover"])
    assert payload["assumptions"]["price_rule"] == "close_to_forward_close"
    assert payload["assumptions"]["cost_application"] == "gross_returns_only"
    assert payload["warnings"]


def test_engine_blocks_when_no_forward_pairs_exist():
    prices = BacktestPriceSchema.from_dict({**backtest_prices().to_dict(), "rows": backtest_prices().to_dict()["rows"][:4]})

    with pytest.raises(ValueError, match="no valid forward return pairs"):
        CrossSectionalBacktestEngine().run(
            research_id="research-001",
            factor_name="toy",
            forward_return_horizons=[1],
            group_count=2,
            costs={},
            factor_values=factor_values(),
            backtest_prices=prices,
        )
```

- [ ] **Step 2: Run engine tests and verify they fail**

Run:

```bash
pytest tests/test_backtest_engine.py -q
```

Expected:

```text
ModuleNotFoundError: No module named 'quant_research.backtest'
```

- [ ] **Step 3: Implement the engine**

Create `src/quant_research/backtest/__init__.py`:

```python
from quant_research.backtest.engine import CrossSectionalBacktestEngine

__all__ = ["CrossSectionalBacktestEngine"]
```

Create `src/quant_research/backtest/engine.py` with these public methods and helpers:

```python
from __future__ import annotations

from collections import defaultdict
import math
from statistics import mean, pstdev
from typing import Any

from quant_research.schemas import BacktestPriceSchema, BacktestResultSchema, FactorValueSchema


class CrossSectionalBacktestEngine:
    def run(
        self,
        *,
        research_id: str,
        factor_name: str,
        forward_return_horizons: list[int],
        group_count: int,
        costs: dict[str, Any],
        factor_values: FactorValueSchema,
        backtest_prices: BacktestPriceSchema,
    ) -> BacktestResultSchema:
        calendar = list(backtest_prices.calendar_dates)
        prices = {
            (row["date"], row["asset_id"]): float(row["close"])
            for row in backtest_prices.rows
            if isinstance(row, dict)
        }
        factors_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in factor_values.to_dict()["rows"]:
            factors_by_date[row["date"]].append(row)

        ic_series = []
        rank_ic_series = []
        group_returns = []
        long_short_returns = []
        coverage = []
        turnover = []
        warnings = [
            "Using raw unadjusted daily close prices.",
            "Commission and slippage are recorded in assumptions but not applied to returns.",
            "Trade halts, price limits, liquidity, capacity, and historical index membership reconstruction are not modeled.",
        ]
        portfolios_by_direction: dict[str, list[tuple[str, dict[str, float]]]] = {"high_minus_low": [], "low_minus_high": []}
        valid_pair_count = 0

        for date in sorted(factors_by_date):
            current_assets = {asset for (price_date, asset), _close in prices.items() if price_date == date}
            factor_rows = factors_by_date[date]
            factor_count = len([row for row in factor_rows if (date, row["asset_id"]) in prices])
            if current_assets:
                coverage.append(
                    {
                        "date": date,
                        "asset_count": len(current_assets),
                        "factor_count": factor_count,
                        "coverage": factor_count / len(current_assets),
                    }
                )

            for horizon in forward_return_horizons:
                target_date = _target_date(calendar, date, horizon)
                if target_date is None:
                    warnings.append(f"Skipped {date} horizon {horizon}: target date outside backtest calendar.")
                    continue

                cross_section = []
                for row in factor_rows:
                    asset_id = row["asset_id"]
                    current_close = prices.get((date, asset_id))
                    target_close = prices.get((target_date, asset_id))
                    if current_close is None or target_close is None:
                        continue
                    cross_section.append(
                        {
                            "asset_id": asset_id,
                            "factor_value": float(row["factor_value"]),
                            "forward_return": target_close / current_close - 1.0,
                        }
                    )
                if not cross_section:
                    continue
                valid_pair_count += len(cross_section)

                if len(cross_section) >= 2:
                    factor_vector = [row["factor_value"] for row in cross_section]
                    return_vector = [row["forward_return"] for row in cross_section]
                    pearson = _pearson(factor_vector, return_vector)
                    spearman = _spearman(factor_vector, return_vector)
                    if pearson is not None:
                        ic_series.append({"date": date, "horizon": horizon, "value": pearson, "sample_size": len(cross_section)})
                    if spearman is not None:
                        rank_ic_series.append({"date": date, "horizon": horizon, "value": spearman, "sample_size": len(cross_section)})

                if len(cross_section) < group_count:
                    warnings.append(f"Skipped group returns for {date} horizon {horizon}: sample size below group_count.")
                    continue

                groups = _assign_groups(cross_section, group_count)
                group_mean_returns = {group: mean(row["forward_return"] for row in members) for group, members in groups.items()}
                for group, members in sorted(groups.items()):
                    group_returns.append(
                        {
                            "date": date,
                            "horizon": horizon,
                            "group": group,
                            "return": group_mean_returns[group],
                            "asset_count": len(members),
                        }
                    )
                low_group = 1
                high_group = group_count
                high_minus_low = group_mean_returns[high_group] - group_mean_returns[low_group]
                low_minus_high = -high_minus_low
                long_short_returns.extend(
                    [
                        {"date": date, "horizon": horizon, "return": high_minus_low, "long_group": high_group, "short_group": low_group},
                        {"date": date, "horizon": horizon, "return": low_minus_high, "long_group": low_group, "short_group": high_group},
                    ]
                )
                portfolios_by_direction["high_minus_low"].append((date, _portfolio_weights(groups[high_group], groups[low_group])))
                portfolios_by_direction["low_minus_high"].append((date, _portfolio_weights(groups[low_group], groups[high_group])))

        if valid_pair_count == 0:
            raise ValueError("no valid forward return pairs")
        if not ic_series and not group_returns:
            raise ValueError("no valid cross-sections remain for requested horizons")

        for direction, dated_weights in portfolios_by_direction.items():
            turnover.extend(_turnover_rows(direction, dated_weights))

        summary_metrics = _summary_metrics(forward_return_horizons, ic_series, rank_ic_series, long_short_returns, turnover, coverage)
        return BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": research_id,
                "factor_name": factor_name,
                "forward_return_horizons": forward_return_horizons,
                "ic_series": ic_series,
                "rank_ic_series": rank_ic_series,
                "summary_metrics": summary_metrics,
                "group_returns": group_returns,
                "long_short_returns": long_short_returns,
                "turnover": turnover,
                "coverage": coverage,
                "assumptions": {
                    "price_rule": "close_to_forward_close",
                    "adjustment": "raw_unadjusted_close",
                    "cost_application": "gross_returns_only",
                    "costs": costs,
                },
                "warnings": warnings,
            }
        )
```

Implement helper functions in the same file:

```python
def _target_date(calendar: list[str], date: str, horizon: int) -> str | None:
    try:
        index = calendar.index(date)
    except ValueError:
        return None
    target_index = index + horizon
    return calendar[target_index] if target_index < len(calendar) else None


def _pearson(left: list[float], right: list[float]) -> float | None:
    left_mean = mean(left)
    right_mean = mean(right)
    numerator = sum((x - left_mean) * (y - right_mean) for x, y in zip(left, right, strict=True))
    left_ss = sum((x - left_mean) ** 2 for x in left)
    right_ss = sum((y - right_mean) ** 2 for y in right)
    denominator = math.sqrt(left_ss * right_ss)
    if denominator == 0:
        return None
    return numerator / denominator


def _average_ranks(values: list[float]) -> list[float]:
    sorted_pairs = sorted(enumerate(values), key=lambda item: item[1])
    ranks = [0.0] * len(values)
    index = 0
    while index < len(sorted_pairs):
        end = index
        while end + 1 < len(sorted_pairs) and sorted_pairs[end + 1][1] == sorted_pairs[index][1]:
            end += 1
        average_rank = (index + 1 + end + 1) / 2
        for offset in range(index, end + 1):
            ranks[sorted_pairs[offset][0]] = average_rank
        index = end + 1
    return ranks


def _spearman(left: list[float], right: list[float]) -> float | None:
    return _pearson(_average_ranks(left), _average_ranks(right))


def _assign_groups(rows: list[dict[str, Any]], group_count: int) -> dict[int, list[dict[str, Any]]]:
    ordered = sorted(rows, key=lambda row: (row["factor_value"], row["asset_id"]))
    groups: dict[int, list[dict[str, Any]]] = {group: [] for group in range(1, group_count + 1)}
    for index, row in enumerate(ordered):
        group = min(group_count, int(index * group_count / len(ordered)) + 1)
        groups[group].append(row)
    return groups


def _portfolio_weights(long_rows: list[dict[str, Any]], short_rows: list[dict[str, Any]]) -> dict[str, float]:
    weights: dict[str, float] = {}
    for row in long_rows:
        weights[row["asset_id"]] = weights.get(row["asset_id"], 0.0) + 1.0 / len(long_rows)
    for row in short_rows:
        weights[row["asset_id"]] = weights.get(row["asset_id"], 0.0) - 1.0 / len(short_rows)
    return weights


def _turnover_rows(portfolio: str, dated_weights: list[tuple[str, dict[str, float]]]) -> list[dict[str, Any]]:
    rows = []
    previous: dict[str, float] | None = None
    for date, weights in dated_weights:
        if previous is not None:
            assets = set(previous) | set(weights)
            value = 0.5 * sum(abs(weights.get(asset, 0.0) - previous.get(asset, 0.0)) for asset in assets)
            rows.append({"date": date, "portfolio": portfolio, "value": value})
        previous = weights
    return rows


def _summary_metrics(
    horizons: list[int],
    ic_series: list[dict[str, Any]],
    rank_ic_series: list[dict[str, Any]],
    long_short_returns: list[dict[str, Any]],
    turnover: list[dict[str, Any]],
    coverage: list[dict[str, Any]],
) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for horizon in horizons:
        ic_values = [row["value"] for row in ic_series if row["horizon"] == horizon]
        rank_values = [row["value"] for row in rank_ic_series if row["horizon"] == horizon]
        high_minus_low = [
            row["return"] for row in long_short_returns if row["horizon"] == horizon and row["long_group"] > row["short_group"]
        ]
        low_minus_high = [
            row["return"] for row in long_short_returns if row["horizon"] == horizon and row["long_group"] < row["short_group"]
        ]
        metrics[f"h{horizon}.ic_mean"] = mean(ic_values) if ic_values else 0.0
        metrics[f"h{horizon}.ic_std"] = pstdev(ic_values) if len(ic_values) > 1 else 0.0
        metrics[f"h{horizon}.icir"] = metrics[f"h{horizon}.ic_mean"] / metrics[f"h{horizon}.ic_std"] if metrics[f"h{horizon}.ic_std"] else 0.0
        metrics[f"h{horizon}.rank_ic_mean"] = mean(rank_values) if rank_values else 0.0
        metrics[f"h{horizon}.rank_ic_std"] = pstdev(rank_values) if len(rank_values) > 1 else 0.0
        metrics[f"h{horizon}.rank_icir"] = metrics[f"h{horizon}.rank_ic_mean"] / metrics[f"h{horizon}.rank_ic_std"] if metrics[f"h{horizon}.rank_ic_std"] else 0.0
        metrics[f"h{horizon}.high_minus_low_mean"] = mean(high_minus_low) if high_minus_low else 0.0
        metrics[f"h{horizon}.low_minus_high_mean"] = mean(low_minus_high) if low_minus_high else 0.0
    for portfolio in ("high_minus_low", "low_minus_high"):
        values = [row["value"] for row in turnover if row["portfolio"] == portfolio]
        metrics[f"{portfolio}.turnover_mean"] = mean(values) if values else 0.0
    metrics["coverage_mean"] = mean(row["coverage"] for row in coverage) if coverage else 0.0
    return metrics
```

- [ ] **Step 4: Run engine tests**

Run:

```bash
pytest tests/test_backtest_engine.py -q
```

Expected:

```text
2 passed
```

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/backtest/__init__.py src/quant_research/backtest/engine.py tests/test_backtest_engine.py
git commit -m "feat: add cross sectional backtest engine"
```

## Task 5: Real BacktestAgent

**Files:**
- Create: `src/quant_research/agents/backtest.py`
- Modify: `src/quant_research/agents/__init__.py`
- Modify: `src/quant_research/agents/stubs.py`
- Test: `tests/test_backtest_agent.py`

- [ ] **Step 1: Write failing BacktestAgent tests**

Create `tests/test_backtest_agent.py`:

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import BacktestAgent
from quant_research.orchestration import AgentContext, AgentStatus
from quant_research.schemas import Severity
from tests.test_backtest_engine import backtest_prices, factor_values
from tests.test_research_orchestrator import valid_config


def write_json(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def context_with_artifacts(tmpdir, artifact_paths):
    return AgentContext(
        research_id="research-001",
        config=valid_config(),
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
        blocked_report["checks"][0] = {**blocked_report["checks"][0], "severity": "blocker", "passed": False, "evidence": "leak"}
        paths["lookahead_report"] = str(write_json(Path(tmpdir) / "lookahead_report.json", blocked_report))

        result = BacktestAgent().run(context_with_artifacts(tmpdir, paths))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "lookahead.fixture"
    assert "leak" in result.issues[0].message
```

- [ ] **Step 2: Run BacktestAgent tests and verify they fail**

Run:

```bash
pytest tests/test_backtest_agent.py -q
```

Expected:

```text
AssertionError
```

The imported `BacktestAgent` is still the stub and returns a dict with `stub`.

- [ ] **Step 3: Implement real BacktestAgent**

Create `src/quant_research/agents/backtest.py`:

```python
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
            artifact_paths, "factor_values", FactorValueSchema, "backtest.factor_values"
        )
        if issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(issue,))

        backtest_prices, issue = _load_schema_artifact(
            artifact_paths, "backtest_prices", BacktestPriceSchema, "backtest.backtest_prices"
        )
        if issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(issue,))

        lookahead_report, issue = _load_schema_artifact(
            artifact_paths, "lookahead_report", LookaheadReportSchema, "backtest.lookahead_report"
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
```

Modify `src/quant_research/agents/__init__.py`:

```python
from quant_research.agents.backtest import BacktestAgent
from quant_research.agents.stubs import DataAgent, FactorAgent, ReportAgent, StatAgent
```

Remove `BacktestAgent` from the `stubs` import list. Keeping the class in `stubs.py` is acceptable if no package import points to it.

- [ ] **Step 4: Run BacktestAgent tests**

Run:

```bash
pytest tests/test_backtest_agent.py tests/test_backtest_engine.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/agents/backtest.py src/quant_research/agents/__init__.py tests/test_backtest_agent.py
git commit -m "feat: add real backtest agent"
```

## Task 6: Orchestrator Integration and Roadmap Status

**Files:**
- Modify: `tests/test_research_orchestrator.py`
- Modify: `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md`

- [ ] **Step 1: Add failing orchestrator integration test**

Append to `tests/test_research_orchestrator.py`:

```python
from quant_research.schemas import BacktestPriceSchema, LookaheadReportSchema


class FixtureDataAgent(BaseAgent):
    name = "data"

    def run(self, context):
        factor_input = FactorInputBundle(
            rows=[
                {"date": "2024-01-02", "asset_id": "A", "open": 10.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "B", "open": 10.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "C", "open": 10.0, "close": 10.0, "as_of_date": "2024-01-02"},
                {"date": "2024-01-02", "asset_id": "D", "open": 10.0, "close": 10.0, "as_of_date": "2024-01-02"},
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

    assert result.status == RunStatus.COMPLETED
    payload = json.loads(Path(result.artifact_paths["backtest_result"]).read_text())
    assert "stub" not in payload
    assert payload["ic_series"]
    assert payload["long_short_returns"]
```

This test intentionally uses the real package `BacktestAgent` default, while injecting deterministic data and audit agents.

- [ ] **Step 2: Run the integration test and verify it fails before all integration wiring is complete**

Run:

```bash
pytest tests/test_research_orchestrator.py::test_orchestrator_writes_real_backtest_result_with_data_price_artifact -q
```

Expected before fixes:

```text
FAILED
```

- [ ] **Step 3: Run orchestrator integration tests**

Run:

```bash
pytest tests/test_research_orchestrator.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 4: Update roadmap status**

Modify `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md` under `## Stage 3: Real BacktestAgent MVP`:

```markdown
Status: completed on 2026-07-01. Verification: full test suite passed.
```

Also update the "Distance to a Real PG Quantitative Loop" paragraph so it says Stage 3 is complete and the next development task is Stage 4, the real `StatAgent` MVP.

- [ ] **Step 5: Commit**

Run:

```bash
git add tests/test_research_orchestrator.py docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md
git commit -m "test: integrate real backtest agent workflow"
```

## Task 7: Full Verification

**Files:**
- Inspect all modified files.

- [ ] **Step 1: Run focused test groups**

Run:

```bash
pytest tests/test_backtest_price_schema.py tests/test_postgres_daily_reader.py tests/test_postgres_data_agent.py tests/test_python_factor_agent.py tests/test_backtest_engine.py tests/test_backtest_agent.py tests/test_research_orchestrator.py -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 2: Run full test suite**

Run:

```bash
pytest -q
```

Expected:

```text
all tests passed
```

- [ ] **Step 3: Check for whitespace and repository state**

Run:

```bash
git diff --check
git status --short --branch
```

Expected:

```text
git diff --check exits 0
## codex/stage
```

The branch line may include ahead/behind metadata depending on local git state. There should be no unstaged source changes after commits.

- [ ] **Step 4: Review final artifact contracts**

Run:

```bash
python - <<'PY'
from quant_research.schemas import BacktestPriceSchema, BacktestResultSchema
from quant_research.agents import BacktestAgent

print(BacktestPriceSchema.__name__)
print(BacktestResultSchema.__name__)
print(BacktestAgent.__module__)
PY
```

Expected:

```text
BacktestPriceSchema
BacktestResultSchema
quant_research.agents.backtest
```

- [ ] **Step 5: Final commit if verification changed docs**

If only roadmap verification text changed after the prior commit, run:

```bash
git add docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md
git commit -m "docs: mark backtest stage complete"
```

If no files changed, skip this commit.
