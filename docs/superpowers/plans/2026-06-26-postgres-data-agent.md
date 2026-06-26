# PostgreSQL Data Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a real local `PostgresDataAgent` that reads daily bars from PostgreSQL-backed `fact_stock_daily`, writes `factor_input.json`, and lets `PythonFactorAgent` consume that artifact in an orchestrated run.

**Architecture:** Add a focused `quant_research.data` package for PostgreSQL daily row reading, universe resolution, and data quality construction. Add a real `PostgresDataAgent` under `quant_research.agents`, keep default stub agents unchanged, and extend `PythonFactorAgent` to load `factor_input.json` only when no input bundle was injected.

**Tech Stack:** Python standard library dataclasses/pathlib/json/decimal/date utilities, existing `psycopg` dependency, existing schema and orchestration protocols, pytest/unittest test style with fake DB connections.

---

## File Structure

- Modify: `src/quant_research/factors/contracts.py`
  - Add `FactorInputBundle.to_dict()` and `FactorInputBundle.from_dict()`.
- Modify: `src/quant_research/factors/python_agent.py`
  - Load `factor_input.json` artifact when no bundle is explicitly injected.
- Create: `src/quant_research/data/__init__.py`
  - Public exports for data adapter primitives.
- Create: `src/quant_research/data/postgres_daily.py`
  - `PostgresDailyBarReader`, daily SQL constants, date and numeric normalization.
- Create: `src/quant_research/data/universe.py`
  - `UniverseResolution`, `PostgresUniverseResolver`.
- Create: `src/quant_research/data/quality.py`
  - `build_daily_data_quality()` and required field constants.
- Create: `src/quant_research/agents/postgres_data.py`
  - `PostgresDataAgent`.
- Modify: `src/quant_research/agents/__init__.py`
  - Export `PostgresDataAgent` without replacing stub `DataAgent`.
- Create: `tests/fixtures/fake_postgres.py`
  - Fake connection/cursor helpers for deterministic DB tests.
- Modify: `tests/test_factor_contracts.py`
  - Add bundle serialization tests.
- Modify: `tests/test_python_factor_agent.py`
  - Add artifact loading tests.
- Create: `tests/test_postgres_daily_reader.py`
  - Reader normalization and SQL tests.
- Create: `tests/test_postgres_universe.py`
  - Universe resolver tests.
- Create: `tests/test_postgres_data_quality.py`
  - Data quality tests.
- Create: `tests/test_postgres_data_agent.py`
  - Agent blocker/success tests.
- Modify: `tests/test_research_orchestrator.py`
  - Add fake-DB orchestrator integration test.

## Task 1: FactorInputBundle Serialization

**Files:**
- Modify: `src/quant_research/factors/contracts.py`
- Modify: `tests/test_factor_contracts.py`

- [ ] **Step 1: Write failing serialization tests**

Append to `tests/test_factor_contracts.py`:

```python
def test_factor_input_bundle_round_trips_to_dict():
    bundle = FactorInputBundle(
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
                "source": "postgres.fact_stock_daily",
            }
        ],
        source="postgres.fact_stock_daily",
        field_availability={"open": "trade_date", "close": "trade_date"},
        research_id="research-001",
        metadata={"row_count": 1, "asset_count": 1, "date_count": 1},
    )

    payload = bundle.to_dict()
    restored = FactorInputBundle.from_dict(payload)

    assert payload == {
        "schema_version": "1.0",
        "research_id": "research-001",
        "rows": [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
                "source": "postgres.fact_stock_daily",
            }
        ],
        "source": "postgres.fact_stock_daily",
        "field_availability": {"open": "trade_date", "close": "trade_date"},
        "metadata": {"row_count": 1, "asset_count": 1, "date_count": 1},
    }
    assert restored.to_dict() == payload
    assert restored.rows_as_dicts() == payload["rows"]


def test_factor_input_bundle_from_dict_copies_payload():
    payload = {
        "schema_version": "1.0",
        "research_id": "research-001",
        "rows": [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0}],
        "source": "postgres.fact_stock_daily",
        "field_availability": {"open": "trade_date"},
        "metadata": {"row_count": 1},
    }

    bundle = FactorInputBundle.from_dict(payload)
    payload["rows"][0]["open"] = 99.0
    payload["field_availability"]["open"] = "changed"
    payload["metadata"]["row_count"] = 99

    assert bundle.rows_as_dicts() == [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0}]
    assert dict(bundle.field_availability) == {"open": "trade_date"}
    assert dict(bundle.metadata) == {"row_count": 1}
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py -q
```

Expected: FAIL because `FactorInputBundle` does not accept `research_id` and has no `to_dict/from_dict`.

