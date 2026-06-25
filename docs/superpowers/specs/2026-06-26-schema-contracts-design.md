# Schema Contracts Design

## Context

The quant research workflow is moving from ingestion-only code toward a multi-agent factor research agent. The first implementation slice must define strict schemas and artifact contracts before building factor generation, lookahead checks, backtests, registry writes, or reports.

The repository already contains Python ingestion modules under `src/quant_research` and unit tests under `tests`. The schema layer should follow that simple structure: small modules, standard library first, and behavior covered by direct unit tests.

## Goal

Build a lightweight contract layer that defines the required shapes for research configuration and first-stage research artifacts. Later agents will exchange only these structured payloads, and orchestration can stop when schema validation produces blocker issues.

## Approach

Use standard-library dataclasses and explicit validation methods instead of adding a new dependency. Each schema object will expose `schema_version`, `validate()`, `to_dict()`, and `from_dict()`. Validation returns a structured `ValidationResult` rather than raising for ordinary bad input, so orchestration can report all detected issues at once.

This first slice defines only the core contract types needed to start multi-agent work:

- `ResearchConfigSchema`
- `DataQualitySchema`
- `FactorValueSchema`
- `LookaheadReportSchema`
- `ReportManifestSchema`

Backtest, statistical test, factor registry, and report rendering schemas remain out of this slice. They will be added as separate reviewed features after this foundation is accepted.

## Boundaries

In scope:

- A new `quant_research.schemas` package.
- Shared validation primitives: `Severity`, `ValidationIssue`, and `ValidationResult`.
- Versioned schema dataclasses for the first five artifacts.
- Deterministic `to_dict()` and `from_dict()` helpers for JSON/YAML-friendly payloads.
- Tests covering valid payloads, missing required fields, invalid dates, invalid severities, and `research_id` consistency.

Out of scope:

- Running factor calculations.
- Writing parquet or Markdown files.
- Database migrations for factor registry tables.
- Agent orchestration or LLM tool routing.
- Pydantic, JSON Schema, or YAML parser dependencies.

## Data Flow

The first research task contract is:

```text
ResearchConfigSchema
  -> DataQualitySchema
  -> FactorValueSchema
  -> LookaheadReportSchema
  -> ReportManifestSchema
```

Every artifact includes `research_id`. Validation can compare artifact `research_id` values later in the orchestrator, but each schema validates that its own `research_id` is present and non-empty.

## Error Handling

Schema validation does not silently coerce unsafe values. Invalid or missing required fields produce `ValidationIssue` entries with `severity="blocker"`. Warnings and info are allowed for quality and audit reports, but the schema layer itself must mark structural contract failures as blockers.

## Testing

Implementation must use TDD. Each task starts by adding a failing test, running it to confirm the expected failure, then implementing the minimum schema code. After each schema feature, run the targeted test. After the final task, run the full test suite:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

## Review

After this slice is implemented, request a code review before starting the next feature. Review should focus on contract clarity, validation strictness, dependency creep, and whether future agents can consume the schemas without implicit context.
