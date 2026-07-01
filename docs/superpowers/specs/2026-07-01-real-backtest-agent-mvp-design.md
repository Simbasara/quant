# Real BacktestAgent MVP Design

## Purpose

Stage 3 replaces the deterministic `BacktestAgent` stub with a real daily cross-sectional factor backtest path.

The goal is a credible first backtest slice, not a full trading simulator:

```text
PostgreSQL daily bars
-> strict factor input
-> point-in-time Python factor execution
-> lookahead gate
-> structured backtest prices
-> pure Python cross-sectional backtest engine
-> BacktestResultSchema artifact
```

The result must be reproducible, auditable, and explicit about first-slice limitations.

## Scope

In scope:

- Independent backtest price artifact with forward-return buffer.
- Point-in-time factor execution isolation.
- Real IC, Rank IC, group return, long-short return, turnover, and coverage calculations.
- Gross return metrics.
- Commission and slippage recorded as assumptions only.
- Both high-minus-low and low-minus-high long-short directions.
- Strict blockers for invalid schema, lookahead blockers, impossible forward returns, and future factor output.

Out of scope for this stage:

- Net return simulation.
- Trade halts, limit-up/limit-down, capacity, and liquidity constraints.
- Historical index membership reconstruction.
- Industry, market-cap, or risk neutralization.
- Statistical significance tests beyond fields needed by downstream Stage 4.
- Markdown report rendering beyond downstream compatibility.

## Architecture

Stage 3 adds one new artifact contract and one real calculation engine.

### BacktestPriceSchema

Add a strict `BacktestPriceSchema` for prices used by the backtest:

- `schema_version`
- `research_id`
- `start_date`
- `requested_end_date`
- `buffer_end_date`
- `max_horizon`
- `calendar_dates`
- `rows`

Each row contains:

- `date`
- `asset_id`
- `close`
- `source`
- `sync_batch_id`

Validation blocks on:

- `research_id` mismatch.
- Invalid or unordered date range.
- Empty, duplicated, or unsorted `calendar_dates`.
- Empty price rows.
- Missing row fields.
- Non-finite or non-positive close prices.
- `buffer_end_date < requested_end_date`.
- `max_horizon <= 0`.

### Data Flow

`PostgresDataAgent` reads two separate data surfaces:

1. `factor_input`: strict research window from `config.start_date` through `config.end_date`.
2. `backtest_prices`: research window plus the maximum configured forward-return horizon measured in trading days.

The two artifacts intentionally have different date ranges. They must share the same `research_id`.

### Point-in-Time Factor Execution

`PythonFactorAgent` becomes evaluation-date aware:

```text
evaluation_date D
-> pass only factor input rows with date <= D
-> accept only factor output rows with date == D
-> append metadata.execution_mode = "point_in_time_prefix"
```

This prevents a factor function from seeing future rows through the full research-window input table.

The agent blocks on:

- Any output date after the evaluation date.
- Any output date different from the current evaluation date.
- Duplicate `date` / `asset_id` factor rows.
- Non-finite factor values.
- Empty output after all evaluation dates.
- Non-JSON-compatible metadata.

### BacktestAgent Boundary

The real `BacktestAgent` consumes only structured artifacts:

- `research_config`
- `factor_values`
- `backtest_prices`
- `lookahead_report`

It does not connect directly to PostgreSQL.

The calculation logic lives in a pure Python `CrossSectionalBacktestEngine`. The agent is responsible for artifact loading, schema validation, defensive blocker handling, result schema validation, and writing `backtest_result.json`.

## Calculation Rules

### Calendar

All forward-return horizons use `backtest_prices.calendar_dates`.

### Forward Returns

For asset `A`, factor date `D`, and horizon `h`:

```text
forward_return = close[A, D + h trading days] / close[A, D] - 1
```

If the current or target price is missing, that asset is excluded for that date and horizon.

### IC and Rank IC

IC is daily cross-sectional Pearson correlation between factor value and forward return.

Rank IC is daily cross-sectional Spearman correlation using average ranks for ties.

A date/horizon slice needs enough valid assets to form a correlation. Invalid slices are skipped and counted in warnings.

### Groups

For each date and horizon:

- Sort by `factor_value` ascending, then `asset_id`.
- Split into `rebalance.groups` equal-count groups.
- Group `1` is the lowest factor group.
- Group `N` is the highest factor group.
- Group return is the equal-weight mean forward return.