- [ ] **Step 3: Implement serialization**

Modify `src/quant_research/factors/contracts.py`:

```python
@dataclass(frozen=True)
class FactorInputBundle:
    rows: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    source: str = "injected"
    field_availability: Mapping[str, str] = field(default_factory=dict)
    research_id: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __init__(
        self,
        rows: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...] = (),
        source: str = "injected",
        field_availability: Mapping[str, str] | None = None,
        research_id: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        copied_rows = tuple(MappingProxyType(dict(row)) for row in rows)
        object.__setattr__(self, "rows", copied_rows)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "field_availability", MappingProxyType(dict(field_availability or {})))
        object.__setattr__(self, "research_id", research_id)
        object.__setattr__(self, "metadata", MappingProxyType(dict(metadata or {})))

    @classmethod
    def from_dict(cls, payload: object) -> "FactorInputBundle":
        payload = payload if isinstance(payload, dict) else {}
        rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
        field_availability = payload.get("field_availability")
        metadata = payload.get("metadata")
        return cls(
            rows=rows,
            source=payload.get("source", "artifact") if isinstance(payload.get("source", "artifact"), str) else "artifact",
            field_availability=field_availability if isinstance(field_availability, dict) else {},
            research_id=payload.get("research_id", "") if isinstance(payload.get("research_id", ""), str) else "",
            metadata=metadata if isinstance(metadata, dict) else {},
        )

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "research_id": self.research_id,
            "rows": self.rows_as_dicts(),
            "source": self.source,
            "field_availability": dict(self.field_availability),
            "metadata": dict(self.metadata),
        }
```

- [ ] **Step 4: Run focused tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py tests/test_python_factor_agent.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/factors/contracts.py tests/test_factor_contracts.py
git commit -m "feat: serialize factor input bundles"
```

## Task 2: Fake PostgreSQL Test Helpers

**Files:**
- Create: `tests/fixtures/fake_postgres.py`

- [ ] **Step 1: Add fake DB helper**

Create `tests/fixtures/fake_postgres.py`:

```python
from __future__ import annotations


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.results = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql, params=None):
        self.connection.executed.append((sql, dict(params or {})))
        self.results = list(self.connection.result_queue.pop(0) if self.connection.result_queue else [])

    def fetchall(self):
        return list(self.results)

    def fetchone(self):
        return self.results[0] if self.results else None


class FakeConnection:
    def __init__(self, result_queue=None):
        self.result_queue = list(result_queue or [])
        self.executed = []
        self.commits = 0

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False


class FakeConnectionFactory:
    def __init__(self, connection):
        self.connection = connection
        self.urls = []

    def __call__(self, database_url):
        self.urls.append(database_url)
        return self.connection
```

- [ ] **Step 2: Verify helper imports**

Run:

```bash
PYTHONPATH=src .venv/bin/python - <<'PY'
from tests.fixtures.fake_postgres import FakeConnection
conn = FakeConnection(result_queue=[[{"x": 1}]])
with conn.cursor() as cursor:
    cursor.execute("select 1", {"a": 1})
    assert cursor.fetchall() == [{"x": 1}]
assert conn.executed[0][1] == {"a": 1}
PY
```

Expected: PASS with no output.

- [ ] **Step 3: Commit**

```bash
git add tests/fixtures/fake_postgres.py
git commit -m "test: add fake postgres helpers"
```

## Task 3: Daily Bar Reader

**Files:**
- Create: `src/quant_research/data/__init__.py`
- Create: `src/quant_research/data/postgres_daily.py`
- Create: `tests/test_postgres_daily_reader.py`

- [ ] **Step 1: Write failing reader tests**

Create `tests/test_postgres_daily_reader.py`:

```python
from datetime import datetime, timezone
from decimal import Decimal

from quant_research.data import PostgresDailyBarReader, normalize_daily_bar_row
from tests.fixtures.fake_postgres import FakeConnection


def test_normalize_daily_bar_row_maps_db_fields_to_factor_input():
    row = {
        "ts_code": "000001.SZ",
        "trade_date": "20240102",
        "open": Decimal("10.0"),
        "high": Decimal("11.0"),
        "low": Decimal("9.8"),
        "close": Decimal("10.5"),
        "pre_close": Decimal("10.1"),
        "vol": Decimal("123456"),
        "amount": Decimal("987654"),
        "source": "tushare",
        "source_api": "daily",
        "sync_batch_id": "batch-001",
        "ingested_at": datetime(2024, 1, 3, 2, 0, tzinfo=timezone.utc),
    }

    assert normalize_daily_bar_row(row) == {
        "date": "2024-01-02",
        "asset_id": "000001.SZ",
        "open": 10.0,
        "high": 11.0,
        "low": 9.8,
        "close": 10.5,
        "pre_close": 10.1,
        "vol": 123456.0,
        "amount": 987654.0,
        "as_of_date": "2024-01-02",
        "source": "postgres.fact_stock_daily",
        "source_api": "daily",
        "sync_batch_id": "batch-001",
        "ingested_at": "2024-01-03T02:00:00+00:00",
    }


