# Python Factor Agent MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a real local `PythonFactorAgent` that imports a configured Python factor function, executes it against deterministic structured rows, and emits a validated `FactorValueSchema`.

**Architecture:** Add a focused `quant_research.factors` package for execution contracts, function loading, sample fixtures, and the real agent. Keep the existing stub agents intact, and inject `PythonFactorAgent` into `ResearchOrchestrator` only in tests or callers that explicitly request it.

**Tech Stack:** Python standard library (`dataclasses`, `importlib`, `types.MappingProxyType`, `pathlib`), existing schema dataclasses, existing orchestration protocols, pytest/unittest test style.

---

## File Structure

- Create: `src/quant_research/factors/__init__.py`
  - Public exports for factor execution primitives and `PythonFactorAgent`.
- Create: `src/quant_research/factors/contracts.py`
  - `FactorExecutionContext`, `FactorInputBundle`, and `RESERVED_LEAKAGE_FIELDS`.
- Create: `src/quant_research/factors/loader.py`
  - `FactorFunctionLoader` and `FactorFunctionLoadResult`.
- Create: `src/quant_research/factors/python_agent.py`
  - `PythonFactorAgent`, reserved-field checks, callable execution, and schema conversion.
- Create: `tests/fixtures/sample_factors.py`
  - Importable local factor functions for success and failure tests.
- Create: `tests/fixtures/__init__.py`
  - Marks fixture package as importable.
- Create: `tests/test_factor_contracts.py`
  - Contract immutability and serialization tests.
- Create: `tests/test_factor_loader.py`
  - Loader success and blocker tests.
- Create: `tests/test_python_factor_agent.py`
  - Agent success and failure tests.
- Modify: `tests/test_research_orchestrator.py`
  - Add end-to-end test using `PythonFactorAgent`.

## Task 1: Factor Contracts

**Files:**
- Create: `src/quant_research/factors/__init__.py`
- Create: `src/quant_research/factors/contracts.py`
- Test: `tests/test_factor_contracts.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_factor_contracts.py`:

```python
from dataclasses import FrozenInstanceError

from quant_research.factors import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS


def test_factor_execution_context_is_serializable_and_frozen():
    context = FactorExecutionContext(
        research_id="research-001",
        start_date="2024-01-01",
        end_date="2024-12-31",
        frequency="1d",
        factor_name="close_to_open_return",
        module="tests.fixtures.sample_factors",
        function="close_to_open_return",
    )

    assert context.to_dict() == {
        "research_id": "research-001",
        "start_date": "2024-01-01",
        "end_date": "2024-12-31",
        "frequency": "1d",
        "factor_name": "close_to_open_return",
        "module": "tests.fixtures.sample_factors",
        "function": "close_to_open_return",
    }

    try:
        context.research_id = "changed"
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("FactorExecutionContext must be frozen")


def test_factor_input_bundle_copies_rows_and_metadata():
    source_rows = [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0}]
    source_availability = {"open": "2024-01-02", "close": "2024-01-02"}

    bundle = FactorInputBundle(rows=source_rows, source="unit-test", field_availability=source_availability)
    source_rows[0]["close"] = 99.0
    source_availability["close"] = "2099-01-01"

    assert bundle.rows == ({"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},)
    assert bundle.source == "unit-test"
    assert dict(bundle.field_availability) == {"open": "2024-01-02", "close": "2024-01-02"}


def test_reserved_leakage_fields_are_explicit():
    assert RESERVED_LEAKAGE_FIELDS == frozenset(
        {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
    )
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'quant_research.factors'`.

- [ ] **Step 3: Implement contracts**

Create `src/quant_research/factors/contracts.py`:

