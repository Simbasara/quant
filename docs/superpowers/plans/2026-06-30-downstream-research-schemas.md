# Downstream Research Schemas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add strict schema contracts for downstream research artifacts so real audit, backtest, statistical test, and registry agents can replace stubs safely.

**Architecture:** Extend the existing `quant_research.schemas` package with three focused dataclass-based schema modules: `BacktestResultSchema`, `StatTestResultSchema`, and `FactorRegistrySchema`. Keep the current validation style: normal bad payloads return `ValidationResult` blocker issues, schemas round-trip through `from_dict()` / `to_dict()`, and the orchestrator blocks invalid schema artifacts before writing them.

**Tech Stack:** Python 3.14, standard-library `dataclasses`, existing schema helpers in `quant_research.schemas.common`, existing `pytest` / `unittest` tests.

**Execution Status:** Completed on 2026-06-30. Implemented in commits `6d3f83d`, `82c35e7`, `dc4cd1d`, `a1eec0c`, `16ff7c0`, `c764be0`, and `85436d9`. Final verification: `202 passed, 50 subtests passed`.

---

## File Structure

- Create: `src/quant_research/schemas/backtest_result.py`
  - Defines `BacktestResultSchema` and validation for non-stub IC, Rank IC, group return, long-short, turnover, coverage, assumptions, and warnings payloads.
- Create: `src/quant_research/schemas/stat_test_result.py`
  - Defines `StatTestResultSchema` and validation for statistical test rows, robustness slices, multiple-testing warning, and interpretation.
- Create: `src/quant_research/schemas/factor_registry.py`
  - Defines `FactorRegistrySchema` and validation for explicit candidate factor registration payloads.
- Modify: `src/quant_research/schemas/__init__.py`
  - Exports the three new schema classes.
- Modify: `tests/test_schema_contracts.py`
  - Adds schema round-trip and blocker tests.
- Modify: `tests/test_research_orchestrator.py`
  - Adds one integration test proving invalid downstream schema artifacts block before artifact write.

## Task 1: BacktestResultSchema