def test_reader_uses_parameterized_query_and_normalizes_rows():
    conn = FakeConnection(
        result_queue=[
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20240102",
                    "open": Decimal("10"),
                    "high": Decimal("11"),
                    "low": Decimal("9"),
                    "close": Decimal("10.5"),
                    "pre_close": Decimal("10"),
                    "vol": Decimal("1000"),
                    "amount": Decimal("2000"),
                    "source": "tushare",
                    "source_api": "daily",
                    "sync_batch_id": "batch-001",
                    "ingested_at": None,
                }
            ]
        ]
    )

    rows = PostgresDailyBarReader(conn).fetch_daily_bars(["000001.SZ"], "2024-01-01", "2024-01-31")

    sql, params = conn.executed[0]
    assert "FROM fact_stock_daily" in sql
    assert "%(asset_ids)s" in sql
    assert params == {"asset_ids": ["000001.SZ"], "start_date": "20240101", "end_date": "20240131"}
    assert rows[0]["date"] == "2024-01-02"
    assert rows[0]["asset_id"] == "000001.SZ"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_daily_reader.py -q
```

Expected: FAIL because `quant_research.data` does not exist.

- [ ] **Step 3: Implement reader**

Create `src/quant_research/data/postgres_daily.py`:

```python
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

DAILY_BAR_COLUMNS = (
    "ts_code",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "vol",
    "amount",
    "source",
    "source_api",
    "sync_batch_id",
    "ingested_at",
)


def iso_date_from_tushare(value: str) -> str:
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}"


def yyyymmdd_from_iso(value: str) -> str:
    return value.replace("-", "")


def _json_number(value: object) -> float:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    raise ValueError(f"expected numeric daily bar value, got {value!r}")


