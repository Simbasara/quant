# PostgreSQL Data Agent Design

## Context

The project now has a schema layer, a local `ResearchOrchestrator`, deterministic stub agents, and a real `PythonFactorAgent` that can execute an importable Python factor function against an injected `FactorInputBundle`. The missing link for practical local research is that factor input rows still come from tests or direct injection, not from the existing PostgreSQL market data tables.

The repository already contains ingestion support for Tushare daily rows into `fact_stock_daily`, index weights into `dim_index_weight`, and financial tables. This phase only uses local PostgreSQL daily price data. It does not fetch from Tushare, read financial statements, perform real lookahead checks, compute backtests, run statistical tests, or write the factor registry.

## Goal

Build a real `PostgresDataAgent` and daily market data input adapter so a local orchestrator run can execute:

```text
ResearchConfigSchema
  -> PostgresDataAgent
       -> data_quality.json
       -> factor_input.json
  -> PythonFactorAgent
       -> reads factor_input.json when no bundle is injected
       -> factor_values.json
  -> AuditAgent stub
  -> BacktestAgent stub
  -> StatAgent stub
  -> ReportAgent stub
```

This creates the first database-backed factor execution path while keeping downstream analytics stubbed.

## Non-Goals

- No live Tushare calls.
- No financial statement input adapter.
- No historical index membership reconstruction.
- No trading calendar coverage model.
- No real lookahead guard beyond existing `PythonFactorAgent` reserved-field checks.
- No IC, group return, portfolio backtest, or statistical test implementation.
- No PostgreSQL factor registry writes.
- No change to default orchestrator agents in this phase.

## Recommended Approach

Use an artifact handoff between data and factor stages:

```text
PostgresDataAgent writes factor_input.json
PythonFactorAgent reads factor_input.json if constructed without input_bundle
```

This preserves the current orchestrator protocol. Agents continue to communicate through structured artifacts and `research_id`-scoped paths, not through hidden shared memory.

The MVP stays dependency-light and uses `psycopg` plus standard-library dataclasses. It does not introduce pandas or polars.

## Components

### FactorInputBundle Serialization

Extend `FactorInputBundle` with:

- `to_dict()`
- `from_dict(payload)`
- optional `research_id`
- optional `metadata`

The serialized shape is:

```json
{
  "schema_version": "1.0",
  "research_id": "research-001",
  "rows": [
    {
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
      "source": "postgres.fact_stock_daily"
    }
  ],
  "source": "postgres.fact_stock_daily",
  "field_availability": {
    "open": "trade_date",
    "close": "trade_date"
  },
  "metadata": {
    "row_count": 1,
    "asset_count": 1,
    "date_count": 1
  }
}
```

The bundle remains a transport object, not a full schema class. The owning agents validate the payloads they consume and produce blocker issues when data is unusable.

### PostgresDailyBarReader

Add a focused reader for daily bars from `fact_stock_daily`.

Responsibilities:

- Accept a `psycopg` connection or connection factory.
- Query daily rows by date range and asset list.
- Convert `trade_date` from `YYYYMMDD` to ISO `YYYY-MM-DD`.
- Normalize numeric values to JSON-friendly `float`.
- Preserve provenance fields:
  - `source`
  - `source_api`
  - `sync_batch_id`
  - `ingested_at`

Initial row shape for factor input:

```python
{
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
    "ingested_at": "2024-01-03T10:00:00+08:00"
}
```

The reader should be tested with recording/fake connections, not a live PostgreSQL server.

### Universe Resolution

The first implementation supports:

- `universe.type = "asset"`: `universe.value` is one asset id such as `000001.SZ`.
- `universe.type = "index"`: `universe.value` is an index code such as `000300.SH`; resolve constituents from `dim_index_weight`.

For `index`, this phase uses the latest available `dim_index_weight.trade_date` at or before the research `end_date`. It does not reconstruct historical constituents for every date. The output data quality report must include a warning that historical membership reconstruction is not implemented.

Custom multi-asset lists are deferred because the current `ResearchConfigSchema` validates `universe.value` as a string. Supporting list-valued universes should be handled in a later schema-compatible slice.

### PostgresDataAgent

`PostgresDataAgent` implements `BaseAgent` with `name = "data"`.