```python
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


RESERVED_LEAKAGE_FIELDS = frozenset(
    {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
)


@dataclass(frozen=True)
class FactorExecutionContext:
    research_id: str
    start_date: str
    end_date: str
    frequency: str
    factor_name: str
    module: str
    function: str

    def to_dict(self) -> dict[str, str]:
        return {
            "research_id": self.research_id,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor_name": self.factor_name,
            "module": self.module,
            "function": self.function,
        }


@dataclass(frozen=True)
class FactorInputBundle:
    rows: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    source: str = "injected"
    field_availability: Mapping[str, str] = field(default_factory=dict)

    def __init__(
        self,
        rows: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...] = (),
        source: str = "injected",
        field_availability: Mapping[str, str] | None = None,
    ) -> None:
        copied_rows = tuple(MappingProxyType(dict(row)) for row in rows)
        object.__setattr__(self, "rows", copied_rows)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "field_availability", MappingProxyType(dict(field_availability or {})))

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows]
```

Create `src/quant_research/factors/__init__.py`:

```python
from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS

__all__ = [
    "FactorExecutionContext",
    "FactorInputBundle",
    "RESERVED_LEAKAGE_FIELDS",
]
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/factors/__init__.py src/quant_research/factors/contracts.py tests/test_factor_contracts.py
git commit -m "feat: add factor execution contracts"
```

## Task 2: Factor Function Loader

**Files:**
- Modify: `src/quant_research/factors/__init__.py`
- Create: `src/quant_research/factors/loader.py`
- Test: `tests/test_factor_loader.py`
- Create: `tests/fixtures/__init__.py`
- Create: `tests/fixtures/sample_factors.py`

- [ ] **Step 1: Write the failing tests and minimal fixture module**

Create `tests/fixtures/__init__.py`:

```python
"""Importable test fixtures for local quant research tests."""
```

Create `tests/fixtures/sample_factors.py`:

```python
def close_to_open_return(*, rows, parameters, context):
    return []


NOT_CALLABLE = "not callable"
```

Create `tests/test_factor_loader.py`:

```python
from quant_research.factors import FactorFunctionLoader
from quant_research.schemas import Severity


def test_loader_imports_valid_callable():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "close_to_open_return")

    assert result.callable is not None
    assert result.issues == ()
    assert result.has_blockers is False


def test_loader_blocks_missing_module():
    result = FactorFunctionLoader().load("tests.fixtures.does_not_exist", "close_to_open_return")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.module"
    assert "tests.fixtures.does_not_exist" in result.issues[0].message


def test_loader_blocks_missing_function():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "does_not_exist")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].field == "factor.function"
    assert "does_not_exist" in result.issues[0].message


def test_loader_blocks_non_callable_attribute():
    result = FactorFunctionLoader().load("tests.fixtures.sample_factors", "NOT_CALLABLE")

    assert result.callable is None
    assert result.has_blockers
    assert result.issues[0].field == "factor.function"
    assert "not callable" in result.issues[0].message
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_loader.py -q
```

Expected: FAIL with `ImportError: cannot import name 'FactorFunctionLoader'`.

- [ ] **Step 3: Implement loader**

Create `src/quant_research/factors/loader.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, Callable

from quant_research.schemas import Severity, ValidationIssue


@dataclass(frozen=True)
class FactorFunctionLoadResult:
    callable: Callable[..., Any] | None = None
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == Severity.BLOCKER for issue in self.issues)


class FactorFunctionLoader:
    def load(self, module_name: object, function_name: object) -> FactorFunctionLoadResult:
        if not isinstance(module_name, str) or module_name == "":
            return FactorFunctionLoadResult(issues=(_blocker("factor.module", "factor.module must be a non-empty string"),))
        if not isinstance(function_name, str) or function_name == "":
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", "factor.function must be a non-empty string"),)
            )

        try:
            module = import_module(module_name)
        except Exception as error:
            return FactorFunctionLoadResult(
                issues=(
                    _blocker(
                        "factor.module",
                        f"failed to import factor module {module_name!r}: {error.__class__.__name__}: {error}",
                    ),
                )
            )

        try:
            function = getattr(module, function_name)
        except AttributeError:
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", f"factor function {function_name!r} was not found in {module_name!r}"),)
            )

        if not callable(function):
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", f"factor function {function_name!r} is not callable"),)
            )

        return FactorFunctionLoadResult(callable=function)


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
```

Modify `src/quant_research/factors/__init__.py`:

