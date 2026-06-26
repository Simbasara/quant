# Research Orchestrator Skeleton Design

## Context

The schema contract layer is complete. The next slice should make those contracts useful by adding a local, testable multi-agent workflow skeleton. This slice does not implement real Tushare reads, real factor computation, real backtests, statistical tests, PostgreSQL registry writes, or Markdown report rendering. It defines the orchestration boundary that those implementations will plug into later.

The existing codebase is a small Python package under `src/quant_research`, with unit tests under `tests`. The implementation should stay dependency-light and follow the repository's direct dataclass/function style.

## Goal

Build a minimal local `ResearchOrchestrator` that can execute a schema-validated research run through named agent stages, persist structured artifacts under one `research_id`, and stop when a gate produces blocker issues.

## Recommended Slice

This phase implements a runnable workflow skeleton:

```text
ResearchConfigSchema
  -> DataAgent
  -> FactorAgent
  -> AuditAgent
  -> BacktestAgent
  -> StatAgent
  -> ReportAgent
  -> ReportManifestSchema
```

Each agent is replaceable. The first implementation uses deterministic stub agents that return schema-shaped payloads, so the orchestrator behavior can be tested without external data, a database, or market libraries.

## Architecture

Add a new `quant_research.orchestration` package with four responsibilities:

- `AgentContext`: immutable run context shared with every agent, including `research_id`, config, artifact store, and run metadata.
- `AgentResult`: structured output from an agent, including stage name, status, artifact payloads, validation issues, and optional blocker reason.
- `ArtifactStore`: local filesystem writer/reader for JSON artifacts under `artifacts/<research_id>/` or a caller-provided root.
- `ResearchOrchestrator`: validates the config, executes stages in order, writes artifacts, updates run state, and stops on blockers.

Add a new `quant_research.agents` package for stage implementations:

- `DataAgent`: emits `DataQualitySchema`.
- `FactorAgent`: emits `FactorValueSchema`.
- `AuditAgent`: emits `LookaheadReportSchema`.
- `BacktestAgent`: emits a minimal JSON payload, not a final schema, because backtest schema is a later slice.
- `StatAgent`: emits a minimal JSON payload, not a final schema, because stat schema is a later slice.
- `ReportAgent`: emits `ReportManifestSchema`.

The orchestrator talks to agents only through the base protocol. It does not inspect agent internals.

## Data Flow

1. Caller submits a `ResearchConfigSchema`.
2. Orchestrator validates the config.
3. Orchestrator creates an `AgentContext` and a run state with status `running`.
4. For each stage, orchestrator calls `agent.run(context)`.
5. Each result is validated if it contains a known schema artifact.
6. Artifacts are written to the artifact store with stable names:
   - `research_config.json`
   - `data_quality.json`
   - `factor_values.json`
   - `lookahead_report.json`
   - `backtest_result.json`
   - `stat_test_result.json`
   - `report_manifest.json`
   - `run_state.json`
7. If any result or schema validation contains a blocker, status becomes `blocked` and later stages do not run.
8. If all stages pass, status becomes `completed`.

This slice writes factor values as JSON for simplicity. Parquet output remains a later implementation detail when real factor matrices are introduced.

## Gate Rules

The orchestrator blocks when any of these conditions happens:

- Config validation has a blocker.
- Agent returns `status="blocked"` or a blocker `ValidationIssue`.
- A schema artifact produced by an agent fails validation with a blocker.
- `AuditAgent` produces a `LookaheadReportSchema` check with `severity="blocker"` and `passed=False`.

Warnings and info issues are persisted but do not stop the run.

## Run State

Use a small dataclass for state:

- `research_id`
- `status`: `created`, `running`, `blocked`, `completed`, `failed`
- `current_stage`
- `completed_stages`
- `blocked_stage`
- `blockers`
- `artifact_paths`

Unexpected exceptions are converted to `failed` state and written to `run_state.json`. They should not delete already written artifacts.

## Stub Agent Behavior

The default stub agents are intentionally deterministic:

- `DataAgent` returns one passing info quality check.
- `FactorAgent` returns one factor row for the configured research id.
- `AuditAgent` returns one passing info lookahead check by default, with an option for tests to force a blocker.
- `BacktestAgent` returns a small JSON payload with stub metrics and a clear `stub=true` marker.
- `StatAgent` returns a small JSON payload with stub test results and a clear `stub=true` marker.
- `ReportAgent` builds a `ReportManifestSchema` from artifact paths already written by the store.

Stub outputs must not pretend to be research conclusions.

## Error Handling

Normal bad payloads become blocker validation issues. Unexpected exceptions become failed runs with an error summary in run state. The artifact store creates parent directories and writes JSON atomically enough for local tests by writing to a temporary file and replacing the target.

## Testing

Implementation must use TDD and subagent task cards. Required test coverage:

- Config blocker prevents all agents from running.
- Successful run writes all expected artifacts and ends `completed`.
- Lookahead blocker stops before backtest/stat/report stages.
- Agent schema validation blocker stops the run and records evidence.
- Agent exception marks run `failed` and preserves earlier artifacts.
- ArtifactStore writes and reads JSON under the configured root.
- Report manifest includes paths for written artifacts.

Each task must get a spec compliance review and a code quality review before the next task starts.

## Task Cards

### Card 1: Agent Protocols

Create the shared agent protocol types: `AgentContext`, `AgentResult`, `AgentStatus`, and `BaseAgent`. This card should not implement concrete agents.

### Card 2: Artifact Store

Implement local JSON artifact persistence with deterministic paths and read-back support. Include atomic write behavior suitable for local tests.

### Card 3: Run State

Implement `ResearchRunState` and helper methods for recording stage completion, blockers, failures, and artifact paths.

### Card 4: Stub Agents

Implement deterministic stub versions of `DataAgent`, `FactorAgent`, `AuditAgent`, `BacktestAgent`, `StatAgent`, and `ReportAgent`.

### Card 5: Research Orchestrator

Implement orchestration over injected agents, config validation, artifact writes, schema validation, and blocker gates.

### Card 6: End-to-End Tests

Add temp-directory integration tests for successful runs, config blockers, lookahead blockers, schema blockers, and agent exceptions.

### Card 7: Final Review

Run the full test suite and perform a final whole-slice review before moving to real DataAgent or FactorAgent implementation.

## Out of Scope

- Real Tushare reads.
- Real factor function loading.
- Parquet factor matrix writing.
- Real IC, backtest, or stat calculations.
- PostgreSQL factor registry writes.
- Markdown report rendering.
- Scheduler or service API.
