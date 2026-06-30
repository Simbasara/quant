# Real LookaheadGuard MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the stub audit stage with a real daily price-data lookahead gate that blocks obvious future-function leaks before backtest, statistics, report, or registry work.

**Architecture:** Add a focused `quant_research.audit` package containing `LookaheadGuard`, which consumes a frozen `ResearchConfigSchema`, a `FactorInputBundle`, and a `FactorValueSchema`, then emits a strict `LookaheadReportSchema`. Wire a real `AuditAgent` into `quant_research.agents` so the orchestrator reads `factor_input.json` and `factor_values.json`, validates audit checks, writes `lookahead_report.json`, and stops on failed blocker checks.

**Tech Stack:** Python 3.14, standard-library `dataclasses` and `datetime`, existing `pytest`, existing schema classes in `quant_research.schemas`, existing factor contracts in `quant_research.factors`.

---

## File Structure

- Create: `src/quant_research/audit/__init__.py`
  - Exports `LookaheadGuard`.
- Create: `src/quant_research/audit/lookahead_guard.py`
  - Implements the daily price-data lookahead checks and converts every check into `LookaheadCheck` rows.
- Create: `src/quant_research/agents/audit.py`
  - Implements real `AuditAgent` artifact loading and `LookaheadGuard` execution.
- Modify: `src/quant_research/agents/__init__.py`
  - Exports real `AuditAgent` from `quant_research.agents.audit` while keeping other current stub agents.
- Modify: `src/quant_research/agents/stubs.py`
  - Makes stub `DataAgent` emit a minimal `factor_input` artifact so default orchestrator smoke tests can pass through the real audit gate.
- Create: `tests/test_lookahead_guard.py`
  - Unit tests for all Stage 2 checks.
- Create: `tests/test_audit_agent.py`
  - Agent-level tests for artifact reading, blocker conversion, and forced blocker compatibility.
- Modify: `tests/test_stub_agents.py`
  - Updates stub-agent expectations now that public `AuditAgent` is real.
- Modify: `tests/test_research_orchestrator.py`
  - Adds a regression test proving audit blockers stop before backtest with a persisted `lookahead_report`.
- Modify: `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md`
  - Marks Stage 2 complete after implementation and records verification results.

## Task 1: Core LookaheadGuard

**Files:**
- Create: `src/quant_research/audit/__init__.py`
- Create: `src/quant_research/audit/lookahead_guard.py`
- Create: `tests/test_lookahead_guard.py`

- [ ] **Step 1: Write failing LookaheadGuard tests**

Create `tests/test_lookahead_guard.py`:

```python
from __future__ import annotations

from quant_research.audit import LookaheadGuard
from quant_research.factors import FactorInputBundle
from quant_research.schemas import FactorValueSchema, ResearchConfigSchema


def _config(**overrides):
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
        "factor": {
            "module": "tests.fixtures.sample_factors",
            "function": "close_to_open_return",
            "parameters": {},
        },
        "forward_returns": [1, 5, 20],
        "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
        "rebalance": {"frequency": "5d", "groups": 5},
        "neutralization": {"industry": True, "market_cap": False},
    }
    payload.update(overrides)
    return ResearchConfigSchema.from_dict(payload)


def _factor_values(rows):
    return FactorValueSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "rows": rows,
        }
    )


def _check(report, check_name):
    matches = [check for check in report.checks if check.check_name == check_name]
    assert len(matches) == 1
    return matches[0]


def test_lookahead_guard_passes_clean_daily_price_inputs_with_membership_warning():
    factor_input = FactorInputBundle(
        research_id="research-001",
        source="postgres.fact_stock_daily",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            },
            {
                "date": "2024-01-02",
                "asset_id": "000002.SZ",
                "open": 20.0,
                "close": 19.0,
                "as_of_date": "2024-01-02",
            },
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            },
            {
                "date": "2024-01-02",
                "asset_id": "000002.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": -0.05,
                "metadata": {},
            },
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)

    assert report.validate().passed
    assert report.research_id == "research-001"
    assert _check(report, "input_as_of_date_present").passed is True
    assert _check(report, "input_as_of_date_not_future").passed is True
    assert _check(report, "reserved_leakage_fields_absent").passed is True
    assert _check(report, "factor_output_dates_in_window").passed is True
    assert _check(report, "factor_output_assets_in_input").passed is True
    membership = _check(report, "historical_membership_reconstruction")
    assert membership.severity == "warning"
    assert membership.passed is True
    assert "current index membership" in membership.evidence


def test_lookahead_guard_blocks_missing_as_of_date():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_present")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2024-01-02"]
    assert check.affected_assets == ["000001.SZ"]
    assert "missing as_of_date" in check.evidence


def test_lookahead_guard_blocks_future_as_of_date():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-03",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "input_as_of_date_not_future")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2024-01-02"]
    assert check.affected_assets == ["000001.SZ"]
    assert "as_of_date after factor date" in check.evidence


def test_lookahead_guard_blocks_reserved_leakage_fields():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
                "forward_return": 0.2,
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "reserved_leakage_fields_absent")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_assets == ["000001.SZ"]
    assert "forward_return" in check.evidence


def test_lookahead_guard_blocks_factor_output_outside_config_window():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2025-01-02",
                "asset_id": "000001.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "factor_output_dates_in_window")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_dates == ["2025-01-02"]
    assert "outside configured research window" in check.evidence


def test_lookahead_guard_blocks_factor_output_assets_not_in_input():
    factor_input = FactorInputBundle(
        research_id="research-001",
        rows=[
            {
                "date": "2024-01-02",
                "asset_id": "000001.SZ",
                "open": 10.0,
                "close": 11.0,
                "as_of_date": "2024-01-02",
            }
        ],
    )
    factor_values = _factor_values(
        [
            {
                "date": "2024-01-02",
                "asset_id": "000999.SZ",
                "factor_name": "close_to_open_return",
                "factor_value": 0.1,
                "metadata": {},
            }
        ]
    )

    report = LookaheadGuard().run(_config(), factor_input, factor_values)
    check = _check(report, "factor_output_assets_in_input")

    assert check.severity == "blocker"
    assert check.passed is False
    assert check.affected_assets == ["000999.SZ"]
    assert "missing from factor input" in check.evidence
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_lookahead_guard.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'quant_research.audit'`.

- [ ] **Step 3: Implement audit package export**

Create `src/quant_research/audit/__init__.py`:

```python
from quant_research.audit.lookahead_guard import LookaheadGuard

__all__ = ["LookaheadGuard"]
```

- [ ] **Step 4: Implement LookaheadGuard**

