# Real PostgreSQL Backtest Roadmap

## Purpose

This document records the path from the current database-backed factor execution MVP to a real local quantitative research loop using PostgreSQL data.

The immediate goal is not to build every first-stage requirement at once. The goal is to make one auditable, non-stub path work end to end:

```text
PostgreSQL daily bars -> Python factor -> lookahead gate -> IC/group/long-short backtest -> statistical tests -> candidate artifacts -> Markdown report
```

## Current State

The project already has a working local data and orchestration foundation.

Implemented and tested:

- `ResearchOrchestrator` runs staged agents, writes JSON artifacts, records run state, and stops on blockers.
- `PostgresDataAgent` reads real rows from `fact_stock_daily`, resolves supported universes, writes `factor_input.json`, and emits `data_quality.json`.
- `PythonFactorAgent` imports a configured Python factor function, executes it against structured input rows, validates `FactorValueSchema`, and writes `factor_values.json`.
- The local PostgreSQL database contains HS300 daily and financial data sufficient for a first database-backed factor research demo.

Current verified local database snapshot:

- `fact_stock_daily`: 905,308 rows, 300 assets, date range `20110104` to `20260626`.
- `dim_index_weight`: 2,700 rows, 300 current HS300 constituents, date range `20260202` to `20260601`.
- `fact_income_statement`: 41,874 rows, 300 assets, report period range `20011231` to `20260331`.
- `fact_balance_sheet`: 47,976 rows, 300 assets, report period range `20061231` to `20260331`.
- `fact_cash_flow`: 41,954 rows, 300 assets, report period range `20061231` to `20260331`.

Test baseline before downstream schema work:

```text
179 passed, 50 subtests passed
```

Current test baseline after Stage 1:

```text
202 passed, 50 subtests passed
```

## Current Boundary

The project can read real PostgreSQL data, generate real Python factor values, block obvious daily price-data lookahead leaks, and calculate real daily cross-sectional backtest metrics.

The project cannot yet claim a complete real quantitative analysis loop because statistical testing, Markdown report generation, and candidate registration remain stubbed or unimplemented:

- `AuditAgent` runs the real daily price-data `LookaheadGuard` and persists its report before the orchestrator evaluates blockers.
- `BacktestAgent` runs the real daily cross-sectional engine and calculates IC, Rank IC, group returns, long-short returns, coverage, and turnover where sufficient data exists.
- `StatAgent` is a deterministic stub and does not run t-tests, monotonicity checks, robustness checks, or multiple-test warnings.
- `ReportAgent` writes a manifest-shaped artifact but does not render a formal Markdown research report.
- There is no real `RegistryAgent` for candidate factor registration.
- `BacktestResultSchema`, `StatTestResultSchema`, and `FactorRegistrySchema` are implemented and exported.
- Invalid downstream schema artifacts are blocked before artifact write.
- PostgreSQL registry tables for research runs, factor definitions, factor values, checks, backtests, statistical tests, reviews, and report manifests are not implemented.

## Distance to a Real PG Quantitative Loop

Real PostgreSQL reads, Python factor calculation, daily price-data lookahead checks, and real cross-sectional backtesting already work. Two core implementation stages remain before the project can run a non-stub quantitative analysis loop: real statistical tests and Markdown report generation. Explicit candidate registration is the third remaining stage for the complete first-stage MVP.

Stages 2 and 3 are complete. The next development task is Stage 4, the real `StatAgent` MVP. A credible first complete PG research loop should only be claimed after Stages 4 and 5 are complete and verified together.

## Important Research Limitations

The first real PG backtest slice must state these limitations in every report and artifact summary:

- The current HS300 universe resolver uses the latest index membership at or before `end_date`; it does not reconstruct historical constituents.
- The first backtest should use a clearly stated price rule, preferably close-to-forward-close, until open/VWAP execution rules are implemented.
- The first slice should use raw, unadjusted `fact_stock_daily` prices unless an explicit adjustment path is added.
- Industry, market-cap, suspension, limit-up/limit-down, and capacity constraints are not available in the first real backtest slice unless separately implemented.
- Statistical significance is not a trading profitability guarantee.

## Recommended Next Route

Use a gate-first research loop route. Do not expand all data sources before the remaining real research loop stages work.

Recommended route:

```text
1. Strict downstream schemas (completed 2026-06-30)
2. Real LookaheadGuard MVP (completed 2026-06-30)
3. Real BacktestAgent MVP (completed 2026-07-01)
4. Real StatAgent MVP
5. Markdown ReportAgent MVP
6. Candidate RegistryAgent MVP
```

This route is preferred because the database, factor execution, and real backtesting path already exist. The largest current gap is the real statistical evaluation and subsequent reporting path.

## Stage 1: Downstream Schema Contracts

Status: completed on 2026-06-30.

Delivered:

- Strict backtest, statistical-test, and factor-registry schemas.
- Recursive payload snapshotting, JSON-compatibility checks, and finite/range validation for numerical results, including unrepresentable large integer blockers.
- Explicit blocking of automatic `approved` factor status or review decisions.
- Orchestrator integration coverage proving invalid downstream artifacts are not written.

Goal: make downstream artifacts strict before replacing stubs.

Create:

- `BacktestResultSchema`
- `StatTestResultSchema`
- `FactorRegistrySchema`

Minimum `BacktestResultSchema` content:

- `schema_version`
- `research_id`
- `factor_name`
- `forward_return_horizons`
- `ic_series`
- `rank_ic_series`
- `summary_metrics`
- `group_returns`
- `long_short_returns`
- `turnover`
- `coverage`
- `assumptions`
- `warnings`

Minimum `StatTestResultSchema` content:

- `schema_version`
- `research_id`
- `tests`
- `robustness_slices`
- `multiple_testing_warning`
- `interpretation`

Minimum `FactorRegistrySchema` content:

- `schema_version`
- `research_id`
- `factor_name`
- `factor_version`
- `status`
- `definition`
- `dependencies`
- `quality_summary`
- `backtest_summary`
- `stat_summary`
- `review`

Acceptance:

- Invalid schema payloads block the orchestrator before artifact write.
- Valid schema payloads are JSON serializable.
- Existing stub workflow remains usable during transition.

## Stage 2: Real LookaheadGuard MVP

Status: completed on 2026-06-30. Verification: `225 passed, 50 subtests passed in 0.18s`.

Goal: replace the stub audit stage with a real blocker gate for daily price-based factors.

Minimum checks:

- Every factor input row must include `as_of_date`.
- `as_of_date` must be less than or equal to the factor date.
- Factor input rows must not contain reserved leakage fields such as `future_return`, `forward_return`, `target_return`, `label`, `next_close`, or `next_open`.
- Factor output dates must fall within the configured research window.
- Factor output asset IDs must exist in the data input artifact.
- Current index membership usage must produce a warning because historical membership reconstruction is not implemented.

Acceptance:

- Missing `as_of_date` produces a blocker.
- Future-dated availability produces a blocker.
- Reserved leakage fields produce a blocker.
- Historical membership limitation appears as a warning, not a blocker.
- Backtest does not run when audit has a failed blocker.

## Stage 3: Real BacktestAgent MVP

Status: completed on 2026-07-01. Verification: full test suite passed.

Delivered: the real `BacktestAgent` reads `factor_values.json`, `backtest_prices.json`, and `lookahead_report.json` to calculate daily cross-sectional factor metrics. The `factor_input.json` artifact remains upstream factor-generation input.

Delivered calculations:

- Forward returns for configured horizons, first using close-to-forward-close returns.
- Daily IC and Rank IC by factor date.
- IC mean, IC standard deviation, and ICIR.
- Quantile group returns using configured group count.
- High-minus-low and low-minus-high long-short returns.
- Per-date coverage.
- Turnover for the high-minus-low and low-minus-high portfolios when enough dates exist.

Explicit first-slice assumptions:

- Use daily close prices from `fact_stock_daily`.
- Do not simulate trade halts, price limits, or slippage beyond recording configured cost assumptions.
- Do not use historical index membership reconstruction.
- Do not use industry or market-cap neutralization unless those inputs are available.

Completion evidence:

- A real `backtest_result.json` is produced without `stub=true`.
- IC and Rank IC series have date-indexed entries.
- Group return output includes every configured group when enough assets exist.
- Long-short return output records the construction rule.
- The reportable assumptions section is present.

## Stage 4: Real StatAgent MVP

Goal: decide whether the backtest result is likely noise, using first-pass statistical checks.

Minimum tests:

- IC mean t-test.
- Rank IC mean t-test.
- Long-short return t-test.
- Group monotonicity check.
- Per-year sample split summary when the date range spans multiple years.
- Multiple-testing risk warning.

