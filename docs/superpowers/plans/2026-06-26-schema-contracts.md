# Schema Contracts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first strict schema and artifact contract layer for the quant research agent.

**Architecture:** Add a focused `quant_research.schemas` package using standard-library dataclasses and explicit validation. Each schema is versioned, JSON-friendly, and returns structured validation issues instead of throwing for normal bad payloads.

**Tech Stack:** Python 3.14, standard library `dataclasses`, `datetime`, `enum`, existing `pytest`/`unittest` test style.

---

## File Structure

- Create: `src/quant_research/schemas/__init__.py`
  - Public exports for all schema primitives and first-slice schema classes.
- Create: `src/quant_research/schemas/common.py`
  - `Severity`, `ValidationIssue`, `ValidationResult`, date parsing helpers, and required-field helpers.
- Create: `src/quant_research/schemas/research_config.py`
  - `ResearchConfigSchema` with explicit dictionaries for universe, costs, rebalancing, neutralization, and factor function entrypoint.
- Create: `src/quant_research/schemas/data_quality.py`
  - `DataQualityCheck` and `DataQualitySchema`.
- Create: `src/quant_research/schemas/factor_values.py`
  - `FactorValueRow` and `FactorValueSchema`.
- Create: `src/quant_research/schemas/lookahead.py`
  - `LookaheadCheck` and `LookaheadReportSchema`.
- Create: `src/quant_research/schemas/report_manifest.py`
  - `ReportManifestSchema`.
- Create: `tests/test_schema_contracts.py`
  - Contract tests for valid payloads, blocker validation, serialization round-trips, and `research_id` linkage.

## Task 1: Shared Validation Primitives

**Files:**
- Create: `src/quant_research/schemas/__init__.py`
- Create: `src/quant_research/schemas/common.py`
- Test: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write the failing tests**

Add this initial test file:

```python
import unittest

from quant_research.schemas import Severity, ValidationIssue, ValidationResult


class SchemaContractTests(unittest.TestCase):
    def test_validation_result_reports_blockers(self):
        result = ValidationResult(
            issues=[
                ValidationIssue(
                    field="research_id",
                    severity=Severity.BLOCKER,
                    message="research_id is required",
                )
            ]
        )

        self.assertFalse(result.passed)
        self.assertTrue(result.has_blockers)
        self.assertEqual(
            result.to_dict(),
            {
                "passed": False,
                "has_blockers": True,
                "issues": [
                    {
                        "field": "research_id",
                        "severity": "blocker",
                        "message": "research_id is required",
                    }
                ],
            },
        )

    def test_validation_result_passes_without_issues(self):
        result = ValidationResult()

        self.assertTrue(result.passed)
        self.assertFalse(result.has_blockers)
        self.assertEqual(result.to_dict(), {"passed": True, "has_blockers": False, "issues": []})


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'quant_research.schemas'`.

- [ ] **Step 3: Implement shared primitives**

Create `src/quant_research/schemas/common.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    BLOCKER = "blocker"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class ValidationIssue:
    field: str
    severity: Severity
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"field": self.field, "severity": self.severity.value, "message": self.message}


@dataclass(frozen=True)
class ValidationResult:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.issues

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == Severity.BLOCKER for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "has_blockers": self.has_blockers,
            "issues": [issue.to_dict() for issue in self.issues],
        }


def blocker(field_name: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field_name, severity=Severity.BLOCKER, message=message)


def parse_iso_date(field_name: str, value: str | date | None, issues: list[ValidationIssue]) -> date | None:
    if isinstance(value, date):
        return value
    if not value:
        issues.append(blocker(field_name, f"{field_name} is required"))
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        issues.append(blocker(field_name, f"{field_name} must be an ISO date"))
        return None


def require_non_empty(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if value is None or value == "":
        issues.append(blocker(field_name, f"{field_name} is required"))


def require_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list"))
```

Create `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult

__all__ = [
    "Severity",
    "ValidationIssue",
    "ValidationResult",
]
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/schemas/__init__.py src/quant_research/schemas/common.py tests/test_schema_contracts.py
git commit -m "feat: add schema validation primitives"
```

## Task 2: Research Config Schema