Create `src/quant_research/audit/lookahead_guard.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping

from quant_research.factors import FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.schemas import FactorValueSchema, LookaheadCheck, LookaheadReportSchema, ResearchConfigSchema

SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class _Finding:
    date_value: str
    asset_id: str
    detail: str


class LookaheadGuard:
    def run(
        self,
        config: ResearchConfigSchema,
        factor_input: FactorInputBundle,
        factor_values: FactorValueSchema,
    ) -> LookaheadReportSchema:
        checks = [
            self._as_of_date_present_check(factor_input),
            self._as_of_date_not_future_check(factor_input),
            self._reserved_fields_check(factor_input),
            self._factor_output_dates_check(config, factor_values),
            self._factor_output_assets_check(factor_input, factor_values),
            self._membership_reconstruction_check(config),
        ]
        return LookaheadReportSchema(
            schema_version=SCHEMA_VERSION,
            research_id=config.research_id,
            checks=checks,
        )

    def _as_of_date_present_check(self, factor_input: FactorInputBundle) -> LookaheadCheck:
        findings = []
        for row in factor_input.rows_as_dicts():
            if _missing_string(row.get("as_of_date")):
                findings.append(_finding(row, "missing as_of_date"))
            elif _parse_iso_date(row.get("as_of_date")) is None:
                findings.append(_finding(row, "invalid as_of_date"))

        if findings:
            return _blocker_check(
                "input_as_of_date_present",
                findings,
                "Every factor input row must include a valid ISO as_of_date.",
            )
        return _passed_check(
            "input_as_of_date_present",
            "All factor input rows include valid as_of_date values.",
            "Continue to availability-date ordering checks.",
        )

    def _as_of_date_not_future_check(self, factor_input: FactorInputBundle) -> LookaheadCheck:
        findings = []
        for row in factor_input.rows_as_dicts():
            row_date = _parse_iso_date(row.get("date"))
            as_of_date = _parse_iso_date(row.get("as_of_date"))
            if row_date is None or as_of_date is None:
                continue
            if as_of_date > row_date:
                findings.append(_finding(row, "as_of_date after factor date"))

        if findings:
            return _blocker_check(
                "input_as_of_date_not_future",
                findings,
                "Input data cannot become available after the factor date.",
            )
        return _passed_check(
            "input_as_of_date_not_future",
            "All input rows have as_of_date less than or equal to the factor date.",
            "Keep using as_of_date for every future data source.",
        )

    def _reserved_fields_check(self, factor_input: FactorInputBundle) -> LookaheadCheck:
        findings = []
        for row in factor_input.rows_as_dicts():
            leaked_fields = sorted(RESERVED_LEAKAGE_FIELDS.intersection(row.keys()))
            if leaked_fields:
                fields = ", ".join(leaked_fields)
                findings.append(_finding(row, f"reserved leakage fields present: {fields}"))

        if findings:
            return _blocker_check(
                "reserved_leakage_fields_absent",
                findings,
                "Remove target, label, next-price, and forward-return fields from factor inputs.",
            )
        return _passed_check(
            "reserved_leakage_fields_absent",
            "No reserved leakage fields are present in factor inputs.",
            "Keep target-return construction inside the backtest stage.",
        )

    def _factor_output_dates_check(
        self,
        config: ResearchConfigSchema,
        factor_values: FactorValueSchema,
    ) -> LookaheadCheck:
        start_date = _parse_iso_date(config.start_date)
        end_date = _parse_iso_date(config.end_date)
        findings = []

        for row in factor_values.to_dict()["rows"]:
            factor_date = _parse_iso_date(row.get("date") if isinstance(row, Mapping) else None)
            if factor_date is None or start_date is None or end_date is None:
                findings.append(_finding_from_factor_row(row, "invalid factor output date"))
                continue
            if factor_date < start_date or factor_date > end_date:
                findings.append(_finding_from_factor_row(row, "factor output date outside configured research window"))

        if findings:
            return _blocker_check(
                "factor_output_dates_in_window",
                findings,
                "Restrict factor output rows to the frozen research date range.",
            )
        return _passed_check(
            "factor_output_dates_in_window",
            "All factor output dates fall within the configured research window.",
            "Use config.start_date and config.end_date as hard output bounds.",
        )

    def _factor_output_assets_check(
        self,
        factor_input: FactorInputBundle,
        factor_values: FactorValueSchema,
    ) -> LookaheadCheck:
        input_assets = {
            str(row["asset_id"])
            for row in factor_input.rows_as_dicts()
            if isinstance(row.get("asset_id"), str) and row.get("asset_id")
        }
        findings = []

        for row in factor_values.to_dict()["rows"]:
            if not isinstance(row, Mapping):
                findings.append(_Finding("", "", "invalid factor output row"))
                continue
            asset_id = row.get("asset_id")
            if not isinstance(asset_id, str) or asset_id == "":
                findings.append(_finding_from_factor_row(row, "invalid factor output asset_id"))
                continue
            if asset_id not in input_assets:
                findings.append(_finding_from_factor_row(row, "factor output asset missing from factor input"))

        if findings:
            return _blocker_check(
                "factor_output_assets_in_input",
                findings,
                "Only emit factor values for assets present in the audited factor input artifact.",
            )
        return _passed_check(
            "factor_output_assets_in_input",
            "All factor output assets exist in factor input rows.",
            "Keep factor generation aligned to the resolved universe artifact.",
        )

    def _membership_reconstruction_check(self, config: ResearchConfigSchema) -> LookaheadCheck:
        universe_type = config.universe.get("type")
        if universe_type == "index":
            return LookaheadCheck.from_dict(
                {
                    "check_name": "historical_membership_reconstruction",
                    "severity": "warning",
                    "passed": True,
                    "affected_dates": [],
                    "affected_assets": [],
                    "evidence": "uses current index membership at or before end_date; historical constituent reconstruction is not implemented",
                    "recommendation": "Treat index-universe results as first-slice research only until historical membership reconstruction is implemented.",
                }
            )
        return _passed_check(
            "historical_membership_reconstruction",
            "Universe is not an index universe requiring constituent reconstruction in this check.",
            "No index-membership warning is required for this universe type.",
        )


def _missing_string(value: object) -> bool:
    return not isinstance(value, str) or value == ""


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str) or value == "":
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _finding(row: Mapping[str, Any], detail: str) -> _Finding:
    raw_date = row.get("date")
    raw_asset = row.get("asset_id")
    return _Finding(
        date_value=raw_date if isinstance(raw_date, str) else "",
        asset_id=raw_asset if isinstance(raw_asset, str) else "",
        detail=detail,
    )


def _finding_from_factor_row(row: object, detail: str) -> _Finding:
    if not isinstance(row, Mapping):
        return _Finding("", "", detail)
    return _finding(row, detail)


def _unique_non_empty(values: list[str]) -> list[str]:
    return sorted({value for value in values if value})


def _evidence(findings: list[_Finding]) -> str:
    examples = [
        f"{finding.date_value or '<missing-date>'}/{finding.asset_id or '<missing-asset>'}: {finding.detail}"
        for finding in findings[:5]
    ]
    suffix = "" if len(findings) <= 5 else f"; additional_count={len(findings) - 5}"
    return "; ".join(examples) + suffix


def _blocker_check(check_name: str, findings: list[_Finding], recommendation: str) -> LookaheadCheck:
    return LookaheadCheck.from_dict(
        {
            "check_name": check_name,
            "severity": "blocker",
            "passed": False,
            "affected_dates": _unique_non_empty([finding.date_value for finding in findings]),
            "affected_assets": _unique_non_empty([finding.asset_id for finding in findings]),
            "evidence": _evidence(findings),
            "recommendation": recommendation,
        }
    )


def _passed_check(check_name: str, evidence: str, recommendation: str) -> LookaheadCheck:
    return LookaheadCheck.from_dict(
        {
            "check_name": check_name,
            "severity": "info",
            "passed": True,
            "affected_dates": [],
            "affected_assets": [],
            "evidence": evidence,
            "recommendation": recommendation,
        }
    )
```