Inputs:

- `AgentContext`
- database URL from constructor or environment variable `QUANT_DATABASE_URL`
- optional connection factory for tests

Outputs:

- `data_quality`: `DataQualitySchema`
- `factor_input`: serialized `FactorInputBundle` dict

Gate behavior:

- Missing database URL: blocker.
- Unsupported universe type: blocker.
- Empty universe resolution: blocker.
- Empty daily bars: blocker.
- Missing required daily fields in returned rows: blocker.
- Low coverage: warning, not blocker.
- Index universe resolved by latest membership only: warning.

The agent should not call `ensure_schema()` automatically. Schema creation and ingestion remain explicit data engineering operations.

### PythonFactorAgent Artifact Loading

`PythonFactorAgent` keeps current direct injection behavior. If constructed without an explicit `input_bundle`, it should load `factor_input.json` from:

```python
context.metadata["artifact_paths"]["factor_input"]
```

If no injected bundle and no factor input artifact exists, it returns a blocker:

```text
field = "factor.input"
message = "factor input artifact is required"
```

This keeps unit tests cheap while enabling orchestrator handoff.

## Data Flow

1. Caller builds `ResearchConfigSchema`.
2. Orchestrator runs injected `PostgresDataAgent`.
3. Data agent resolves universe and reads daily bars.
4. Data agent writes:
   - `data_quality.json`
   - `factor_input.json`
5. Orchestrator passes updated artifact paths to the next stage.
6. `PythonFactorAgent` loads `factor_input.json` if no bundle was injected.
7. Factor function receives normalized rows.
8. Factor output is validated and written as `factor_values.json`.

## Data Quality MVP

Compute and report:

- row count
- asset count
- date count
- requested date range
- actual min/max date
- required field presence
- duplicate `(date, asset_id)` count
- approximate coverage:

```text
coverage = observed_rows / (asset_count * date_count)
```

Coverage below `0.8` should be a warning. Empty data is a blocker.

This is intentionally approximate until a real trading calendar exists.

## Testing

Required tests:

- `FactorInputBundle.to_dict/from_dict` round trip.
- Daily reader builds parameterized SQL and normalizes rows.
- Universe resolver handles single asset, index constituents, and unsupported universe type.
- `PostgresDataAgent` blocks missing database URL.
- `PostgresDataAgent` emits blocker for empty result.
- `PostgresDataAgent` emits warning for low coverage.
- `PostgresDataAgent` emits `factor_input` and `data_quality` artifacts for a fake DB result.
- `PythonFactorAgent` loads `factor_input.json` when no input bundle is injected.
- Orchestrator end-to-end test with fake PostgreSQL connection and `PythonFactorAgent` writes real `factor_values.json`.

Tests must not require a live database. Use fake connections and cursors that record SQL and return deterministic rows.

## Task Cards

### Card 1: FactorInputBundle Serialization

Add JSON round-trip support to `FactorInputBundle` and tests for immutable copying after deserialization.

### Card 2: Daily Bar Reader

Add `PostgresDailyBarReader` with query construction, parameter usage, and daily row normalization.

### Card 3: Universe Resolver

Add universe resolution for `asset`, `assets`, and latest-available `index` constituents.

### Card 4: Data Quality Builder

Add daily input quality checks and `DataQualitySchema` construction.

### Card 5: PostgresDataAgent

Implement the real data agent that emits `data_quality` and `factor_input` artifacts.

### Card 6: PythonFactorAgent Artifact Loading

Allow `PythonFactorAgent` to load `factor_input.json` from orchestrator artifact paths when no bundle is injected.

### Card 7: Orchestrator Integration

Add a fake-DB end-to-end orchestrator test using `PostgresDataAgent + PythonFactorAgent`.

### Card 8: Final Review

Run the full test suite and review the slice for scope creep, DB coupling, unsafe SQL, and hidden live-environment dependencies.

## Open Decisions Deferred

- Whether `PostgresDataAgent` should become the default `DataAgent`.
- Whether index membership must be reconstructed per factor date.
- Whether `FactorInputBundle` should become a formal schema class.
- Whether artifact output should later move from JSON to Parquet.
- Whether daily input should include adjusted prices or adjustment factors.