**Files:**
- Modify: `src/quant_research/schemas/__init__.py`
- Create: `src/quant_research/schemas/research_config.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write the failing tests**

Append these tests inside `SchemaContractTests`:

```python
    def test_research_config_round_trips_and_validates(self):
        from quant_research.schemas import ResearchConfigSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "research_name": "Five day reversal",
            "hypothesis": "Recent losers mean revert over one week",
            "market": "cn_a",
            "universe": {"type": "index", "value": "000300.SH"},
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "frequency": "1d",
            "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
            "forward_returns": [1, 5, 20],
            "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
            "rebalance": {"frequency": "5d", "groups": 5},
            "neutralization": {"industry": True, "market_cap": False},
        }

        schema = ResearchConfigSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_research_config_blocks_missing_required_fields_and_bad_dates(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "",
                "research_name": "Broken",
                "hypothesis": "",
                "market": "cn_a",
                "universe": {"type": "index", "value": ""},
                "start_date": "2024-12-31",
                "end_date": "2024-01-01",
                "frequency": "1d",
                "factor": {"module": "", "function": "build_factor", "parameters": {}},
                "forward_returns": [],
                "costs": {"commission_bps": 0.0, "slippage_bps": 0.0},
                "rebalance": {"frequency": "5d", "groups": 5},
                "neutralization": {"industry": False, "market_cap": False},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("research_id", fields)
        self.assertIn("hypothesis", fields)
        self.assertIn("universe.value", fields)
        self.assertIn("factor.module", fields)
        self.assertIn("forward_returns", fields)
        self.assertIn("date_range", fields)
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_research_config_round_trips_and_validates -q
```

Expected: FAIL with `ImportError` for `ResearchConfigSchema`.

- [ ] **Step 3: Implement research config schema**

Create `src/quant_research/schemas/research_config.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date, require_list, require_non_empty


@dataclass(frozen=True)
class ResearchConfigSchema:
    schema_version: str
    research_id: str
    research_name: str
    hypothesis: str
    market: str
    universe: dict[str, Any]
    start_date: str
    end_date: str
    frequency: str
    factor: dict[str, Any]
    forward_returns: list[int]
    costs: dict[str, float]
    rebalance: dict[str, Any]
    neutralization: dict[str, bool]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ResearchConfigSchema":
        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            research_name=payload.get("research_name", ""),
            hypothesis=payload.get("hypothesis", ""),
            market=payload.get("market", ""),
            universe=dict(payload.get("universe") or {}),
            start_date=payload.get("start_date", ""),
            end_date=payload.get("end_date", ""),
            frequency=payload.get("frequency", ""),
            factor=dict(payload.get("factor") or {}),
            forward_returns=list(payload.get("forward_returns") or []),
            costs=dict(payload.get("costs") or {}),
            rebalance=dict(payload.get("rebalance") or {}),
            neutralization=dict(payload.get("neutralization") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "research_name": self.research_name,
            "hypothesis": self.hypothesis,
            "market": self.market,
            "universe": dict(self.universe),
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor": dict(self.factor),
            "forward_returns": list(self.forward_returns),
            "costs": dict(self.costs),
            "rebalance": dict(self.rebalance),
            "neutralization": dict(self.neutralization),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        require_non_empty("research_name", self.research_name, issues)
        require_non_empty("hypothesis", self.hypothesis, issues)
        require_non_empty("market", self.market, issues)
        require_non_empty("frequency", self.frequency, issues)
        require_non_empty("universe.type", self.universe.get("type"), issues)
        require_non_empty("universe.value", self.universe.get("value"), issues)
        require_non_empty("factor.module", self.factor.get("module"), issues)
        require_non_empty("factor.function", self.factor.get("function"), issues)
        require_list("forward_returns", self.forward_returns, issues)

        start = parse_iso_date("start_date", self.start_date, issues)
        end = parse_iso_date("end_date", self.end_date, issues)
        if start and end and start > end:
            issues.append(blocker("date_range", "start_date must be less than or equal to end_date"))

        if self.rebalance.get("groups", 1) < 1:
            issues.append(blocker("rebalance.groups", "rebalance.groups must be greater than zero"))

        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult
from quant_research.schemas.research_config import ResearchConfigSchema

__all__ = [
    "ResearchConfigSchema",
    "Severity",
    "ValidationIssue",
    "ValidationResult",
]
```

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/schemas/__init__.py src/quant_research/schemas/research_config.py tests/test_schema_contracts.py
git commit -m "feat: add research config schema"
```

## Task 3: Data Quality and Lookahead Schemas

**Files:**
- Modify: `src/quant_research/schemas/__init__.py`
- Create: `src/quant_research/schemas/data_quality.py`
- Create: `src/quant_research/schemas/lookahead.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write the failing tests**

Append these tests inside `SchemaContractTests`:

```python
    def test_data_quality_schema_validates_check_severity(self):
        from quant_research.schemas import DataQualitySchema

        schema = DataQualitySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "checks": [
                    {
                        "check_name": "missing_close",
                        "severity": "warning",
                        "passed": False,
                        "affected_dates": ["2024-01-02"],
                        "affected_assets": ["000001.SZ"],
                        "evidence": "close missing for one row",
                        "recommendation": "drop or refill row before formal research",
                    }
                ],
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(schema.to_dict()["checks"][0]["severity"], "warning")

    def test_lookahead_report_blocks_invalid_severity(self):
        from quant_research.schemas import LookaheadReportSchema

        schema = LookaheadReportSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "checks": [
                    {
                        "check_name": "future_return_leakage",
                        "severity": "critical",
                        "passed": False,
                        "affected_dates": ["2024-01-02"],
                        "affected_assets": ["000001.SZ"],
                        "evidence": "factor referenced future_return_5d",
                        "recommendation": "remove target return from factor inputs",
                    }
                ],
            }
        )

        result = schema.validate()
        self.assertTrue(result.has_blockers)
        self.assertEqual(result.issues[0].field, "checks[0].severity")
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_data_quality_schema_validates_check_severity -q
```

Expected: FAIL with `ImportError` for `DataQualitySchema`.

- [ ] **Step 3: Implement data quality schema**

Create `src/quant_research/schemas/data_quality.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult, blocker, require_non_empty