def _iso_datetime(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def normalize_daily_bar_row(row: dict[str, Any]) -> dict[str, Any]:
    missing = [column for column in DAILY_BAR_COLUMNS if column not in row]
    if missing:
        raise ValueError(f"missing daily bar fields: {', '.join(missing)}")
    iso_date = iso_date_from_tushare(str(row["trade_date"]))
    return {
        "date": iso_date,
        "asset_id": row["ts_code"],
        "open": _json_number(row["open"]),
        "high": _json_number(row["high"]),
        "low": _json_number(row["low"]),
        "close": _json_number(row["close"]),
        "pre_close": _json_number(row["pre_close"]),
        "vol": _json_number(row["vol"]),
        "amount": _json_number(row["amount"]),
        "as_of_date": iso_date,
        "source": "postgres.fact_stock_daily",
        "source_api": row["source_api"],
        "sync_batch_id": row["sync_batch_id"],
        "ingested_at": _iso_datetime(row["ingested_at"]),
    }


class PostgresDailyBarReader:
    def __init__(self, connection) -> None:
        self.connection = connection

    def fetch_daily_bars(self, asset_ids: list[str], start_date: str, end_date: str) -> list[dict[str, Any]]:
        sql = """
SELECT ts_code, trade_date, open, high, low, close, pre_close, vol, amount,
       source, source_api, sync_batch_id, ingested_at
FROM fact_stock_daily
WHERE trade_date >= %(start_date)s
  AND trade_date <= %(end_date)s
  AND ts_code = ANY(%(asset_ids)s)
ORDER BY trade_date, ts_code;
"""
        params = {
            "asset_ids": list(asset_ids),
            "start_date": yyyymmdd_from_iso(start_date),
            "end_date": yyyymmdd_from_iso(end_date),
        }
        with self.connection.cursor() as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
        return [normalize_daily_bar_row(dict(row)) for row in rows]
```

Create `src/quant_research/data/__init__.py`:

```python
from quant_research.data.postgres_daily import PostgresDailyBarReader, normalize_daily_bar_row

__all__ = [
    "PostgresDailyBarReader",
    "normalize_daily_bar_row",
]
```

- [ ] **Step 4: Run reader tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_daily_reader.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/data/__init__.py src/quant_research/data/postgres_daily.py tests/test_postgres_daily_reader.py
git commit -m "feat: read postgres daily bars"
```

## Task 4: Universe Resolver

**Files:**
- Create: `src/quant_research/data/universe.py`
- Modify: `src/quant_research/data/__init__.py`
- Create: `tests/test_postgres_universe.py`

- [ ] **Step 1: Write failing universe tests**

Create `tests/test_postgres_universe.py`:

```python
from quant_research.data import PostgresUniverseResolver
from tests.fixtures.fake_postgres import FakeConnection


def test_resolver_returns_single_asset_universe():
    result = PostgresUniverseResolver(FakeConnection()).resolve({"type": "asset", "value": "000001.SZ"}, "2024-01-31")

    assert result.asset_ids == ("000001.SZ",)
    assert result.issues == ()


def test_resolver_blocks_unsupported_universe_type():
    result = PostgresUniverseResolver(FakeConnection()).resolve({"type": "custom", "value": "x"}, "2024-01-31")

    assert result.asset_ids == ()
    assert result.issues[0].field == "universe.type"
    assert result.issues[0].severity.value == "blocker"


def test_resolver_reads_latest_index_constituents_at_or_before_end_date():
    conn = FakeConnection(result_queue=[[{"con_code": "000001.SZ"}, {"con_code": "000002.SZ"}]])

    result = PostgresUniverseResolver(conn).resolve({"type": "index", "value": "000300.SH"}, "2024-01-31")

    sql, params = conn.executed[0]
    assert "FROM dim_index_weight" in sql
    assert params == {"index_code": "000300.SH", "end_date": "20240131"}
    assert result.asset_ids == ("000001.SZ", "000002.SZ")
    assert result.issues[0].field == "universe.index_membership"
    assert result.issues[0].severity.value == "warning"


def test_resolver_blocks_empty_index_constituents():
    conn = FakeConnection(result_queue=[[]])

    result = PostgresUniverseResolver(conn).resolve({"type": "index", "value": "000300.SH"}, "2024-01-31")

    assert result.asset_ids == ()
    assert result.issues[0].field == "universe.value"
    assert result.issues[0].severity.value == "blocker"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_universe.py -q
```

Expected: FAIL because `PostgresUniverseResolver` is not exported.

- [ ] **Step 3: Implement universe resolver**

Create `src/quant_research/data/universe.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field

from quant_research.data.postgres_daily import yyyymmdd_from_iso
from quant_research.schemas import Severity, ValidationIssue


@dataclass(frozen=True)
class UniverseResolution:
    asset_ids: tuple[str, ...] = ()
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == Severity.BLOCKER for issue in self.issues)


class PostgresUniverseResolver:
    def __init__(self, connection) -> None:
        self.connection = connection

    def resolve(self, universe: dict[str, object], end_date: str) -> UniverseResolution:
        universe_type = universe.get("type")
        universe_value = universe.get("value")
        if universe_type == "asset" and isinstance(universe_value, str) and universe_value:
            return UniverseResolution(asset_ids=(universe_value,))
        if universe_type == "index" and isinstance(universe_value, str) and universe_value:
            return self._resolve_index(universe_value, end_date)
        return UniverseResolution(
            issues=(_issue("universe.type", Severity.BLOCKER, f"unsupported universe type: {universe_type!r}"),)
        )

    def _resolve_index(self, index_code: str, end_date: str) -> UniverseResolution:
        sql = """
SELECT con_code
FROM dim_index_weight
WHERE index_code = %(index_code)s
  AND trade_date = (
      SELECT max(trade_date)
      FROM dim_index_weight
      WHERE index_code = %(index_code)s
        AND trade_date <= %(end_date)s
  )
ORDER BY con_code;
"""
        with self.connection.cursor() as cursor:
            cursor.execute(sql, {"index_code": index_code, "end_date": yyyymmdd_from_iso(end_date)})
            rows = cursor.fetchall()
        asset_ids = tuple(row["con_code"] for row in rows)
        if not asset_ids:
            return UniverseResolution(
                issues=(_issue("universe.value", Severity.BLOCKER, f"no constituents found for index {index_code}"),)
            )
        return UniverseResolution(
            asset_ids=asset_ids,
            issues=(
                _issue(
                    "universe.index_membership",
                    Severity.WARNING,
                    "index universe uses latest membership at or before end_date; historical membership reconstruction is not implemented",
                ),
            ),
        )


def _issue(field: str, severity: Severity, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=severity, message=message)
```

Modify `src/quant_research/data/__init__.py`:

```python
from quant_research.data.postgres_daily import PostgresDailyBarReader, normalize_daily_bar_row
from quant_research.data.universe import PostgresUniverseResolver, UniverseResolution

__all__ = [
    "PostgresDailyBarReader",
    "PostgresUniverseResolver",
    "UniverseResolution",
    "normalize_daily_bar_row",
]
```

- [ ] **Step 4: Run universe tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_universe.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/data/__init__.py src/quant_research/data/universe.py tests/test_postgres_universe.py
git commit -m "feat: resolve postgres universes"
```

## Task 5: Data Quality Builder

**Files:**
- Create: `src/quant_research/data/quality.py`
- Modify: `src/quant_research/data/__init__.py`
- Create: `tests/test_postgres_data_quality.py`

- [ ] **Step 1: Write failing quality tests**

Create `tests/test_postgres_data_quality.py`:

```python
from quant_research.data import build_daily_data_quality


def test_quality_blocks_empty_daily_rows():
    result = build_daily_data_quality("research-001", [], ("000001.SZ",), "2024-01-01", "2024-01-31")

    assert result.validate().passed
    assert result.checks[0].check_name == "daily_rows_present"
    assert result.checks[0].severity == "blocker"
    assert result.checks[0].passed is False


def test_quality_warns_on_low_coverage_and_reports_counts():
    rows = [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "pre_close": 10.0, "vol": 100.0, "amount": 200.0},
    ]

    result = build_daily_data_quality("research-001", rows, ("000001.SZ", "000002.SZ"), "2024-01-01", "2024-01-31")

    checks = {check.check_name: check for check in result.checks}
    assert checks["daily_rows_present"].passed is True
    assert checks["daily_required_fields"].passed is True
    assert checks["daily_duplicate_rows"].passed is True
    assert checks["daily_coverage"].severity == "warning"
    assert checks["daily_coverage"].passed is True
    assert "row_count=1" in checks["daily_coverage"].evidence
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_data_quality.py -q
```

Expected: FAIL because `build_daily_data_quality` does not exist.

- [ ] **Step 3: Implement quality builder**

Create `src/quant_research/data/quality.py`:

```python
from __future__ import annotations