If valid asset count is lower than the group count, group returns for that slice are skipped.

### Long-Short Returns

The engine records two gross long-short directions:

- `high_minus_low`: long group `N`, short group `1`.
- `low_minus_high`: long group `1`, short group `N`.

The current `BacktestResultSchema.long_short_returns` can represent the directions through `long_group` and `short_group`; no schema expansion is required for Stage 3.

### Turnover

Turnover is calculated between adjacent rebalance dates for each direction:

```text
turnover = 0.5 * sum(abs(weight_t - weight_t_minus_1))
```

Portfolios are equal-weight within their selected groups.

### Coverage

Coverage for each date is:

```text
valid factor rows with current close / assets with current close
```

The result records coverage by date and horizon-compatible warnings when target prices are unavailable.

### Summary Metrics

Summary metrics are keyed by horizon and include:

- IC mean.
- IC standard deviation.
- ICIR.
- Rank IC mean.
- Rank IC standard deviation.
- Rank ICIR.
- Average high-minus-low return.
- Average low-minus-high return.
- Average turnover by direction.
- Average coverage.

### Costs and Price Rule

Returns are gross returns.

Commission and slippage remain in `assumptions` only. They are not subtracted from returns in Stage 3.

The first slice uses raw daily close prices from `fact_stock_daily`, with warnings that adjusted prices, halts, limits, liquidity, and historical membership reconstruction are not yet implemented.

## Error Handling

The stage blocks when:

- Required artifacts are missing.
- Any required artifact fails schema validation.
- `lookahead_report` contains a blocker.
- `backtest_prices` cannot produce any valid forward-return pairs for any configured horizon.
- Factor output contains future dates or invalid values.
- No valid cross-sections remain for all requested horizons.

The stage warns, but may continue, when:

- Some trailing factor dates cannot be evaluated because target prices are outside the buffer.
- Some rows are dropped because current or target close is missing.
- Some date/horizon slices do not have enough assets for grouping.
- Raw unadjusted close prices are used.
- Costs are recorded but not applied.
- Trade halts, limit-up/limit-down, capacity, and historical index membership are not modeled.

## Testing

Tests cover five risk areas.

### Schema Tests

Add unit tests for `BacktestPriceSchema`:

- Valid payload.
- Empty calendar.
- Unsorted or duplicated calendar.
- Empty rows.
- Missing row fields.
- Non-finite or non-positive prices.
- Invalid buffer dates.
- Invalid max horizon.

### Data Agent Tests

Verify `PostgresDataAgent` emits:

- `factor_input` limited to the configured research window.
- `backtest_prices` extended through the maximum forward-return horizon.
- Matching `research_id` across both artifacts.

### Factor Agent Tests

Verify point-in-time execution:

- A factor function sees only rows with `date <= evaluation_date`.
- The agent accepts only output for the current evaluation date.
- Future-date output blocks.
- Duplicate rows block.
- Non-finite values block.

### Backtest Engine Tests

Use a small deterministic data set with hand-computed expected values for:

- Forward returns.
- IC.
- Rank IC with ties.
- Group returns.
- `high_minus_low`.
- `low_minus_high`.
- Coverage.
- Turnover.
- Skipped slices.

### Agent and Orchestrator Tests

Verify:

- Missing artifacts block.
- Schema blockers block.
- Lookahead blockers block.
- A valid run writes a `BacktestResultSchema` artifact without stub fields.
- The existing orchestrator can continue to downstream Stat/Report stubs after the real backtest stage.

## Acceptance Criteria

Stage 3 is complete when:

- The test suite passes.
- A real `backtest_result.json` is produced without `stub=true`.
- The result includes date-indexed IC and Rank IC series for configured horizons.
- Group returns include configured groups when sample size allows.
- Both long-short directions are present.
- Coverage and turnover are present.
- `assumptions` and `warnings` explicitly document first-slice limitations.
- The Stage 3 roadmap status is updated after implementation.

## Implementation Notes

Prefer no new numerical dependencies for Stage 3. Pearson, average-rank Spearman, equal-weight group returns, and turnover can be implemented deterministically in the local engine and covered with exact tests.

The existing `BacktestResultSchema` is sufficient. Direction-specific long-short rows should use `long_group` and `short_group`; direction names can be reflected in summary metric keys and turnover portfolio labels.