@dataclass(frozen=True)
class DataQualityCheck:
    check_name: str
    severity: str
    passed: bool
    affected_dates: list[str]
    affected_assets: list[str]
    evidence: str
    recommendation: str

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "DataQualityCheck":
        return cls(
            check_name=payload.get("check_name", ""),
            severity=payload.get("severity", ""),
            passed=bool(payload.get("passed", False)),
            affected_dates=list(payload.get("affected_dates") or []),
            affected_assets=list(payload.get("affected_assets") or []),
            evidence=payload.get("evidence", ""),
            recommendation=payload.get("recommendation", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_name": self.check_name,
            "severity": self.severity,
            "passed": self.passed,
            "affected_dates": list(self.affected_dates),
            "affected_assets": list(self.affected_assets),
            "evidence": self.evidence,
            "recommendation": self.recommendation,
        }


@dataclass(frozen=True)
class DataQualitySchema:
    schema_version: str
    research_id: str
    checks: list[DataQualityCheck]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "DataQualitySchema":
        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            checks=[DataQualityCheck.from_dict(item) for item in payload.get("checks", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "checks": [check.to_dict() for check in self.checks],
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        for index, check in enumerate(self.checks):
            require_non_empty(f"checks[{index}].check_name", check.check_name, issues)
            if check.severity not in {item.value for item in Severity}:
                issues.append(blocker(f"checks[{index}].severity", "severity must be blocker, warning, or info"))
            require_non_empty(f"checks[{index}].evidence", check.evidence, issues)
            require_non_empty(f"checks[{index}].recommendation", check.recommendation, issues)
        return ValidationResult(issues)
```

- [ ] **Step 4: Implement lookahead schema**

Create `src/quant_research/schemas/lookahead.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.data_quality import DataQualityCheck
from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult, blocker, require_non_empty


@dataclass(frozen=True)
class LookaheadCheck(DataQualityCheck):
    pass


@dataclass(frozen=True)
class LookaheadReportSchema:
    schema_version: str
    research_id: str
    checks: list[LookaheadCheck]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "LookaheadReportSchema":
        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            checks=[LookaheadCheck.from_dict(item) for item in payload.get("checks", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "checks": [check.to_dict() for check in self.checks],
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        for index, check in enumerate(self.checks):
            require_non_empty(f"checks[{index}].check_name", check.check_name, issues)
            if check.severity not in {item.value for item in Severity}:
                issues.append(blocker(f"checks[{index}].severity", "severity must be blocker, warning, or info"))
            require_non_empty(f"checks[{index}].evidence", check.evidence, issues)
            require_non_empty(f"checks[{index}].recommendation", check.recommendation, issues)
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py`:

```python
from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult
from quant_research.schemas.data_quality import DataQualityCheck, DataQualitySchema
from quant_research.schemas.lookahead import LookaheadCheck, LookaheadReportSchema
from quant_research.schemas.research_config import ResearchConfigSchema

__all__ = [
    "DataQualityCheck",
    "DataQualitySchema",
    "LookaheadCheck",
    "LookaheadReportSchema",
    "ResearchConfigSchema",
    "Severity",
    "ValidationIssue",
    "ValidationResult",
]
```

- [ ] **Step 5: Run tests to verify they pass**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/quant_research/schemas/__init__.py src/quant_research/schemas/data_quality.py src/quant_research/schemas/lookahead.py tests/test_schema_contracts.py
git commit -m "feat: add quality and lookahead schemas"
```

## Task 4: Factor Values Schema

**Files:**
- Modify: `src/quant_research/schemas/__init__.py`
- Create: `src/quant_research/schemas/factor_values.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write the failing tests**

Append these tests inside `SchemaContractTests`:

```python
    def test_factor_value_schema_requires_standard_matrix_fields(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "factor_name": "reversal_5d",
                        "factor_value": -0.0123,
                        "metadata": {"window": 5},
                    }
                ],
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(schema.to_dict()["rows"][0]["asset_id"], "000001.SZ")

    def test_factor_value_schema_blocks_bad_date_and_missing_asset(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "20240102",
                        "asset_id": "",
                        "factor_name": "reversal_5d",
                        "factor_value": 1.0,
                        "metadata": {},
                    }
                ],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("rows[0].date", fields)
        self.assertIn("rows[0].asset_id", fields)
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_factor_value_schema_requires_standard_matrix_fields -q
```

Expected: FAIL with `ImportError` for `FactorValueSchema`.

- [ ] **Step 3: Implement factor value schema**

Create `src/quant_research/schemas/factor_values.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, parse_iso_date, require_non_empty


@dataclass(frozen=True)
class FactorValueRow:
    date: str
    asset_id: str
    factor_name: str
    factor_value: float | int | None
    metadata: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "FactorValueRow":
        return cls(
            date=payload.get("date", ""),
            asset_id=payload.get("asset_id", ""),
            factor_name=payload.get("factor_name", ""),
            factor_value=payload.get("factor_value"),
            metadata=dict(payload.get("metadata") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "asset_id": self.asset_id,
            "factor_name": self.factor_name,
            "factor_value": self.factor_value,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class FactorValueSchema:
    schema_version: str
    research_id: str
    rows: list[FactorValueRow]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "FactorValueSchema":
        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            rows=[FactorValueRow.from_dict(item) for item in payload.get("rows", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "rows": [row.to_dict() for row in self.rows],
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        if not self.rows:
            from quant_research.schemas.common import blocker

            issues.append(blocker("rows", "rows must be a non-empty list"))
        for index, row in enumerate(self.rows):
            parse_iso_date(f"rows[{index}].date", row.date, issues)
            require_non_empty(f"rows[{index}].asset_id", row.asset_id, issues)
            require_non_empty(f"rows[{index}].factor_name", row.factor_name, issues)
            if row.factor_value is None:
                from quant_research.schemas.common import blocker

                issues.append(blocker(f"rows[{index}].factor_value", "factor_value is required"))
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py` to export `FactorValueRow` and `FactorValueSchema`.

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/schemas/__init__.py src/quant_research/schemas/factor_values.py tests/test_schema_contracts.py
git commit -m "feat: add factor value schema"
```

## Task 5: Report Manifest Schema

**Files:**
- Modify: `src/quant_research/schemas/__init__.py`
- Create: `src/quant_research/schemas/report_manifest.py`
- Modify: `tests/test_schema_contracts.py`

- [ ] **Step 1: Write the failing tests**

Append these tests inside `SchemaContractTests`:

```python
    def test_report_manifest_links_research_artifacts(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                },
                "summary": {"recommendation": "candidate"},
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(schema.to_dict()["artifact_paths"]["lookahead_report"], "artifacts/research-001/lookahead_report.json")

    def test_report_manifest_blocks_missing_required_paths(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "",
                "config_path": "",
                "artifact_paths": {},
                "summary": {},
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("markdown_path", fields)
        self.assertIn("config_path", fields)
        self.assertIn("artifact_paths.data_quality", fields)
        self.assertIn("artifact_paths.factor_values", fields)
        self.assertIn("artifact_paths.lookahead_report", fields)
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py::SchemaContractTests::test_report_manifest_links_research_artifacts -q
```

Expected: FAIL with `ImportError` for `ReportManifestSchema`.

- [ ] **Step 3: Implement report manifest schema**

Create `src/quant_research/schemas/report_manifest.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, require_non_empty


REQUIRED_ARTIFACT_KEYS = ("data_quality", "factor_values", "lookahead_report")


@dataclass(frozen=True)
class ReportManifestSchema:
    schema_version: str
    research_id: str
    markdown_path: str
    config_path: str
    artifact_paths: dict[str, str]
    summary: dict[str, Any]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ReportManifestSchema":
        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            markdown_path=payload.get("markdown_path", ""),
            config_path=payload.get("config_path", ""),
            artifact_paths=dict(payload.get("artifact_paths") or {}),
            summary=dict(payload.get("summary") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "markdown_path": self.markdown_path,
            "config_path": self.config_path,
            "artifact_paths": dict(self.artifact_paths),
            "summary": dict(self.summary),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        require_non_empty("markdown_path", self.markdown_path, issues)
        require_non_empty("config_path", self.config_path, issues)
        for key in REQUIRED_ARTIFACT_KEYS:
            require_non_empty(f"artifact_paths.{key}", self.artifact_paths.get(key), issues)
        return ValidationResult(issues)
```

Modify `src/quant_research/schemas/__init__.py` to export `ReportManifestSchema`.

- [ ] **Step 4: Run tests to verify they pass**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_schema_contracts.py -q
```

Expected: PASS.

- [ ] **Step 5: Run the full test suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS with all existing tests plus schema contract tests.

- [ ] **Step 6: Commit**

```bash
git add src/quant_research/schemas/__init__.py src/quant_research/schemas/report_manifest.py tests/test_schema_contracts.py
git commit -m "feat: add report manifest schema"
```

## Task 6: Review Checkpoint

**Files:**
- Inspect: `src/quant_research/schemas/*.py`
- Inspect: `tests/test_schema_contracts.py`

- [ ] **Step 1: Capture review base and head**

Run:

```bash
BASE_SHA=$(git rev-parse HEAD~4)
HEAD_SHA=$(git rev-parse HEAD)
printf "BASE_SHA=%s\nHEAD_SHA=%s\n" "$BASE_SHA" "$HEAD_SHA"
```

Expected: prints the commit before Task 1 and the latest schema commit.

- [ ] **Step 2: Request code review**

Use the `superpowers:requesting-code-review` workflow with this context:

```text
DESCRIPTION: Added the first schema and artifact contract layer for the quant research agent.
PLAN_OR_REQUIREMENTS: docs/superpowers/specs/2026-06-26-schema-contracts-design.md and docs/superpowers/plans/2026-06-26-schema-contracts.md.
BASE_SHA: value printed by Step 1.
HEAD_SHA: value printed by Step 1.
```

- [ ] **Step 3: Fix Critical and Important review findings**

For every Critical or Important finding, add or update a failing test first, run it to confirm the failure, make the minimum code change, and rerun:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS.

- [ ] **Step 4: Commit review fixes if any**

If review required code changes, run:

```bash
git add src/quant_research/schemas tests/test_schema_contracts.py
git commit -m "fix: address schema contract review"
```

If there were no code changes, do not create an empty commit.

## Self-Review

- Spec coverage: The plan covers the design scope: shared primitives, research config, data quality, factor values, lookahead report, and report manifest.
- Placeholder scan: No unfinished markers, generic “handle edge cases” wording, or missing command placeholders remain.
- Type consistency: All schema classes expose `from_dict()`, `to_dict()`, and `validate()`. Validation returns `ValidationResult`. Structural errors use blocker severity.