```python
from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.factors.loader import FactorFunctionLoader, FactorFunctionLoadResult

__all__ = [
    "FactorExecutionContext",
    "FactorFunctionLoader",
    "FactorFunctionLoadResult",
    "FactorInputBundle",
    "RESERVED_LEAKAGE_FIELDS",
]
```

- [ ] **Step 4: Run loader and contract tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py tests/test_factor_loader.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/factors/__init__.py src/quant_research/factors/loader.py tests/fixtures/__init__.py tests/fixtures/sample_factors.py tests/test_factor_loader.py
git commit -m "feat: add python factor function loader"
```

## Task 3: Sample Factor Fixtures

**Files:**
- Modify: `tests/fixtures/sample_factors.py`
- Test: `tests/test_python_factor_agent.py`

- [ ] **Step 1: Write direct fixture tests**

Create `tests/test_python_factor_agent.py` with fixture-level tests first:

```python
import pytest

from quant_research.factors import FactorExecutionContext
from tests.fixtures.sample_factors import bad_shape_factor, close_to_open_return, missing_field_factor


def factor_context() -> FactorExecutionContext:
    return FactorExecutionContext(
        research_id="research-001",
        start_date="2024-01-01",
        end_date="2024-12-31",
        frequency="1d",
        factor_name="close_to_open_return",
        module="tests.fixtures.sample_factors",
        function="close_to_open_return",
    )


def sample_rows():
    return [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-02", "asset_id": "000002.SZ", "open": 20.0, "close": 19.0},
    ]


def test_close_to_open_fixture_returns_factor_rows():
    rows = close_to_open_return(rows=sample_rows(), parameters={}, context=factor_context())

    assert rows == [
        {
            "date": "2024-01-02",
            "asset_id": "000001.SZ",
            "factor_name": "close_to_open_return",
            "factor_value": 0.1,
            "metadata": {
                "dependencies": ["open", "close"],
                "source": "python_factor_agent_fixture",
                "research_id": "research-001",
            },
        },
        {
            "date": "2024-01-02",
            "asset_id": "000002.SZ",
            "factor_name": "close_to_open_return",
            "factor_value": -0.05,
            "metadata": {
                "dependencies": ["open", "close"],
                "source": "python_factor_agent_fixture",
                "research_id": "research-001",
            },
        },
    ]


def test_missing_field_fixture_raises_key_error():
    with pytest.raises(KeyError, match="close"):
        missing_field_factor(rows=[{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0}], parameters={}, context=factor_context())


def test_bad_shape_fixture_returns_invalid_shape():
    assert bad_shape_factor(rows=sample_rows(), parameters={}, context=factor_context()) == {"invalid": "shape"}
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_python_factor_agent.py -q
```

Expected: FAIL with import errors for `bad_shape_factor` and `missing_field_factor`.

- [ ] **Step 3: Implement sample factor fixtures**

Replace `tests/fixtures/sample_factors.py` with:

```python
"""Local factor fixtures for PythonFactorAgent tests.

These functions are deterministic test fixtures and are not research-ready factors.
"""


def close_to_open_return(*, rows, parameters, context):
    del parameters
    factor_rows = []
    for row in rows:
        open_value = row["open"]
        close_value = row["close"]
        factor_rows.append(
            {
                "date": row["date"],
                "asset_id": row["asset_id"],
                "factor_name": context.factor_name,
                "factor_value": round(close_value / open_value - 1.0, 10),
                "metadata": {
                    "dependencies": ["open", "close"],
                    "source": "python_factor_agent_fixture",
                    "research_id": context.research_id,
                },
            }
        )
    return factor_rows


def missing_field_factor(*, rows, parameters, context):
    del parameters, context
    for row in rows:
        _ = row["close"]
    return []


def bad_shape_factor(*, rows, parameters, context):
    del rows, parameters, context
    return {"invalid": "shape"}


NOT_CALLABLE = "not callable"
```

- [ ] **Step 4: Run fixture tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_python_factor_agent.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/sample_factors.py tests/test_python_factor_agent.py
git commit -m "test: add sample python factor fixtures"
```

## Task 4: PythonFactorAgent

**Files:**
- Modify: `src/quant_research/factors/__init__.py`
- Create: `src/quant_research/factors/python_agent.py`
- Modify: `tests/test_python_factor_agent.py`