from quant_research.schemas import DataQualitySchema

REQUIRED_FACTOR_INPUT_FIELDS = ("date", "asset_id", "open", "high", "low", "close", "pre_close", "vol", "amount")


def build_daily_data_quality(
    research_id: str,
    rows: list[dict[str, object]],
    asset_ids: tuple[str, ...],
    start_date: str,
    end_date: str,
    extra_checks: list[dict[str, object]] | None = None,
) -> DataQualitySchema:
    checks: list[dict[str, object]] = []
    dates = {row.get("date") for row in rows if row.get("date")}
    assets = {row.get("asset_id") for row in rows if row.get("asset_id")}
    checks.append(
        {
            "check_name": "daily_rows_present",
            "severity": "info" if rows else "blocker",
            "passed": bool(rows),
            "affected_dates": [],
            "affected_assets": list(asset_ids),
            "evidence": f"row_count={len(rows)} requested_start={start_date} requested_end={end_date}",
            "recommendation": "Ingest fact_stock_daily rows before running research." if not rows else "Daily rows are present.",
        }
    )
    missing = sorted(
        {
            field
            for row in rows
            for field in REQUIRED_FACTOR_INPUT_FIELDS
            if field not in row or row.get(field) in (None, "")
        }
    )
    checks.append(
        {
            "check_name": "daily_required_fields",
            "severity": "blocker" if missing else "info",
            "passed": not missing,
            "affected_dates": [],
            "affected_assets": [],
            "evidence": f"missing_fields={','.join(missing)}" if missing else "missing_fields=none",
            "recommendation": "Fix daily bar normalization or source ingestion." if missing else "Required fields are present.",
        }
    )
    seen = set()
    duplicates = []
    for row in rows:
        key = (row.get("date"), row.get("asset_id"))
        if key in seen:
            duplicates.append(key)
        seen.add(key)
    checks.append(
        {
            "check_name": "daily_duplicate_rows",
            "severity": "blocker" if duplicates else "info",
            "passed": not duplicates,
            "affected_dates": sorted({str(item[0]) for item in duplicates if item[0]}),
            "affected_assets": sorted({str(item[1]) for item in duplicates if item[1]}),
            "evidence": f"duplicate_count={len(duplicates)}",
            "recommendation": "Deduplicate factor input rows by date and asset_id." if duplicates else "No duplicate rows.",
        }
    )
    denominator = max(len(asset_ids) * max(len(dates), 1), 1)
    coverage = len(rows) / denominator
    checks.append(
        {
            "check_name": "daily_coverage",
            "severity": "warning" if rows and coverage < 0.8 else "info",
            "passed": True,
            "affected_dates": [],
            "affected_assets": list(asset_ids),
            "evidence": (
                f"row_count={len(rows)} asset_count={len(asset_ids)} date_count={len(dates)} "
                f"coverage={coverage:.4f} actual_start={min(dates) if dates else ''} actual_end={max(dates) if dates else ''}"
            ),
            "recommendation": "Review missing bars and trading calendar assumptions." if rows and coverage < 0.8 else "Coverage is acceptable for MVP.",
        }
    )
    checks.extend(extra_checks or [])
    return DataQualitySchema.from_dict({"schema_version": "1.0", "research_id": research_id, "checks": checks})