**Files:**
- Create: `src/quant_research/schemas/backtest_result.py`
- Modify: `src/quant_research/schemas/__init__.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write failing schema tests**

Append these methods inside `SchemaContractTests` in `tests/test_schema_contracts.py`:

```python
    def test_backtest_result_round_trips_and_validates(self):
        from quant_research.schemas import BacktestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "forward_return_horizons": [1, 5, 20],
            "ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.12, "sample_size": 300}
            ],
            "rank_ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
            ],
            "summary_metrics": {"ic_mean_1d": 0.12, "rank_ic_mean_1d": 0.10, "icir_1d": 1.5},
            "group_returns": [
                {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60},
                {"date": "2024-01-02", "horizon": 1, "group": 5, "return": 0.02, "asset_count": 60},
            ],
            "long_short_returns": [
                {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
            ],
            "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": 0.25}],
            "coverage": [{"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}],
            "assumptions": {"price_rule": "close_to_forward_close", "adjustment": "unadjusted"},
            "warnings": ["uses current HS300 membership at or before end_date"],
        }

        schema = BacktestResultSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_backtest_result_blocks_missing_required_content(self):
        from quant_research.schemas import BacktestResultSchema

        schema = BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "",
                "forward_return_horizons": [],
                "ic_series": [],
                "rank_ic_series": "bad",
                "summary_metrics": [],
                "group_returns": [],
                "long_short_returns": [],
                "turnover": [],
                "coverage": [],
                "assumptions": {},
                "warnings": ["uses current HS300 membership at or before end_date"],
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("factor_name", fields)
        self.assertIn("forward_return_horizons", fields)
        self.assertIn("ic_series", fields)
        self.assertIn("rank_ic_series", fields)
        self.assertIn("summary_metrics", fields)
        self.assertIn("group_returns", fields)
        self.assertIn("long_short_returns", fields)
        self.assertIn("coverage", fields)
        self.assertIn("assumptions.price_rule", fields)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_backtest_result_round_trips_and_validates tests/test_schema_contracts.py::SchemaContractTests::test_backtest_result_blocks_missing_required_content -q
```

Expected: FAIL with `ImportError` or `cannot import name 'BacktestResultSchema'`.

- [ ] **Step 3: Implement BacktestResultSchema**

Create `src/quant_research/schemas/backtest_result.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


def _copy(value: object) -> object:
    if isinstance(value, dict):
        return {key: _copy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy(item) for item in value]
    return value


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _require_non_empty_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list"))


def _require_dict(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict):
        issues.append(blocker(field_name, f"{field_name} must be a dict"))


def _require_number(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a number"))


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _validate_metric_series(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_list(field_name, value, issues)
    for index, row in enumerate(_list_or_empty(value)):
        prefix = f"{field_name}[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        parse_iso_date(f"{prefix}.date", row.get("date"), issues)
        _require_positive_int(f"{prefix}.horizon", row.get("horizon"), issues)
        _require_number(f"{prefix}.value", row.get("value"), issues)
        _require_positive_int(f"{prefix}.sample_size", row.get("sample_size"), issues)


def _validate_group_returns(value: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_list("group_returns", value, issues)
    for index, row in enumerate(_list_or_empty(value)):
        prefix = f"group_returns[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        parse_iso_date(f"{prefix}.date", row.get("date"), issues)
        _require_positive_int(f"{prefix}.horizon", row.get("horizon"), issues)
        _require_positive_int(f"{prefix}.group", row.get("group"), issues)
        _require_number(f"{prefix}.return", row.get("return"), issues)
        _require_positive_int(f"{prefix}.asset_count", row.get("asset_count"), issues)


def _validate_long_short_returns(value: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_list("long_short_returns", value, issues)
    for index, row in enumerate(_list_or_empty(value)):
        prefix = f"long_short_returns[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        parse_iso_date(f"{prefix}.date", row.get("date"), issues)
        _require_positive_int(f"{prefix}.horizon", row.get("horizon"), issues)
        _require_number(f"{prefix}.return", row.get("return"), issues)
        _require_positive_int(f"{prefix}.long_group", row.get("long_group"), issues)
        _require_positive_int(f"{prefix}.short_group", row.get("short_group"), issues)


def _validate_coverage(value: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_list("coverage", value, issues)
    for index, row in enumerate(_list_or_empty(value)):
        prefix = f"coverage[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        parse_iso_date(f"{prefix}.date", row.get("date"), issues)
        _require_positive_int(f"{prefix}.asset_count", row.get("asset_count"), issues)
        _require_positive_int(f"{prefix}.factor_count", row.get("factor_count"), issues)
        _require_number(f"{prefix}.coverage", row.get("coverage"), issues)


@dataclass(frozen=True)
class BacktestResultSchema:
    schema_version: object
    research_id: object
    factor_name: object
    forward_return_horizons: object = field(default_factory=list)
    ic_series: object = field(default_factory=list)
    rank_ic_series: object = field(default_factory=list)
    summary_metrics: object = field(default_factory=dict)
    group_returns: object = field(default_factory=list)
    long_short_returns: object = field(default_factory=list)
    turnover: object = field(default_factory=list)
    coverage: object = field(default_factory=list)
    assumptions: object = field(default_factory=dict)
    warnings: object = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: object) -> "BacktestResultSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            factor_name=payload.get("factor_name", ""),
            forward_return_horizons=_copy(payload.get("forward_return_horizons", [])),
            ic_series=_copy(payload.get("ic_series", [])),
            rank_ic_series=_copy(payload.get("rank_ic_series", [])),
            summary_metrics=_copy(payload.get("summary_metrics", {})),
            group_returns=_copy(payload.get("group_returns", [])),
            long_short_returns=_copy(payload.get("long_short_returns", [])),
            turnover=_copy(payload.get("turnover", [])),
            coverage=_copy(payload.get("coverage", [])),
            assumptions=_copy(payload.get("assumptions", {})),
            warnings=_copy(payload.get("warnings", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "factor_name": self.factor_name,
            "forward_return_horizons": _copy(self.forward_return_horizons),
            "ic_series": _copy(self.ic_series),
            "rank_ic_series": _copy(self.rank_ic_series),
            "summary_metrics": _copy(self.summary_metrics),
            "group_returns": _copy(self.group_returns),
            "long_short_returns": _copy(self.long_short_returns),
            "turnover": _copy(self.turnover),
            "coverage": _copy(self.coverage),
            "assumptions": _copy(self.assumptions),
            "warnings": _copy(self.warnings),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("factor_name", self.factor_name, issues)
        if not isinstance(self.forward_return_horizons, list) or not self.forward_return_horizons:
            issues.append(blocker("forward_return_horizons", "forward_return_horizons must be a non-empty list"))
        else:
            for index, horizon in enumerate(self.forward_return_horizons):
                _require_positive_int(f"forward_return_horizons[{index}]", horizon, issues)
        _validate_metric_series("ic_series", self.ic_series, issues)
        _validate_metric_series("rank_ic_series", self.rank_ic_series, issues)
        _require_dict("summary_metrics", self.summary_metrics, issues)
        if isinstance(self.summary_metrics, dict) and not self.summary_metrics:
            issues.append(blocker("summary_metrics", "summary_metrics must not be empty"))
        _validate_group_returns(self.group_returns, issues)
        _validate_long_short_returns(self.long_short_returns, issues)
        if not isinstance(self.turnover, list):
            issues.append(blocker("turnover", "turnover must be a list"))
        _validate_coverage(self.coverage, issues)
        _require_dict("assumptions", self.assumptions, issues)
        assumptions = _dict_or_empty(self.assumptions)
        _require_non_empty_string("assumptions.price_rule", assumptions.get("price_rule"), issues)
        _require_non_empty_string("assumptions.adjustment", assumptions.get("adjustment"), issues)
        if not isinstance(self.warnings, list) or any(not isinstance(item, str) for item in self.warnings):
            issues.append(blocker("warnings", "warnings must be a list of strings"))
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.backtest_result import BacktestResultSchema
```

Add `"BacktestResultSchema"` to `__all__`.

- [ ] **Step 4: Run focused tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_backtest_result_round_trips_and_validates tests/test_schema_contracts.py::SchemaContractTests::test_backtest_result_blocks_missing_required_content -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/schemas/backtest_result.py src/quant_research/schemas/__init__.py tests/test_schema_contracts.py
git commit -m "feat: add backtest result schema"
```

## Task 2: StatTestResultSchema

**Files:**
- Create: `src/quant_research/schemas/stat_test_result.py`
- Modify: `src/quant_research/schemas/__init__.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write failing schema tests**

Append these methods inside `SchemaContractTests` in `tests/test_schema_contracts.py`:

```python
    def test_stat_test_result_round_trips_and_validates(self):
        from quant_research.schemas import StatTestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "tests": [
                {
                    "method": "ic_mean_t_test",
                    "target": "ic_1d",
                    "statistic": 2.4,
                    "p_value": 0.02,
                    "sample_size": 240,
                    "interpretation": "IC mean is positive with first-pass statistical significance.",
                }
            ],
            "robustness_slices": [
                {"slice_name": "year_2024", "metric": "ic_mean_1d", "value": 0.03, "sample_size": 240}
            ],
            "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
            "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
        }

        schema = StatTestResultSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_stat_test_result_blocks_malformed_tests(self):
        from quant_research.schemas import StatTestResultSchema

        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [{"method": "", "target": "", "statistic": "bad", "sample_size": 0}],
                "robustness_slices": "bad",
                "multiple_testing_warning": "",
                "interpretation": "",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].method", fields)
        self.assertIn("tests[0].target", fields)
        self.assertIn("tests[0].statistic", fields)
        self.assertIn("tests[0].p_value", fields)
        self.assertIn("tests[0].sample_size", fields)
        self.assertIn("robustness_slices", fields)
        self.assertIn("multiple_testing_warning", fields)
        self.assertIn("interpretation", fields)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_stat_test_result_round_trips_and_validates tests/test_schema_contracts.py::SchemaContractTests::test_stat_test_result_blocks_malformed_tests -q
```

Expected: FAIL with `ImportError` or `cannot import name 'StatTestResultSchema'`.

- [ ] **Step 3: Implement StatTestResultSchema**

Create `src/quant_research/schemas/stat_test_result.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.backtest_result import _copy, _list_or_empty, _require_number, _require_positive_int
from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


def _require_non_empty_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list"))


def _validate_tests(value: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_list("tests", value, issues)
    for index, row in enumerate(_list_or_empty(value)):
        prefix = f"tests[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        _require_non_empty_string(f"{prefix}.method", row.get("method"), issues)
        _require_non_empty_string(f"{prefix}.target", row.get("target"), issues)
        _require_number(f"{prefix}.statistic", row.get("statistic"), issues)
        _require_number(f"{prefix}.p_value", row.get("p_value"), issues)
        _require_positive_int(f"{prefix}.sample_size", row.get("sample_size"), issues)
        _require_non_empty_string(f"{prefix}.interpretation", row.get("interpretation"), issues)


def _validate_robustness_slices(value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list):
        issues.append(blocker("robustness_slices", "robustness_slices must be a list"))
        return
    for index, row in enumerate(value):
        prefix = f"robustness_slices[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
            continue
        _require_non_empty_string(f"{prefix}.slice_name", row.get("slice_name"), issues)
        _require_non_empty_string(f"{prefix}.metric", row.get("metric"), issues)
        _require_number(f"{prefix}.value", row.get("value"), issues)
        _require_positive_int(f"{prefix}.sample_size", row.get("sample_size"), issues)


@dataclass(frozen=True)
class StatTestResultSchema:
    schema_version: object
    research_id: object
    tests: object = field(default_factory=list)
    robustness_slices: object = field(default_factory=list)
    multiple_testing_warning: object = ""
    interpretation: object = ""

    @classmethod
    def from_dict(cls, payload: object) -> "StatTestResultSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            tests=_copy(payload.get("tests", [])),
            robustness_slices=_copy(payload.get("robustness_slices", [])),
            multiple_testing_warning=payload.get("multiple_testing_warning", ""),
            interpretation=payload.get("interpretation", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "tests": _copy(self.tests),
            "robustness_slices": _copy(self.robustness_slices),
            "multiple_testing_warning": self.multiple_testing_warning,
            "interpretation": self.interpretation,
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _validate_tests(self.tests, issues)
        _validate_robustness_slices(self.robustness_slices, issues)
        _require_non_empty_string("multiple_testing_warning", self.multiple_testing_warning, issues)
        _require_non_empty_string("interpretation", self.interpretation, issues)
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.stat_test_result import StatTestResultSchema
```

Add `"StatTestResultSchema"` to `__all__`.

- [ ] **Step 4: Run focused tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_stat_test_result_round_trips_and_validates tests/test_schema_contracts.py::SchemaContractTests::test_stat_test_result_blocks_malformed_tests -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/schemas/stat_test_result.py src/quant_research/schemas/__init__.py tests/test_schema_contracts.py
git commit -m "feat: add statistical test result schema"
```

## Task 3: FactorRegistrySchema

**Files:**
- Create: `src/quant_research/schemas/factor_registry.py`
- Modify: `src/quant_research/schemas/__init__.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write failing schema tests**

Append these methods inside `SchemaContractTests` in `tests/test_schema_contracts.py`:

```python
    def test_factor_registry_round_trips_and_validates_candidate(self):
        from quant_research.schemas import FactorRegistrySchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "factor_version": "v1",
            "status": "candidate",
            "definition": {"module": "tests.fixtures.sample_factors", "function": "close_to_open_return"},
            "dependencies": {"fields": ["open", "close"], "source": "postgres.fact_stock_daily"},
            "quality_summary": {"coverage": 0.99},
            "backtest_summary": {"ic_mean_1d": 0.03},
            "stat_summary": {"ic_t_test_p_value": 0.02},
            "review": {"reviewer": "", "decision": "pending", "notes": "candidate requires human review"},
        }

        schema = FactorRegistrySchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_factor_registry_blocks_approved_without_review_and_bad_status(self):
        from quant_research.schemas import FactorRegistrySchema

        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "approved",
                "definition": {},
                "dependencies": {},
                "quality_summary": {},
                "backtest_summary": {},
                "stat_summary": {},
                "review": {"reviewer": "", "decision": "pending", "notes": ""},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("status", fields)
        self.assertIn("definition", fields)
        self.assertIn("dependencies", fields)
        self.assertIn("quality_summary", fields)
        self.assertIn("backtest_summary", fields)
        self.assertIn("stat_summary", fields)
        self.assertIn("review.notes", fields)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_factor_registry_round_trips_and_validates_candidate tests/test_schema_contracts.py::SchemaContractTests::test_factor_registry_blocks_approved_without_review_and_bad_status -q
```

Expected: FAIL with `ImportError` or `cannot import name 'FactorRegistrySchema'`.

- [ ] **Step 3: Implement FactorRegistrySchema**

Create `src/quant_research/schemas/factor_registry.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.backtest_result import _copy
from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string

ALLOWED_REGISTRY_STATUSES = {"draft", "candidate", "rejected", "deprecated"}


def _require_non_empty_dict(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty dict"))


@dataclass(frozen=True)
class FactorRegistrySchema:
    schema_version: object
    research_id: object
    factor_name: object
    factor_version: object
    status: object
    definition: object = field(default_factory=dict)
    dependencies: object = field(default_factory=dict)
    quality_summary: object = field(default_factory=dict)
    backtest_summary: object = field(default_factory=dict)
    stat_summary: object = field(default_factory=dict)
    review: object = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: object) -> "FactorRegistrySchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            factor_name=payload.get("factor_name", ""),
            factor_version=payload.get("factor_version", ""),
            status=payload.get("status", ""),
            definition=_copy(payload.get("definition", {})),
            dependencies=_copy(payload.get("dependencies", {})),
            quality_summary=_copy(payload.get("quality_summary", {})),
            backtest_summary=_copy(payload.get("backtest_summary", {})),
            stat_summary=_copy(payload.get("stat_summary", {})),
            review=_copy(payload.get("review", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "factor_name": self.factor_name,
            "factor_version": self.factor_version,
            "status": self.status,
            "definition": _copy(self.definition),
            "dependencies": _copy(self.dependencies),
            "quality_summary": _copy(self.quality_summary),
            "backtest_summary": _copy(self.backtest_summary),
            "stat_summary": _copy(self.stat_summary),
            "review": _copy(self.review),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("factor_name", self.factor_name, issues)
        _require_non_empty_string("factor_version", self.factor_version, issues)
        if self.status not in ALLOWED_REGISTRY_STATUSES:
            issues.append(
                blocker(
                    "status",
                    "status must be one of draft, candidate, rejected, deprecated; approved requires explicit review flow",
                )
            )
        _require_non_empty_dict("definition", self.definition, issues)
        _require_non_empty_dict("dependencies", self.dependencies, issues)
        _require_non_empty_dict("quality_summary", self.quality_summary, issues)
        _require_non_empty_dict("backtest_summary", self.backtest_summary, issues)
        _require_non_empty_dict("stat_summary", self.stat_summary, issues)
        if not isinstance(self.review, dict):
            issues.append(blocker("review", "review must be a dict"))
        else:
            _require_non_empty_string("review.decision", self.review.get("decision"), issues)
            _require_non_empty_string("review.notes", self.review.get("notes"), issues)
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.factor_registry import FactorRegistrySchema
```

Add `"FactorRegistrySchema"` to `__all__`.

- [ ] **Step 4: Run focused tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_factor_registry_round_trips_and_validates_candidate tests/test_schema_contracts.py::SchemaContractTests::test_factor_registry_blocks_approved_without_review_and_bad_status -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add src/quant_research/schemas/factor_registry.py src/quant_research/schemas/__init__.py tests/test_schema_contracts.py
git commit -m "feat: add factor registry schema"
```

## Task 4: Orchestrator Schema Gate Coverage

**Files:**
- Modify: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Add failing integration test**

Append this test to `tests/test_research_orchestrator.py`:

```python
def test_orchestrator_blocks_invalid_downstream_schema_before_artifact_write():
    from quant_research.schemas import BacktestResultSchema

    class BadBacktestAgent(BaseAgent):
        name = "backtest"

        def run(self, context):
            artifact = BacktestResultSchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "factor_name": "",
                    "forward_return_horizons": [],
                    "ic_series": [],
                    "rank_ic_series": [],
                    "summary_metrics": {},
                    "group_returns": [],
                    "long_short_returns": [],
                    "turnover": [],
                    "coverage": [],
                    "assumptions": {},
                    "warnings": [],
                }
            )
            return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"backtest_result": artifact})

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(tmpdir, backtest_agent=BadBacktestAgent()).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "backtest"
        assert "backtest_result" not in result.artifact_paths
        assert not (Path(tmpdir) / "research-001" / "backtest_result.json").exists()
```

- [ ] **Step 2: Run test to verify it passes with the new schema**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py::test_orchestrator_blocks_invalid_downstream_schema_before_artifact_write -q
```

Expected: PASS because `ResearchOrchestrator._schema_blocker()` already blocks artifacts with `validate()` blockers.

- [ ] **Step 3: Run schema and orchestrator suites**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 4: Commit**

Run:

```bash
git add tests/test_research_orchestrator.py
git commit -m "test: cover downstream schema artifact gates"
```

## Task 5: Final Verification

**Files:**
- Inspect: `src/quant_research/schemas/backtest_result.py`
- Inspect: `src/quant_research/schemas/stat_test_result.py`
- Inspect: `src/quant_research/schemas/factor_registry.py`
- Inspect: `src/quant_research/schemas/__init__.py`
- Inspect: `tests/test_schema_contracts.py`
- Inspect: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Run full test suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Search for remaining stub leaks in new schemas**

Run:

```bash
rg -n "stub=True|not_for_research_use|approved requires explicit review flow|BacktestResultSchema|StatTestResultSchema|FactorRegistrySchema" src/quant_research/schemas tests
```

Expected:

- New schema class names appear.
- `approved requires explicit review flow` appears only in `factor_registry.py`.
- `stub=True` and `not_for_research_use` do not appear in the new schema modules.

- [ ] **Step 3: Inspect final diff**

Run:

```bash
git diff --stat HEAD~4..HEAD
git diff --name-only HEAD~4..HEAD
```

Expected changed files:

```text
src/quant_research/schemas/__init__.py
src/quant_research/schemas/backtest_result.py
src/quant_research/schemas/factor_registry.py
src/quant_research/schemas/stat_test_result.py
tests/test_research_orchestrator.py
tests/test_schema_contracts.py
```

- [ ] **Step 4: Final status note**

Record this outcome in the handoff:

```text
Downstream research schemas are in place. The next implementation plan should replace the stub AuditAgent with a real daily price-data LookaheadGuard MVP.
```

## Self-Review

Spec coverage:

- `BacktestResultSchema`: covered by Task 1.
- `StatTestResultSchema`: covered by Task 2.
- `FactorRegistrySchema`: covered by Task 3.
- Orchestrator schema blocker behavior for downstream artifacts: covered by Task 4.
- Full verification and scope check: covered by Task 5.

Placeholder scan:

- This plan contains no deferred implementation markers inside the tasks.
- All test commands and expected results are explicit.
- All code-introducing steps include concrete code blocks.

Type consistency:

- The schema class names match exports and tests: `BacktestResultSchema`, `StatTestResultSchema`, `FactorRegistrySchema`.
- Validation methods consistently return `ValidationResult`.
- Normal invalid payloads produce blocker issues instead of raising exceptions.