- [ ] **Step 5: Run LookaheadGuard tests to verify they pass**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_lookahead_guard.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit core guard**

```bash
git add src/quant_research/audit/__init__.py src/quant_research/audit/lookahead_guard.py tests/test_lookahead_guard.py
git commit -m "feat: add daily lookahead guard"
```

## Task 2: Real AuditAgent Wiring

**Files:**
- Create: `src/quant_research/agents/audit.py`
- Modify: `src/quant_research/agents/__init__.py`
- Modify: `src/quant_research/agents/stubs.py`
- Create: `tests/test_audit_agent.py`
- Modify: `tests/test_stub_agents.py`

- [ ] **Step 1: Write failing AuditAgent tests**

Create `tests/test_audit_agent.py`:

```python
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import AuditAgent
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentStatus
from quant_research.schemas import FactorValueSchema, LookaheadReportSchema
from tests.test_orchestration_protocols import valid_config


def _write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


def _factor_values():
    return FactorValueSchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": "research-001",
            "rows": [
                {
                    "date": "2024-01-02",
                    "asset_id": "000001.SZ",
                    "factor_name": "close_to_open_return",
                    "factor_value": 0.1,
                    "metadata": {},
                }
            ],
        }
    )


def test_audit_agent_reads_artifacts_and_emits_real_report():
    with TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        factor_input_path = root / "research-001" / "factor_input.json"
        factor_values_path = root / "research-001" / "factor_values.json"
        _write_json(
            factor_input_path,
            FactorInputBundle(
                research_id="research-001",
                rows=[
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "open": 10.0,
                        "close": 11.0,
                        "as_of_date": "2024-01-02",
                    }
                ],
            ).to_dict(),
        )
        _write_json(factor_values_path, _factor_values().to_dict())
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=root,
            metadata={
                "artifact_paths": {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(factor_values_path),
                }
            },
        )

        result = AuditAgent().run(context)
        report = result.artifacts["lookahead_report"]

        assert result.status == AgentStatus.PASSED
        assert isinstance(report, LookaheadReportSchema)
        assert report.validate().passed
        assert any(check.check_name == "input_as_of_date_present" for check in report.checks)


def test_audit_agent_blocks_missing_factor_input_path():
    with TemporaryDirectory() as tmpdir:
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path(tmpdir),
            metadata={"artifact_paths": {"factor_values": "missing.json"}},
        )

        result = AuditAgent().run(context)

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_input"
        assert "missing factor_input artifact path" in result.issues[0].message


def test_audit_agent_blocks_unreadable_factor_values_path():
    with TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        factor_input_path = root / "research-001" / "factor_input.json"
        _write_json(
            factor_input_path,
            FactorInputBundle(
                research_id="research-001",
                rows=[
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "as_of_date": "2024-01-02",
                    }
                ],
            ).to_dict(),
        )
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=root,
            metadata={
                "artifact_paths": {
                    "factor_input": str(factor_input_path),
                    "factor_values": str(root / "research-001" / "missing_factor_values.json"),
                }
            },
        )

        result = AuditAgent().run(context)

        assert result.status == AgentStatus.BLOCKED
        assert result.issues[0].field == "audit.factor_values"
        assert "failed to read factor_values artifact" in result.issues[0].message


def test_audit_agent_force_blocker_remains_available_for_gate_tests():
    with TemporaryDirectory() as tmpdir:
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path(tmpdir),
        )

        result = AuditAgent(force_blocker=True).run(context)
        report = result.artifacts["lookahead_report"]

        assert result.status == AgentStatus.PASSED
        assert report.validate().passed
        assert report.checks[0].check_name == "forced_lookahead_blocker"
        assert report.checks[0].severity == "blocker"
        assert report.checks[0].passed is False
```