```

Modify `src/quant_research/data/__init__.py`:

```python
from quant_research.data.postgres_daily import PostgresDailyBarReader, normalize_daily_bar_row
from quant_research.data.quality import REQUIRED_FACTOR_INPUT_FIELDS, build_daily_data_quality
from quant_research.data.universe import PostgresUniverseResolver, UniverseResolution

__all__ = [
    "PostgresDailyBarReader",
    "PostgresUniverseResolver",
    "REQUIRED_FACTOR_INPUT_FIELDS",
    "UniverseResolution",
    "build_daily_data_quality",
    "normalize_daily_bar_row",
]
```

- [ ] **Step 4: Run quality tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_data_quality.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/data/__init__.py src/quant_research/data/quality.py tests/test_postgres_data_quality.py
git commit -m "feat: build postgres data quality reports"
```

## Task 6: PostgresDataAgent

**Files:**
- Create: `src/quant_research/agents/postgres_data.py`
- Modify: `src/quant_research/agents/__init__.py`
- Create: `tests/test_postgres_data_agent.py`

- [ ] **Step 1: Write failing agent tests**

Create `tests/test_postgres_data_agent.py`:

```python
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import PostgresDataAgent
from quant_research.orchestration import AgentContext, AgentStatus
from tests.fixtures.fake_postgres import FakeConnection, FakeConnectionFactory
from tests.test_research_orchestrator import valid_config


def _context(tmpdir):
    return AgentContext(research_id="research-001", config=valid_config(), artifact_root=Path(tmpdir))


def _daily_row(ts_code="000001.SZ", trade_date="20240102"):
    return {
        "ts_code": ts_code,
        "trade_date": trade_date,
        "open": Decimal("10"),
        "high": Decimal("11"),
        "low": Decimal("9"),
        "close": Decimal("10.5"),
        "pre_close": Decimal("10"),
        "vol": Decimal("1000"),
        "amount": Decimal("2000"),
        "source": "tushare",
        "source_api": "daily",
        "sync_batch_id": "batch-001",
        "ingested_at": None,
    }


def test_postgres_data_agent_blocks_missing_database_url():
    with TemporaryDirectory() as tmpdir:
        result = PostgresDataAgent(database_url="", connection_factory=lambda url: None).run(_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "database_url"


def test_postgres_data_agent_blocks_empty_daily_rows():
    conn = FakeConnection(result_queue=[[]])

    with TemporaryDirectory() as tmpdir:
        result = PostgresDataAgent(
            database_url="postgresql://test",
            connection_factory=FakeConnectionFactory(conn),
        ).run(_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "data.daily_rows_present"


def test_postgres_data_agent_emits_data_quality_and_factor_input():
    conn = FakeConnection(result_queue=[[_daily_row()]])

    with TemporaryDirectory() as tmpdir:
        result = PostgresDataAgent(
            database_url="postgresql://test",
            connection_factory=FakeConnectionFactory(conn),
        ).run(_context(tmpdir))

    assert result.status == AgentStatus.PASSED
    assert result.artifacts["data_quality"].validate().passed
    factor_input = result.artifacts["factor_input"]
    assert factor_input["research_id"] == "research-001"
    assert factor_input["rows"][0]["asset_id"] == "000001.SZ"
    assert factor_input["rows"][0]["close"] == 10.5
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_data_agent.py -q
```

Expected: FAIL because `PostgresDataAgent` is not exported.

- [ ] **Step 3: Implement PostgresDataAgent**

Create `src/quant_research/agents/postgres_data.py`:

