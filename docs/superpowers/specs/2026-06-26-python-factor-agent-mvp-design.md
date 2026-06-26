# Python Factor Agent MVP Design

## Context

The schema contract layer and local `ResearchOrchestrator` skeleton are complete. The current workflow can validate a research config, execute staged agents, persist artifacts, and stop on blockers. Its `FactorAgent` is still a deterministic stub, so the next useful slice is to replace only that stage with a real, local Python factor execution agent.

This slice keeps the rest of the workflow stubbed. It does not connect to Tushare, PostgreSQL, pandas, polars, vectorbt, or a real backtest engine. The goal is to make one core research stage real while preserving the existing orchestration gates and artifact contracts.

## Goal

Build a `PythonFactorAgent` that loads a configured Python factor function, executes it against local structured input data, converts the result to `FactorValueSchema`, and reports actionable blocker issues when the factor cannot be executed or validated.

The resulting workflow should support:

```text
ResearchConfigSchema
  -> DataAgent stub
  -> PythonFactorAgent real
  -> AuditAgent stub
  -> BacktestAgent stub
  -> StatAgent stub
  -> ReportAgent stub
```

## Non-Goals

- No live Tushare reads.
- No database reads or writes.
- No pandas or polars dependency in this slice.
- No real lookahead analysis beyond basic reserved-field guards.
- No IC, grouping, long-short, or statistical calculation.
- No Parquet factor matrix output.

## Recommended Approach

Use a dependency-light standard-library execution path for the MVP:

- Factor input rows are represented as `list[dict[str, object]]`.
- Factor output rows are represented as `list[dict[str, object]]` matching `FactorValueSchema.rows`.
- Factor functions are loaded from `ResearchConfigSchema.factor.module` and `ResearchConfigSchema.factor.function`.
- Factor parameters come from `ResearchConfigSchema.factor.parameters`.
- Tests can inject sample input rows directly into the agent to avoid coupling this slice to `DataAgent`.

This keeps the first implementation small and deterministic while leaving a clear seam for a later pandas/polars adapter.

## Factor Function Contract

The MVP factor callable must accept keyword arguments:

```python
def build_factor(*, rows: list[dict[str, object]], parameters: dict[str, object], context: FactorExecutionContext) -> list[dict[str, object]]:
    ...
```

The returned list must contain rows shaped like:

```python
{
    "date": "2024-01-02",
    "asset_id": "000001.SZ",
    "factor_name": "close_to_open_return",
    "factor_value": 0.0123,
    "metadata": {
        "dependencies": ["open", "close"],
        "source": "python_factor_agent"
    }
}
```

The agent validates the returned payload by constructing a `FactorValueSchema`. Invalid output becomes a blocker issue and stops downstream stages through the existing orchestrator gate.

## Components

### FactorExecutionContext

A frozen dataclass carrying:

- `research_id`
- `start_date`
- `end_date`
- `frequency`
- `factor_name`
- `module`
- `function`

It is intentionally small and serializable. It does not expose target returns or future labels.

### FactorFunctionLoader

Loads the configured callable using `importlib.import_module`.

Validation rules:

- `module` must be a non-empty string.
- `function` must be a non-empty string.
- The resolved attribute must be callable.
- Import and resolution failures produce blocker `ValidationIssue`s.

### FactorInputBundle

A frozen dataclass wrapping local input rows and optional metadata:

- `rows`
- `source`
- `field_availability`

The MVP supports direct injection in tests and by callers. It does not fetch data itself.

### PythonFactorAgent

Runs the full factor stage:

1. Build `FactorExecutionContext` from the orchestration context.
2. Load the Python callable.
3. Reject input rows containing reserved target/leakage fields.
4. Execute the callable with `rows`, `parameters`, and `context`.
5. Convert output to `FactorValueSchema`.
6. Return `AgentResult(stage="factor", status=PASSED, artifacts={"factor_values": schema})`.

On expected failures, it returns `AgentResult(status=BLOCKED)` with a blocker issue. Unexpected exceptions include the exception class and concise message, not a full uncontrolled traceback.

## Reserved Field Guard

The MVP should block when input rows contain obviously leaky fields:

- `future_return`
- `forward_return`
- `target_return`
- `label`
- `next_close`
- `next_open`

This is not a substitute for the later `LookaheadGuard`; it is an early safety check that prevents common mistakes in local factor examples.

## Sample Factors

Add test-only or example factor functions that can be imported by tests:

- `close_to_open_return`: computes `close / open - 1`.
- `missing_field_factor`: used by tests to verify actionable missing-field errors.
- `bad_shape_factor`: returns invalid data so schema blockers are exercised.

These examples must be clearly marked as local test fixtures, not research-ready factors.

## Error Handling

Expected blocker cases:

- Module import fails.
- Function name is missing or not callable.
- Input rows are empty when execution requires data.
- Input rows contain reserved leakage fields.
- Factor function raises a known data error such as missing required fields.
- Factor function returns a non-list or rows failing `FactorValueSchema`.

The agent should keep failures local to the factor stage. The orchestrator remains responsible for persisting run state and stopping downstream stages.

## Testing

Required tests:

- Loader imports a valid callable.
- Loader blocks missing module or missing function.
- `PythonFactorAgent` produces valid `FactorValueSchema` for `close_to_open_return`.
- Agent blocks reserved leakage fields.
- Agent blocks invalid return shape.
- Agent blocks callable exceptions with actionable evidence.
- Orchestrator can run end-to-end with `PythonFactorAgent` and write real `factor_values.json`.
- Existing stub-agent workflow remains supported.

All tests should use local deterministic sample rows. No network, database, or external market data is required.

## Task Cards

### Card 1: Factor Contracts

Add factor execution dataclasses and tests for their basic immutability and serialization assumptions.

### Card 2: Factor Function Loader

Implement callable loading and validation with blocker issues for import and resolution failures.

### Card 3: Sample Factor Fixtures

Add local sample factor functions used by tests, including success and failure fixtures.

### Card 4: PythonFactorAgent

Implement the real factor agent with reserved-field checks, callable execution, output schema conversion, and blocker handling.

### Card 5: Orchestrator Integration

Add an end-to-end test using `ResearchOrchestrator(factor_agent=PythonFactorAgent(...))` and assert that `factor_values.json` contains real computed values.

### Card 6: Final Review

Run the full test suite and review the slice for scope creep, unclear errors, and contract compatibility with future DataAgent output.

## Out of Scope for Later Phases

The next likely slice after this one is either:

- DataAgent real local data adapter, so factor input comes from a schema-validated data artifact.
- Backtest and stat result schemas, so downstream stub payloads become strict contracts.