- [ ] **Step 2: Run AuditAgent tests to verify they fail**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_audit_agent.py -q
```

Expected: FAIL because public `AuditAgent` is still the stub and does not read artifacts.

- [ ] **Step 3: Implement real AuditAgent**

Create `src/quant_research/agents/audit.py`:

```python
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from quant_research.audit import LookaheadGuard
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import FactorValueSchema, LookaheadReportSchema, Severity, ValidationIssue

SCHEMA_VERSION = "1.0"


class AuditAgent(BaseAgent):
    name = "audit"

    def __init__(self, force_blocker: bool = False, guard: LookaheadGuard | None = None) -> None:
        self.force_blocker = force_blocker
        self.guard = guard or LookaheadGuard()

    def run(self, context: AgentContext) -> AgentResult:
        if self.force_blocker:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={"lookahead_report": _forced_blocker_report(context.research_id, context.config.start_date)},
            )

        factor_input_payload, input_issue = _read_artifact_payload(context, "factor_input")
        if input_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(input_issue,))

        factor_values_payload, values_issue = _read_artifact_payload(context, "factor_values")
        if values_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(values_issue,))

        factor_values = FactorValueSchema.from_dict(factor_values_payload)
        validation = factor_values.validate()
        if validation.has_blockers:
            issue = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    _blocker(
                        f"audit.factor_values.{issue.field}",
                        issue.message,
                    ),
                ),
            )

        report = self.guard.run(
            context.config,
            FactorInputBundle.from_dict(factor_input_payload),
            factor_values,
        )
        validation = report.validate()
        if validation.has_blockers:
            issue = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker(f"lookahead_report.{issue.field}", issue.message),),
            )

        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"lookahead_report": report})