- [ ] **Step 1: Add failing agent tests**

Append these tests to `tests/test_python_factor_agent.py`:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.factors import FactorInputBundle, PythonFactorAgent
from quant_research.orchestration import AgentContext, AgentStatus
from quant_research.schemas import FactorValueSchema, Severity
from tests.test_research_orchestrator import valid_config


def agent_context(tmpdir, function="close_to_open_return"):
    config = valid_config()
    config = type(config).from_dict(
        {
            **config.to_dict(),
            "factor": {
                "module": "tests.fixtures.sample_factors",
                "function": function,
                "parameters": {},
            },
        }
    )
    return AgentContext(research_id="research-001", config=config, artifact_root=Path(tmpdir))


def test_python_factor_agent_emits_valid_factor_value_schema():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(agent_context(tmpdir))

    artifact = result.artifacts["factor_values"]
    assert result.status == AgentStatus.PASSED
    assert isinstance(artifact, FactorValueSchema)
    assert artifact.validate().passed
    assert [row.factor_value for row in artifact.rows] == [0.1, -0.05]


def test_python_factor_agent_blocks_reserved_leakage_fields():
    rows = [{"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0, "forward_return": 0.2}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].severity == Severity.BLOCKER
    assert result.issues[0].field == "factor.input.forward_return"


def test_python_factor_agent_blocks_invalid_return_shape():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, function="bad_shape_factor")
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.output"
    assert "list" in result.issues[0].message


def test_python_factor_agent_blocks_callable_exception():
    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=sample_rows())).run(
            agent_context(tmpdir, function="missing_field_factor")
        )

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field == "factor.execution"
    assert "KeyError" in result.issues[0].message


def test_python_factor_agent_blocks_schema_invalid_rows():
    rows = [{"date": "2024-01-02", "asset_id": "", "open": 10.0, "close": 11.0}]

    with TemporaryDirectory() as tmpdir:
        result = PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)).run(agent_context(tmpdir))

    assert result.status == AgentStatus.BLOCKED
    assert result.issues[0].field.startswith("factor_values.")
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_python_factor_agent.py -q
```

Expected: FAIL with `ImportError: cannot import name 'PythonFactorAgent'`.

- [ ] **Step 3: Implement PythonFactorAgent**

Create `src/quant_research/factors/python_agent.py`:

```python
from __future__ import annotations

from typing import Any

from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.factors.loader import FactorFunctionLoader
from quant_research.orchestration import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import FactorValueSchema, Severity, ValidationIssue


class PythonFactorAgent(BaseAgent):
    name = "factor"

    def __init__(self, input_bundle: FactorInputBundle | None = None, loader: FactorFunctionLoader | None = None) -> None:
        self.input_bundle = input_bundle or FactorInputBundle()
        self.loader = loader or FactorFunctionLoader()

    def run(self, context: AgentContext) -> AgentResult:
        module_name = context.config.factor.get("module")
        function_name = context.config.factor.get("function")
        factor_name = str(function_name) if isinstance(function_name, str) and function_name else "python_factor"
        execution_context = FactorExecutionContext(
            research_id=context.research_id,
            start_date=context.config.start_date,
            end_date=context.config.end_date,
            frequency=context.config.frequency,
            factor_name=factor_name,
            module=str(module_name) if isinstance(module_name, str) else "",
            function=str(function_name) if isinstance(function_name, str) else "",
        )

        load_result = self.loader.load(module_name, function_name)
        if load_result.has_blockers or load_result.callable is None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=load_result.issues)

        leakage_issue = self._reserved_field_issue()
        if leakage_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(leakage_issue,))

        try:
            output_rows = load_result.callable(
                rows=self.input_bundle.rows_as_dicts(),
                parameters=dict(context.config.factor.get("parameters", {})),
                context=execution_context,
            )
        except Exception as error:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    _blocker(
                        "factor.execution",
                        f"factor function raised {error.__class__.__name__}: {error}",
                    ),
                ),
            )

        if not isinstance(output_rows, list):
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
            )

        artifact = FactorValueSchema.from_dict(
            {"schema_version": "1.0", "research_id": context.research_id, "rows": output_rows}
        )
        validation = artifact.validate()
        if validation.has_blockers:
            first_issue = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    _blocker(
                        f"factor_values.{first_issue.field}",
                        first_issue.message,
                    ),
                ),
            )

        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})

    def _reserved_field_issue(self) -> ValidationIssue | None:
        for row_index, row in enumerate(self.input_bundle.rows):
            for field_name in sorted(RESERVED_LEAKAGE_FIELDS.intersection(row.keys())):
                return _blocker(
                    f"factor.input.{field_name}",
                    f"input row {row_index} contains reserved leakage field {field_name!r}",
                )
        return None


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
```

Modify `src/quant_research/factors/__init__.py`:

```python
from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.factors.loader import FactorFunctionLoader, FactorFunctionLoadResult
from quant_research.factors.python_agent import PythonFactorAgent