```python
from __future__ import annotations

import os

from quant_research.data import PostgresDailyBarReader, PostgresUniverseResolver, build_daily_data_quality
from quant_research.db import connect
from quant_research.factors import FactorInputBundle
from quant_research.orchestration import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import Severity, ValidationIssue


class PostgresDataAgent(BaseAgent):
    name = "data"

    def __init__(self, database_url: str | None = None, connection_factory=connect) -> None:
        self.database_url = database_url if database_url is not None else os.environ.get("QUANT_DATABASE_URL", "")
        self.connection_factory = connection_factory

    def run(self, context: AgentContext) -> AgentResult:
        if not self.database_url:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_issue("database_url", Severity.BLOCKER, "QUANT_DATABASE_URL is required"),),
            )

        with self.connection_factory(self.database_url) as connection:
            universe = PostgresUniverseResolver(connection).resolve(context.config.universe, context.config.end_date)
            if universe.has_blockers:
                return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=universe.issues)

            rows = PostgresDailyBarReader(connection).fetch_daily_bars(
                list(universe.asset_ids),
                context.config.start_date,
                context.config.end_date,
            )

        quality = build_daily_data_quality(
            context.research_id,
            rows,
            universe.asset_ids,
            context.config.start_date,
            context.config.end_date,
            extra_checks=[issue_to_quality_check(issue) for issue in universe.issues if issue.severity != Severity.BLOCKER],
        )
        validation = quality.validate()
        if validation.has_blockers:
            blocker = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_issue(f"data_quality.{blocker.field}", Severity.BLOCKER, blocker.message),),
            )
        for check in quality.checks:
            if check.severity == Severity.BLOCKER.value and not check.passed:
                return AgentResult(
                    stage=self.name,
                    status=AgentStatus.BLOCKED,
                    issues=(_issue(f"data.{check.check_name}", Severity.BLOCKER, str(check.evidence)),),
                )

        bundle = FactorInputBundle(
            rows=rows,
            source="postgres.fact_stock_daily",
            field_availability={
                "open": "trade_date",
                "high": "trade_date",
                "low": "trade_date",
                "close": "trade_date",
                "pre_close": "trade_date",
                "vol": "trade_date",
                "amount": "trade_date",
            },
            research_id=context.research_id,
            metadata={
                "row_count": len(rows),
                "asset_count": len(universe.asset_ids),
                "date_count": len({row["date"] for row in rows}),
            },
        )
        issues = tuple(issue for issue in universe.issues if issue.severity != Severity.BLOCKER)
        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={"data_quality": quality, "factor_input": bundle.to_dict()},
            issues=issues,
        )


def issue_to_quality_check(issue: ValidationIssue) -> dict[str, object]:
    return {
        "check_name": issue.field.replace(".", "_"),
        "severity": issue.severity.value,
        "passed": True,
        "affected_dates": [],
        "affected_assets": [],
        "evidence": issue.message,
        "recommendation": "Review data universe assumptions.",
    }


def _issue(field: str, severity: Severity, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=severity, message=message)
```

Modify `src/quant_research/agents/__init__.py`:

```python
from quant_research.agents.postgres_data import PostgresDataAgent
from quant_research.agents.stubs import AuditAgent, BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent

__all__ = [
    "AuditAgent",
    "BacktestAgent",
    "DataAgent",
    "FactorAgent",
    "PostgresDataAgent",
    "ReportAgent",
    "StatAgent",
]
```

- [ ] **Step 4: Run agent tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_data_agent.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/agents/__init__.py src/quant_research/agents/postgres_data.py tests/test_postgres_data_agent.py
git commit -m "feat: add postgres data agent"
```

## Task 7: PythonFactorAgent Artifact Loading

**Files:**
- Modify: `src/quant_research/factors/python_agent.py`
- Modify: `tests/test_python_factor_agent.py`

- [ ] **Step 1: Write failing artifact loading tests**

Append to `tests/test_python_factor_agent.py`:

```python
import json


def test_python_factor_agent_loads_factor_input_artifact_when_bundle_not_injected():
    payload = FactorInputBundle(rows=sample_rows(), research_id="research-001").to_dict()

    with TemporaryDirectory() as tmpdir:
        factor_input_path = Path(tmpdir) / "research-001" / "factor_input.json"
        factor_input_path.parent.mkdir(parents=True)
        factor_input_path.write_text(json.dumps(payload), encoding="utf-8")
        context = agent_context(tmpdir)
        context = AgentContext(
            research_id=context.research_id,
            config=context.config,
            artifact_root=context.artifact_root,
            metadata={"artifact_paths": {"factor_input": str(factor_input_path)}},
        )

        result = PythonFactorAgent().run(context)

    assert result.status == AgentStatus.PASSED
    assert [row.factor_value for row in result.artifacts["factor_values"].rows] == [0.1, -0.05]


def test_python_factor_agent_blocks_missing_factor_input_artifact_when_bundle_not_injected():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent().run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.input"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_python_factor_agent.py::test_python_factor_agent_loads_factor_input_artifact_when_bundle_not_injected tests/test_python_factor_agent.py::test_python_factor_agent_blocks_missing_factor_input_artifact_when_bundle_not_injected -q
```

Expected: first test fails because `PythonFactorAgent()` uses an empty injected default bundle; second test does not block as required.

- [ ] **Step 3: Implement artifact loading**

Modify `src/quant_research/factors/python_agent.py`:

```python
from pathlib import Path
```

Change constructor to distinguish explicit vs implicit bundle:

```python
    def __init__(self, input_bundle: FactorInputBundle | None = None, loader: FactorFunctionLoader | None = None) -> None:
        self.input_bundle = input_bundle
        self.loader = loader or FactorFunctionLoader()