def _read_artifact_payload(context: AgentContext, artifact_name: str) -> tuple[dict[str, Any], ValidationIssue | None]:
    artifact_paths = context.metadata.get("artifact_paths", {})
    path_value = artifact_paths.get(artifact_name) if isinstance(artifact_paths, Mapping) else None
    if not isinstance(path_value, str) or path_value == "":
        return {}, _blocker(
            f"audit.{artifact_name}",
            f"missing {artifact_name} artifact path in context.metadata['artifact_paths']",
        )

    try:
        payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    except Exception as error:
        return {}, _blocker(
            f"audit.{artifact_name}",
            f"failed to read {artifact_name} artifact: {error.__class__.__name__}: {error}",
        )

    if not isinstance(payload, dict):
        return {}, _blocker(
            f"audit.{artifact_name}",
            f"{artifact_name} artifact payload must be a JSON object, got {type(payload).__name__}",
        )
    return payload, None


def _forced_blocker_report(research_id: str, start_date: str) -> LookaheadReportSchema:
    return LookaheadReportSchema.from_dict(
        {
            "schema_version": SCHEMA_VERSION,
            "research_id": research_id,
            "checks": [
                {
                    "check_name": "forced_lookahead_blocker",
                    "severity": "blocker",
                    "passed": False,
                    "affected_dates": [start_date],
                    "affected_assets": ["STUB_ASSET"],
                    "evidence": "forced blocker for orchestration gate tests",
                    "recommendation": "Use force_blocker only in tests.",
                }
            ],
        }
    )


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
```

- [ ] **Step 4: Export real AuditAgent**

Modify `src/quant_research/agents/__init__.py` to:

```python
from quant_research.agents.audit import AuditAgent
from quant_research.agents.postgres_data import PostgresDataAgent
from quant_research.agents.stubs import BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent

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

- [ ] **Step 5: Make stub DataAgent emit factor_input**

Modify the imports at the top of `src/quant_research/agents/stubs.py` to:

```python
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import DataQualitySchema, FactorValueSchema, LookaheadReportSchema, ReportManifestSchema
```

Modify `DataAgent.run()` in `src/quant_research/agents/stubs.py` to return both `data_quality` and `factor_input`:

```python
    def run(self, context: AgentContext) -> AgentResult:
        artifact = DataQualitySchema.from_dict(
            {
                "schema_version": SCHEMA_VERSION,
                "research_id": context.research_id,
                "checks": [
                    {
                        "check_name": "stub_data_quality",
                        "severity": "info",
                        "passed": True,
                        "affected_dates": [],
                        "affected_assets": [],
                        "evidence": "stub=True; not_for_research_use",
                        "recommendation": "Replace DataAgent with Tushare-backed data validation before research use.",
                    }
                ],
            }
        )
        factor_input = FactorInputBundle(
            rows=[
                {
                    "date": str(context.config.start_date),
                    "asset_id": "STUB_ASSET",
                    "open": 1.0,
                    "close": 1.0,
                    "as_of_date": str(context.config.start_date),
                }
            ],
            source="stub",
            field_availability={"date": "as_of_date", "asset_id": "as_of_date", "open": "as_of_date", "close": "as_of_date"},
            research_id=context.research_id,
            metadata={"stub": True, "note": NOT_FOR_RESEARCH_USE},
        )
        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={"data_quality": artifact, "factor_input": factor_input.to_dict()},
        )
```