Acceptance:

- A real `stat_test_result.json` is produced without `stub=true`.
- Each test records method, statistic, p-value where applicable, sample size, and interpretation.
- Empty or insufficient samples produce warnings or blockers according to severity.
- Statistical interpretations avoid claiming real-trading profitability.

## Stage 5: Markdown ReportAgent MVP

Goal: render a local Markdown report that a researcher can review without reading raw JSON artifacts.

Minimum report sections:

- Research summary.
- Frozen config snapshot.
- Data quality summary.
- Lookahead checks.
- Factor coverage and distribution summary.
- IC and Rank IC analysis.
- Group return and long-short performance.
- Statistical test results.
- Assumptions and known limitations.
- Candidate registration recommendation.
- Artifact index.

Acceptance:

- `research_report.md` is written under the research artifact directory.
- `report_manifest.json` references the Markdown report and all core artifacts.
- The report includes limitations about current HS300 membership, price rule, unadjusted prices, and missing execution constraints.

## Stage 6: Candidate RegistryAgent MVP

Goal: support explicit candidate factor registration in PostgreSQL after audit, backtest, and statistical artifacts exist.

Minimum tables:

- `research_runs`
- `factor_definitions`
- `factor_values`
- `lookahead_checks`
- `backtest_results`
- `stat_test_results`
- `factor_reviews`
- `report_manifests`

Minimum write behavior:

- Write `candidate` status only.
- Do not write `approved` without explicit human review.
- Do not write candidate records when lookahead checks contain failed blockers.
- Preserve artifacts even if registry writes fail.

Acceptance:

- Candidate registration can be run as an explicit action.
- Registry payload links back to `research_id`.
- Factor definition, dependency fields, quality summary, backtest summary, and statistical summary are stored or referenced.

## First Real PG Backtest Demo

The first demo should use a simple price-based Python factor and the existing HS300 daily table.

Recommended demo config:

- Market: `cn_a`
- Universe: `{"type": "index", "value": "000300.SH"}`
- Date range: a short range first, such as one calendar year.
- Frequency: `1d`
- Factor: close-to-open return or 5-day reversal fixture.
- Forward returns: `[1, 5, 20]`
- Groups: `5`
- Cost assumptions: recorded but not fully simulated in the first slice.

Expected artifacts:

```text
research_config.json
data_quality.json
factor_input.json
factor_values.json
lookahead_report.json
backtest_result.json
stat_test_result.json
research_report.md
report_manifest.json
run_state.json
```

## Execution Order

Completed work and next implementation order:

1. Add downstream schemas and tests (completed 2026-06-30).
2. Replace `AuditAgent` with a real daily price-data `LookaheadGuard` implementation (completed 2026-06-30).
3. Replace `BacktestAgent` with a real daily cross-sectional factor backtest implementation (completed 2026-07-01).
4. Next: replace `StatAgent` with real statistical tests.
5. Replace `ReportAgent` manifest-only behavior with Markdown rendering.
6. Add explicit candidate registry write support.

Do not make `RegistryAgent` automatic before the audit, backtest, and stat stages are reliable.

## Definition of Ready for Real Quant Analysis

The project can be considered ready for first real local quantitative analysis when this command-level outcome is possible:

```text
Given a validated research config and a Python factor function,
the orchestrator reads real PostgreSQL rows,
computes factor values,
passes or blocks lookahead checks,
calculates non-stub IC/group/long-short metrics,
runs non-stub statistical tests,
and writes a Markdown report with all assumptions and limitations.
```

## Definition of Done for First-Stage MVP

The first-stage MVP is complete when:

- A real PG-backed research run produces every expected artifact.
- Any failed lookahead blocker stops backtest, registry, and approval actions.
- Backtest and stat artifacts are schema-validated.
- The Markdown report is human-readable and reproducible from artifacts.
- Candidate registration is explicit and never writes `approved` automatically.
- Tests cover schema blockers, audit blockers, normal backtest output, insufficient data, and report generation.

## Deferred Work

Defer these until after the first real PG backtest loop works:

- Historical index constituent reconstruction.
- Adjusted price pipeline.
- `daily_basic`, `adj_factor`, suspension, and limit price ingestion.
- Industry and market-cap neutralization.
- Financial statement announcement-date alignment for accounting factors.
- Portfolio optimizer constraints.
- HTML/PDF report rendering.
- Batch research scheduling.
- Web UI or service API.