__all__ = [
    "FactorExecutionContext",
    "FactorFunctionLoader",
    "FactorFunctionLoadResult",
    "FactorInputBundle",
    "PythonFactorAgent",
    "RESERVED_LEAKAGE_FIELDS",
]
```

- [ ] **Step 4: Run factor tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_factor_contracts.py tests/test_factor_loader.py tests/test_python_factor_agent.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/factors/__init__.py src/quant_research/factors/python_agent.py tests/test_python_factor_agent.py
git commit -m "feat: add python factor agent"
```

## Task 5: Orchestrator Integration

**Files:**
- Modify: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Add failing end-to-end test**

Append this test to `tests/test_research_orchestrator.py`:

```python
def test_orchestrator_runs_with_python_factor_agent_and_writes_real_factor_values():
    from quant_research.factors import FactorInputBundle, PythonFactorAgent

    rows = [
        {"date": "2024-01-02", "asset_id": "000001.SZ", "open": 10.0, "close": 11.0},
        {"date": "2024-01-02", "asset_id": "000002.SZ", "open": 20.0, "close": 19.0},
    ]
    config = ResearchConfigSchema.from_dict(
        {
            **valid_config().to_dict(),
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
            factor_agent=PythonFactorAgent(input_bundle=FactorInputBundle(rows=rows)),
        ).run(config)

        factor_values = json.loads(Path(result.artifact_paths["factor_values"]).read_text())

    assert result.status == RunStatus.COMPLETED
    assert factor_values["rows"][0]["factor_name"] == "close_to_open_return"
    assert [row["factor_value"] for row in factor_values["rows"]] == [0.1, -0.05]
    assert factor_values["rows"][0]["metadata"]["source"] == "python_factor_agent_fixture"
```

- [ ] **Step 2: Run test to verify it passes or expose integration issues**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py::test_orchestrator_runs_with_python_factor_agent_and_writes_real_factor_values -q
```

Expected after Task 4: PASS. If it fails, fix only the integration mismatch between the orchestrator and `PythonFactorAgent`.

- [ ] **Step 3: Run orchestrator tests**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/test_research_orchestrator.py
git commit -m "test: cover python factor agent orchestration"
```

## Task 6: Final Review

**Files:**
- Review: `src/quant_research/factors/*.py`
- Review: `tests/test_factor_contracts.py`
- Review: `tests/test_factor_loader.py`
- Review: `tests/test_python_factor_agent.py`
- Review: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Run full test suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 2: Run focused review checks**

Run:

```bash
rg -n "Tushare|PostgreSQL|pandas|polars|vectorbt|parquet" src/quant_research/factors tests/test_factor_contracts.py tests/test_factor_loader.py tests/test_python_factor_agent.py tests/test_research_orchestrator.py
```

Expected: no scope-creep matches in `src/quant_research/factors`; fixture docstrings may mention test-only status.

- [ ] **Step 3: Inspect final diff**

Run:

```bash
git diff --stat HEAD~5..HEAD
git status --short
```

Expected: factor package, factor tests, fixture module, and orchestrator integration test are the only implementation changes; worktree is clean.

- [ ] **Step 4: Final review outcome**

Record final review findings in the response. If findings exist, fix them before reporting completion.