- [ ] **Step 6: Update stub-agent tests**

Modify `tests/test_stub_agents.py` to import the stub `AuditAgent` directly for the stub-only test and add the public real audit to separate coverage:

```python
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.agents import BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent
from quant_research.agents.audit import AuditAgent
from quant_research.agents.stubs import AuditAgent as StubAuditAgent
from quant_research.orchestration.protocols import AgentContext, AgentStatus
from quant_research.schemas import DataQualitySchema, FactorValueSchema, LookaheadReportSchema, ReportManifestSchema
from tests.test_orchestration_protocols import valid_config
```

In `test_stub_agents_emit_expected_artifacts`, replace the `cases` tuple with:

```python
            cases = (
                (DataAgent(), "data_quality", DataQualitySchema),
                (FactorAgent(), "factor_values", FactorValueSchema),
                (StubAuditAgent(), "lookahead_report", LookaheadReportSchema),
                (BacktestAgent(), "backtest_result", dict),
                (StatAgent(), "stat_test_result", dict),
                (ReportAgent(), "report_manifest", ReportManifestSchema),
            )
```

After the `for` loop in `test_stub_agents_emit_expected_artifacts`, add:

```python
            data_result = DataAgent().run(context)
            self.assertIn("factor_input", data_result.artifacts)
            self.assertEqual(data_result.artifacts["factor_input"]["rows"][0]["asset_id"], "STUB_ASSET")
```

In `test_audit_agent_can_force_blocker_for_gate_tests`, keep using the public `AuditAgent(force_blocker=True)`.

- [ ] **Step 7: Run AuditAgent and stub-agent tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_audit_agent.py tests/test_stub_agents.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit agent wiring**

```bash
git add src/quant_research/agents/audit.py src/quant_research/agents/__init__.py src/quant_research/agents/stubs.py tests/test_audit_agent.py tests/test_stub_agents.py
git commit -m "feat: wire real audit agent"
```

## Task 3: Orchestrator Gate Regression

**Files:**
- Modify: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Write failing orchestrator regression test**

Append this test to `tests/test_research_orchestrator.py`:

```python
def test_real_audit_blocker_stops_before_backtest_and_writes_report():
    class FutureAsOfDataAgent(BaseAgent):
        name = "data"

        def run(self, context):
            quality = DataQualitySchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "checks": [
                        {
                            "check_name": "daily_rows_present",
                            "severity": "info",
                            "passed": True,
                            "affected_dates": [],
                            "affected_assets": [],
                            "evidence": "row_count=1",
                            "recommendation": "continue",
                        }
                    ],
                }
            )
            return AgentResult(
                stage=self.name,
                status=AgentStatus.PASSED,
                artifacts={
                    "data_quality": quality,
                    "factor_input": {
                        "schema_version": "1.0",
                        "research_id": context.research_id,
                        "rows": [
                            {
                                "date": "2024-01-02",
                                "asset_id": "000001.SZ",
                                "open": 10.0,
                                "close": 11.0,
                                "as_of_date": "2024-01-03",
                            }
                        ],
                        "source": "unit-test",
                        "field_availability": {"close": "as_of_date"},
                        "metadata": {},
                    },
                },
            )

    class CleanFactorAgent(BaseAgent):
        name = "factor"

        def run(self, context):
            artifact = FactorValueSchema.from_dict(
                {
                    "schema_version": "1.0",
                    "research_id": context.research_id,
                    "rows": [
                        {
                            "date": "2024-01-02",
                            "asset_id": "000001.SZ",
                            "factor_name": "close_to_open_return",
                            "factor_value": 0.1,
                            "metadata": {},
                        }
                    ],
                }
            )
            return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})

    with TemporaryDirectory() as tmpdir:
        result = ResearchOrchestrator(
            tmpdir,
            data_agent=FutureAsOfDataAgent(),
            factor_agent=CleanFactorAgent(),
        ).run(valid_config())

        assert result.status == RunStatus.BLOCKED
        assert result.blocked_stage == "audit"
        assert "lookahead_report" in result.artifact_paths
        assert "backtest" not in result.completed_stages
        assert "backtest_result" not in result.artifact_paths

        report = json.loads(Path(result.artifact_paths["lookahead_report"]).read_text())
        checks = {check["check_name"]: check for check in report["checks"]}
        assert checks["input_as_of_date_not_future"]["passed"] is False
        assert checks["input_as_of_date_not_future"]["severity"] == "blocker"
```