```

At the start of `run()` after loader success and before reserved-field checks, resolve bundle:

```python
        input_bundle_result = self._input_bundle(context)
        if isinstance(input_bundle_result, AgentResult):
            return input_bundle_result
        input_bundle = input_bundle_result
```

Replace `self.input_bundle` usage with `input_bundle`.

Add helper:

```python
    def _input_bundle(self, context: AgentContext) -> FactorInputBundle | AgentResult:
        if self.input_bundle is not None:
            return self.input_bundle
        artifact_paths = context.metadata.get("artifact_paths", {})
        factor_input_path = artifact_paths.get("factor_input") if isinstance(artifact_paths, Mapping) else None
        if not isinstance(factor_input_path, str) or not factor_input_path:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.input", "factor input artifact is required"),),
            )
        try:
            payload = json.loads(Path(factor_input_path).read_text(encoding="utf-8"))
        except Exception as error:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.input", f"failed to read factor input artifact: {error.__class__.__name__}: {error}"),),
            )
        return FactorInputBundle.from_dict(payload)
```

Change `_reserved_field_issue(self)` to `_reserved_field_issue(self, input_bundle)` and iterate over `input_bundle.rows`.

- [ ] **Step 4: Run factor tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_python_factor_agent.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/factors/python_agent.py tests/test_python_factor_agent.py
git commit -m "feat: load factor input artifacts"
```

## Task 8: Orchestrator Integration

**Files:**
- Modify: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Add end-to-end fake DB test**

Append to `tests/test_research_orchestrator.py`:

```python
from decimal import Decimal


def test_orchestrator_runs_with_postgres_data_agent_and_python_factor_agent():
    from quant_research.agents import PostgresDataAgent
    from quant_research.factors import PythonFactorAgent
    from tests.fixtures.fake_postgres import FakeConnection, FakeConnectionFactory

    conn = FakeConnection(
        result_queue=[
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20240102",
                    "open": Decimal("10"),
                    "high": Decimal("11"),
                    "low": Decimal("9"),
                    "close": Decimal("10.5"),
                    "pre_close": Decimal("10"),
                    "vol": Decimal("1000"),
                    "amount": Decimal("2000"),
                    "source": "tushare",
                    "source_api": "daily",
                    "sync_batch_id": "batch-001",
                    "ingested_at": None,
                }
            ]
        ]
    )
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

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=PostgresDataAgent(
                database_url="postgresql://test",
                connection_factory=FakeConnectionFactory(conn),
            ),
            factor_agent=PythonFactorAgent(),
        ).run(config)

        factor_input = json.loads(Path(result.artifact_paths["factor_input"]).read_text())
        factor_values = json.loads(Path(result.artifact_paths["factor_values"]).read_text())

    assert result.status == RunStatus.COMPLETED
    assert factor_input["rows"][0]["asset_id"] == "000001.SZ"
    assert factor_values["rows"][0]["factor_value"] == 0.05
```

- [ ] **Step 2: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py::test_orchestrator_runs_with_postgres_data_agent_and_python_factor_agent -q
```

Expected after previous tasks: PASS.

- [ ] **Step 3: Run integration-focused suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_postgres_data_agent.py tests/test_python_factor_agent.py tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/test_research_orchestrator.py
git commit -m "test: cover postgres data agent orchestration"
```

## Task 9: Final Review

**Files:**
- Review all files changed in this plan.

- [ ] **Step 1: Run full test suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Run scope scan**

Run:

```bash
rg -n "tushare|income_vip|balancesheet_vip|cashflow_vip|Backtest|StatTest|FactorRegistry|pandas|polars|parquet" src/quant_research/data src/quant_research/agents/postgres_data.py src/quant_research/factors tests/test_postgres_*.py tests/test_python_factor_agent.py tests/test_research_orchestrator.py
```

Expected: no scope-creep matches in new production code except expected references to `postgres.fact_stock_daily` and existing factor tests.

- [ ] **Step 3: Inspect final diff**

Run:

```bash
git diff --stat e82d7c2..HEAD
git status --short
```

Expected: data package, PostgresDataAgent, factor input artifact loading, fake DB fixtures, tests, and docs are the only changes; worktree is clean.

- [ ] **Step 4: Final review outcome**

Request final whole-slice code review. Fix any Critical or Important findings before reporting completion.