- [ ] **Step 2: Run the new orchestrator test**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py::test_real_audit_blocker_stops_before_backtest_and_writes_report -q
```

Expected: PASS after Task 2 because the real public `AuditAgent` is now used by default.

- [ ] **Step 3: Update default orchestrator expected artifacts**

In `tests/test_research_orchestrator.py`, update `test_successful_run_writes_expected_artifacts` expected artifact set to include `factor_input`:

```python
        assert set(result.artifact_paths) == {
            "research_config",
            "data_quality",
            "factor_input",
            "factor_values",
            "lookahead_report",
            "backtest_result",
            "stat_test_result",
            "report_manifest",
            "run_state",
        }
```

- [ ] **Step 4: Run orchestrator tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit orchestrator regression**

```bash
git add tests/test_research_orchestrator.py
git commit -m "test: cover real audit gate in orchestrator"
```

## Task 4: Verification and Roadmap Update

**Files:**
- Modify: `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md`

- [ ] **Step 1: Run targeted tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_lookahead_guard.py tests/test_audit_agent.py tests/test_stub_agents.py tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 2: Run full test suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS. Record the exact pass count for the roadmap update.

- [ ] **Step 3: Update Stage 2 status in roadmap**

In `docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md`, change:

```markdown
The next development task is Stage 2, the daily price-data `LookaheadGuard` MVP. A credible first real PG backtest should only be claimed after Stages 2 through 5 are complete and verified together.
```

to:

```markdown
Stage 2, the daily price-data `LookaheadGuard` MVP, is complete. The next development task is Stage 3, the real daily cross-sectional `BacktestAgent` MVP. A credible first real PG backtest should only be claimed after Stages 3 through 5 are complete and verified together.
```

Change:

```markdown
2. Real LookaheadGuard MVP
```

to:

```markdown
2. Real LookaheadGuard MVP (completed 2026-06-30)
```

Under `## Stage 2: Real LookaheadGuard MVP`, add this line immediately after the heading:

```markdown
Status: completed on 2026-06-30. Verification: `<exact pytest summary from Step 2>`.
```

- [ ] **Step 4: Commit verification docs**

```bash
git add docs/superpowers/specs/2026-06-30-real-pg-backtest-roadmap.md
git commit -m "docs: mark lookahead guard stage complete"
```

## Self-Review

Spec coverage:

- Time availability check is covered by `input_as_of_date_present` and `input_as_of_date_not_future`.
- Announcement-date alignment for financial factors remains deferred because Stage 2 is scoped to daily price-data factors only.
- Rolling-window enforcement remains partially indirect in Stage 2 because Python factor functions do not yet declare window dependencies; this should be revisited when expression/config factor definitions are introduced.
- Target leakage check is covered by `reserved_leakage_fields_absent`.
- Historical membership leakage is emitted as a warning because historical index membership reconstruction is explicitly deferred.
- Orchestrator gating is covered by the new regression test that blocks before backtest.

Placeholder scan:

- This plan contains exact files, exact test cases, exact implementation snippets, commands, and expected outcomes.
- There are no deferred implementation markers inside the Stage 2 scope.

Type consistency:

- `LookaheadGuard.run(config, factor_input, factor_values)` is used consistently in tests and `AuditAgent`.
- Check names match across unit tests, agent output, and orchestrator regression.
- `AuditAgent(force_blocker=True)` remains compatible with the existing forced-blocker gate tests.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-06-30-real-lookahead-guard-mvp.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
