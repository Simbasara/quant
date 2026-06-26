# Research Orchestrator Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local, testable orchestration skeleton that runs schema-validated research stages, writes artifacts, and stops on blocker gates.

**Architecture:** Add `quant_research.orchestration` for protocols, artifact storage, run state, and orchestration. Add `quant_research.agents` for deterministic stage agents that can be replaced by real implementations later.

**Tech Stack:** Python 3.14, standard library dataclasses/enums/pathlib/json/tempfile, existing schema package, existing pytest/unittest test style.

---

## File Structure

- Create: `src/quant_research/orchestration/__init__.py`
  - Public exports for orchestration primitives.
- Create: `src/quant_research/orchestration/protocols.py`
  - `AgentStatus`, `AgentContext`, `AgentResult`, and `BaseAgent`.
- Create: `src/quant_research/orchestration/artifacts.py`
  - `ArtifactStore` for deterministic local JSON artifact paths and atomic local writes.
- Create: `src/quant_research/orchestration/state.py`
  - `ResearchRunState` and `RunStatus`.
- Create: `src/quant_research/orchestration/orchestrator.py`
  - `ResearchOrchestrator` and default stage order.
- Create: `src/quant_research/agents/__init__.py`
  - Public exports for deterministic agents.
- Create: `src/quant_research/agents/stubs.py`
  - `DataAgent`, `FactorAgent`, `AuditAgent`, `BacktestAgent`, `StatAgent`, `ReportAgent`.
- Create: `tests/test_orchestration_protocols.py`
  - Protocol and state tests.
- Create: `tests/test_artifact_store.py`
  - Artifact store tests.
- Create: `tests/test_stub_agents.py`
  - Deterministic agent tests.
- Create: `tests/test_research_orchestrator.py`
  - Orchestrator and end-to-end tests.

## Task 1: Agent Protocols

**Files:**
- Create: `src/quant_research/orchestration/__init__.py`
- Create: `src/quant_research/orchestration/protocols.py`
- Test: `tests/test_orchestration_protocols.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_orchestration_protocols.py`:

```python
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quant_research.schemas import ResearchConfigSchema, Severity, ValidationIssue
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent


def valid_config() -> ResearchConfigSchema:
    return ResearchConfigSchema.from_dict(
        {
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
    )


class ProtocolTests(unittest.TestCase):
    def test_agent_result_reports_blockers(self):
        result = AgentResult(
            stage="audit",
            status=AgentStatus.BLOCKED,
            issues=[
                ValidationIssue(
                    field="lookahead",
                    severity=Severity.BLOCKER,
                    message="future return leakage",
                )
            ],
        )

        self.assertTrue(result.has_blockers)
        self.assertEqual(result.to_dict()["status"], "blocked")

    def test_agent_context_carries_run_inputs(self):
        with TemporaryDirectory() as tmpdir:
            context = AgentContext(
                research_id="research-001",
                config=valid_config(),
                artifact_root=Path(tmpdir),
                metadata={"seed": 7},
            )

            self.assertEqual(context.research_id, "research-001")
            self.assertEqual(context.metadata["seed"], 7)

    def test_base_agent_requires_run(self):
        class EmptyAgent(BaseAgent):
            name = "empty"

        with self.assertRaises(NotImplementedError):
            EmptyAgent().run(
                AgentContext(
                    research_id="research-001",
                    config=valid_config(),
                    artifact_root=Path("."),
                )
            )


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_orchestration_protocols.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'quant_research.orchestration'`.

- [ ] **Step 3: Implement protocols**

Create `src/quant_research/orchestration/protocols.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from quant_research.schemas import ResearchConfigSchema, Severity, ValidationIssue


class AgentStatus(StrEnum):
    PASSED = "passed"
    BLOCKED = "blocked"
    FAILED = "failed"


@dataclass(frozen=True)
class AgentContext:
    research_id: str
    config: ResearchConfigSchema
    artifact_root: Path
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentResult:
    stage: str
    status: AgentStatus
    artifacts: dict[str, Any] = field(default_factory=dict)
    issues: list[ValidationIssue] = field(default_factory=list)
    message: str = ""

    @property
    def has_blockers(self) -> bool:
        return self.status == AgentStatus.BLOCKED or any(issue.severity == Severity.BLOCKER for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "status": self.status.value,
            "artifacts": dict(self.artifacts),
            "issues": [issue.to_dict() for issue in self.issues],
            "message": self.message,
            "has_blockers": self.has_blockers,
        }


class BaseAgent:
    name = "base"

    def run(self, context: AgentContext) -> AgentResult:
        raise NotImplementedError("agents must implement run()")
```

Create `src/quant_research/orchestration/__init__.py`:

```python
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent

__all__ = [
    "AgentContext",
    "AgentResult",
    "AgentStatus",
    "BaseAgent",
]
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_orchestration_protocols.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/orchestration/__init__.py src/quant_research/orchestration/protocols.py tests/test_orchestration_protocols.py
git commit -m "feat: add orchestration agent protocols"
```

## Task 2: Artifact Store

**Files:**
- Modify: `src/quant_research/orchestration/__init__.py`
- Create: `src/quant_research/orchestration/artifacts.py`
- Test: `tests/test_artifact_store.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_artifact_store.py`:

```python
import unittest
from tempfile import TemporaryDirectory

from quant_research.orchestration import ArtifactStore


class ArtifactStoreTests(unittest.TestCase):
    def test_writes_and_reads_json_artifact_under_research_id(self):
        with TemporaryDirectory() as tmpdir:
            store = ArtifactStore(tmpdir)

            path = store.write_json("research-001", "data_quality", {"passed": True})

            self.assertTrue(path.name == "data_quality.json")
            self.assertIn("research-001", str(path))
            self.assertEqual(store.read_json("research-001", "data_quality"), {"passed": True})

    def test_tracks_named_artifact_paths(self):
        with TemporaryDirectory() as tmpdir:
            store = ArtifactStore(tmpdir)

            path = store.artifact_path("research-001", "run_state")

            self.assertEqual(path.name, "run_state.json")
            self.assertEqual(path.parent.name, "research-001")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_artifact_store.py -q
```

Expected: FAIL with `ImportError` for `ArtifactStore`.

- [ ] **Step 3: Implement artifact store**

Create `src/quant_research/orchestration/artifacts.py`:

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ArtifactStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def research_dir(self, research_id: str) -> Path:
        return self.root / research_id

    def artifact_path(self, research_id: str, artifact_name: str) -> Path:
        return self.research_dir(research_id) / f"{artifact_name}.json"

    def write_json(self, research_id: str, artifact_name: str, payload: dict[str, Any]) -> Path:
        path = self.artifact_path(research_id, artifact_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(path)
        return path

    def read_json(self, research_id: str, artifact_name: str) -> dict[str, Any]:
        path = self.artifact_path(research_id, artifact_name)
        return json.loads(path.read_text(encoding="utf-8"))
```

Update `src/quant_research/orchestration/__init__.py`:

```python
from quant_research.orchestration.artifacts import ArtifactStore
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent

__all__ = [
    "AgentContext",
    "AgentResult",
    "AgentStatus",
    "ArtifactStore",
    "BaseAgent",
]
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_artifact_store.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/orchestration/__init__.py src/quant_research/orchestration/artifacts.py tests/test_artifact_store.py
git commit -m "feat: add orchestration artifact store"
```

## Task 3: Run State

**Files:**
- Modify: `src/quant_research/orchestration/__init__.py`
- Create: `src/quant_research/orchestration/state.py`
- Modify: `tests/test_orchestration_protocols.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_orchestration_protocols.py`:

```python
    def test_run_state_records_completion_and_blockers(self):
        from quant_research.orchestration import ResearchRunState, RunStatus

        state = ResearchRunState.created("research-001")
        running = state.mark_running("data")
        completed = running.mark_stage_completed("data", "data_quality", "artifacts/research-001/data_quality.json")
        blocked = completed.mark_blocked(
            stage="audit",
            field="lookahead",
            message="future leakage",
        )

        self.assertEqual(blocked.status, RunStatus.BLOCKED)
        self.assertEqual(blocked.blocked_stage, "audit")
        self.assertEqual(blocked.completed_stages, ["data"])
        self.assertEqual(blocked.artifact_paths["data_quality"], "artifacts/research-001/data_quality.json")
        self.assertEqual(blocked.blockers[0]["field"], "lookahead")

    def test_run_state_serializes_failure(self):
        from quant_research.orchestration import ResearchRunState, RunStatus

        state = ResearchRunState.created("research-001").mark_failed("factor", "boom")

        self.assertEqual(state.status, RunStatus.FAILED)
        self.assertEqual(state.to_dict()["error_message"], "boom")
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_orchestration_protocols.py::ProtocolTests::test_run_state_records_completion_and_blockers -q
```

Expected: FAIL with `ImportError` for `ResearchRunState`.

- [ ] **Step 3: Implement run state**

Create `src/quant_research/orchestration/state.py`:

```python
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any


class RunStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True)
class ResearchRunState:
    research_id: str
    status: RunStatus
    current_stage: str = ""
    completed_stages: list[str] = field(default_factory=list)
    blocked_stage: str = ""
    blockers: list[dict[str, str]] = field(default_factory=list)
    artifact_paths: dict[str, str] = field(default_factory=dict)
    error_message: str = ""

    @classmethod
    def created(cls, research_id: str) -> "ResearchRunState":
        return cls(research_id=research_id, status=RunStatus.CREATED)

    def mark_running(self, stage: str) -> "ResearchRunState":
        return replace(self, status=RunStatus.RUNNING, current_stage=stage)

    def mark_stage_completed(self, stage: str, artifact_name: str = "", artifact_path: str = "") -> "ResearchRunState":
        completed = list(self.completed_stages)
        if stage not in completed:
            completed.append(stage)
        artifacts = dict(self.artifact_paths)
        if artifact_name and artifact_path:
            artifacts[artifact_name] = artifact_path
        return replace(self, status=RunStatus.RUNNING, current_stage="", completed_stages=completed, artifact_paths=artifacts)

    def with_artifact(self, artifact_name: str, artifact_path: str) -> "ResearchRunState":
        artifacts = dict(self.artifact_paths)
        artifacts[artifact_name] = artifact_path
        return replace(self, artifact_paths=artifacts)

    def mark_blocked(self, stage: str, field: str, message: str) -> "ResearchRunState":
        blockers = list(self.blockers)
        blockers.append({"stage": stage, "field": field, "message": message})
        return replace(self, status=RunStatus.BLOCKED, current_stage="", blocked_stage=stage, blockers=blockers)

    def mark_failed(self, stage: str, message: str) -> "ResearchRunState":
        return replace(self, status=RunStatus.FAILED, current_stage="", blocked_stage=stage, error_message=message)

    def mark_completed(self) -> "ResearchRunState":
        return replace(self, status=RunStatus.COMPLETED, current_stage="")

    def to_dict(self) -> dict[str, Any]:
        return {
            "research_id": self.research_id,
            "status": self.status.value,
            "current_stage": self.current_stage,
            "completed_stages": list(self.completed_stages),
            "blocked_stage": self.blocked_stage,
            "blockers": list(self.blockers),
            "artifact_paths": dict(self.artifact_paths),
            "error_message": self.error_message,
        }
```

Update `src/quant_research/orchestration/__init__.py` to export `ResearchRunState` and `RunStatus`.

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_orchestration_protocols.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/orchestration/__init__.py src/quant_research/orchestration/state.py tests/test_orchestration_protocols.py
git commit -m "feat: add research run state"
```

## Task 4: Stub Agents

**Files:**
- Create: `src/quant_research/agents/__init__.py`
- Create: `src/quant_research/agents/stubs.py`
- Test: `tests/test_stub_agents.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_stub_agents.py`:

```python
import unittest
from pathlib import Path

from tests.test_orchestration_protocols import valid_config
from quant_research.agents import AuditAgent, BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent
from quant_research.orchestration import AgentContext, AgentStatus


class StubAgentTests(unittest.TestCase):
    def test_stub_agents_emit_expected_artifacts(self):
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path("artifacts"),
            metadata={"artifact_paths": {"data_quality": "artifacts/research-001/data_quality.json"}},
        )

        self.assertIn("data_quality", DataAgent().run(context).artifacts)
        self.assertIn("factor_values", FactorAgent().run(context).artifacts)
        self.assertIn("lookahead_report", AuditAgent().run(context).artifacts)
        self.assertIn("backtest_result", BacktestAgent().run(context).artifacts)
        self.assertIn("stat_test_result", StatAgent().run(context).artifacts)
        self.assertIn("report_manifest", ReportAgent().run(context).artifacts)

    def test_audit_agent_can_force_blocker_for_gate_tests(self):
        context = AgentContext(
            research_id="research-001",
            config=valid_config(),
            artifact_root=Path("artifacts"),
        )

        result = AuditAgent(force_blocker=True).run(context)

        self.assertEqual(result.status, AgentStatus.PASSED)
        self.assertTrue(result.artifacts["lookahead_report"].validate().passed)
        self.assertTrue(any(check["severity"] == "blocker" for check in result.artifacts["lookahead_report"].to_dict()["checks"]))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stub_agents.py -q
```

Expected: FAIL with `ModuleNotFoundError: No module named 'quant_research.agents'`.

- [ ] **Step 3: Implement stub agents**

Create `src/quant_research/agents/stubs.py`:

```python
from __future__ import annotations

from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import DataQualitySchema, FactorValueSchema, LookaheadReportSchema, ReportManifestSchema


class DataAgent(BaseAgent):
    name = "data"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = DataQualitySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": context.research_id,
                "checks": [
                    {
                        "check_name": "stub_data_available",
                        "severity": "info",
                        "passed": True,
                        "affected_dates": [],
                        "affected_assets": [],
                        "evidence": "stub data agent produced no data quality issues",
                        "recommendation": "replace stub agent before formal research",
                    }
                ],
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"data_quality": artifact})


class FactorAgent(BaseAgent):
    name = "factor"

    def run(self, context: AgentContext) -> AgentResult:
        artifact = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": context.research_id,
                "rows": [
                    {
                        "date": context.config.start_date,
                        "asset_id": "000001.SZ",
                        "factor_name": context.config.factor.get("function", "stub_factor"),
                        "factor_value": 1.0,
                        "metadata": {"stub": True},
                    }
                ],
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})


class AuditAgent(BaseAgent):
    name = "audit"

    def __init__(self, force_blocker: bool = False):
        self.force_blocker = force_blocker

    def run(self, context: AgentContext) -> AgentResult:
        artifact = LookaheadReportSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": context.research_id,
                "checks": [
                    {
                        "check_name": "stub_lookahead_gate",
                        "severity": "blocker" if self.force_blocker else "info",
                        "passed": not self.force_blocker,
                        "affected_dates": [context.config.start_date] if self.force_blocker else [],
                        "affected_assets": ["000001.SZ"] if self.force_blocker else [],
                        "evidence": "forced blocker for gate test" if self.force_blocker else "stub audit passed",
                        "recommendation": "stop before backtest" if self.force_blocker else "replace stub agent before formal research",
                    }
                ],
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"lookahead_report": artifact})


class BacktestAgent(BaseAgent):
    name = "backtest"

    def run(self, context: AgentContext) -> AgentResult:
        payload = {"schema_version": "1.0", "research_id": context.research_id, "stub": True, "metrics": {"ic": 0.0}}
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"backtest_result": payload})


class StatAgent(BaseAgent):
    name = "stat"

    def run(self, context: AgentContext) -> AgentResult:
        payload = {"schema_version": "1.0", "research_id": context.research_id, "stub": True, "tests": {"ic_ttest": "not_run"}}
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"stat_test_result": payload})


class ReportAgent(BaseAgent):
    name = "report"

    def run(self, context: AgentContext) -> AgentResult:
        paths = dict(context.metadata.get("artifact_paths", {}))
        artifact = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": context.research_id,
                "markdown_path": f"{context.artifact_root / context.research_id / 'research_report.md'}",
                "config_path": paths.get("research_config", f"{context.artifact_root / context.research_id / 'research_config.json'}"),
                "artifact_paths": {
                    "data_quality": paths.get("data_quality", f"{context.artifact_root / context.research_id / 'data_quality.json'}"),
                    "factor_values": paths.get("factor_values", f"{context.artifact_root / context.research_id / 'factor_values.json'}"),
                    "lookahead_report": paths.get("lookahead_report", f"{context.artifact_root / context.research_id / 'lookahead_report.json'}"),
                },
                "summary": {"stub": True, "recommendation": "not_for_research_use"},
            }
        )
        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"report_manifest": artifact})
```

Create `src/quant_research/agents/__init__.py`:

```python
from quant_research.agents.stubs import AuditAgent, BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent

__all__ = [
    "AuditAgent",
    "BacktestAgent",
    "DataAgent",
    "FactorAgent",
    "ReportAgent",
    "StatAgent",
]
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stub_agents.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/agents/__init__.py src/quant_research/agents/stubs.py tests/test_stub_agents.py
git commit -m "feat: add deterministic research stub agents"
```

## Task 5: Research Orchestrator

**Files:**
- Modify: `src/quant_research/orchestration/__init__.py`
- Create: `src/quant_research/orchestration/orchestrator.py`
- Test: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_research_orchestrator.py`:

```python
import unittest
from tempfile import TemporaryDirectory

from tests.test_orchestration_protocols import valid_config
from quant_research.agents import AuditAgent
from quant_research.orchestration import ResearchOrchestrator, RunStatus


class ResearchOrchestratorTests(unittest.TestCase):
    def test_successful_run_writes_expected_artifacts(self):
        with TemporaryDirectory() as tmpdir:
            result = ResearchOrchestrator(tmpdir).run(valid_config())

            self.assertEqual(result.status, RunStatus.COMPLETED)
            for name in (
                "research_config",
                "data_quality",
                "factor_values",
                "lookahead_report",
                "backtest_result",
                "stat_test_result",
                "report_manifest",
                "run_state",
            ):
                self.assertIn(name, result.artifact_paths)

    def test_config_blocker_prevents_agents_from_running(self):
        bad_config = valid_config()
        bad_config = bad_config.__class__.from_dict({**bad_config.to_dict(), "research_id": ""})

        with TemporaryDirectory() as tmpdir:
            result = ResearchOrchestrator(tmpdir).run(bad_config)

            self.assertEqual(result.status, RunStatus.BLOCKED)
            self.assertEqual(result.blocked_stage, "config")
            self.assertEqual(result.completed_stages, [])

    def test_lookahead_blocker_stops_before_backtest(self):
        with TemporaryDirectory() as tmpdir:
            result = ResearchOrchestrator(tmpdir, audit_agent=AuditAgent(force_blocker=True)).run(valid_config())

            self.assertEqual(result.status, RunStatus.BLOCKED)
            self.assertEqual(result.blocked_stage, "audit")
            self.assertNotIn("backtest", result.completed_stages)
            self.assertNotIn("backtest_result", result.artifact_paths)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
```

Expected: FAIL with `ImportError` for `ResearchOrchestrator`.

- [ ] **Step 3: Implement orchestrator**

Create `src/quant_research/orchestration/orchestrator.py`:

```python
from __future__ import annotations

from pathlib import Path
from typing import Any

from quant_research.agents import AuditAgent, BacktestAgent, DataAgent, FactorAgent, ReportAgent, StatAgent
from quant_research.orchestration.artifacts import ArtifactStore
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.orchestration.state import ResearchRunState
from quant_research.schemas import LookaheadReportSchema, ResearchConfigSchema, Severity, ValidationIssue


SCHEMA_ARTIFACTS = {
    "data_quality",
    "factor_values",
    "lookahead_report",
    "report_manifest",
}


class ResearchOrchestrator:
    def __init__(
        self,
        artifact_root: str | Path,
        data_agent: BaseAgent | None = None,
        factor_agent: BaseAgent | None = None,
        audit_agent: BaseAgent | None = None,
        backtest_agent: BaseAgent | None = None,
        stat_agent: BaseAgent | None = None,
        report_agent: BaseAgent | None = None,
    ):
        self.store = ArtifactStore(artifact_root)
        self.agents = [
            data_agent or DataAgent(),
            factor_agent or FactorAgent(),
            audit_agent or AuditAgent(),
            backtest_agent or BacktestAgent(),
            stat_agent or StatAgent(),
            report_agent or ReportAgent(),
        ]

    def run(self, config: ResearchConfigSchema) -> ResearchRunState:
        state = ResearchRunState.created(config.research_id or "invalid-research-id")
        config_validation = config.validate()
        if config_validation.has_blockers:
            state = state.mark_blocked("config", config_validation.issues[0].field, config_validation.issues[0].message)
            self._write_state(state)
            return state

        config_path = self.store.write_json(config.research_id, "research_config", config.to_dict())
        state = state.with_artifact("research_config", str(config_path))

        for agent in self.agents:
            state = state.mark_running(agent.name)
            self._write_state(state)
            context = AgentContext(
                research_id=config.research_id,
                config=config,
                artifact_root=self.store.root,
                metadata={"artifact_paths": dict(state.artifact_paths)},
            )
            try:
                result = agent.run(context)
                state = self._apply_result(state, result)
            except Exception as exc:
                state = state.mark_failed(agent.name, str(exc))
                self._write_state(state)
                return state

            if state.status.value in {"blocked", "failed"}:
                self._write_state(state)
                return state

        state = state.mark_completed()
        self._write_state(state)
        return state

    def _apply_result(self, state: ResearchRunState, result: AgentResult) -> ResearchRunState:
        if result.has_blockers:
            issue = result.issues[0] if result.issues else ValidationIssue(result.stage, Severity.BLOCKER, result.message or "agent blocked")
            return state.mark_blocked(result.stage, issue.field, issue.message)

        next_state = state
        for name, artifact in result.artifacts.items():
            if hasattr(artifact, "validate"):
                validation = artifact.validate()
                if validation.has_blockers:
                    issue = validation.issues[0]
                    return next_state.mark_blocked(result.stage, issue.field, issue.message)
                payload = artifact.to_dict()
            else:
                payload = dict(artifact)

            if isinstance(artifact, LookaheadReportSchema) and self._lookahead_has_failed_blocker(artifact):
                return next_state.mark_blocked(result.stage, "lookahead_report", "lookahead blocker check failed")

            path = self.store.write_json(next_state.research_id, name, payload)
            next_state = next_state.with_artifact(name, str(path))

        return next_state.mark_stage_completed(result.stage)

    def _lookahead_has_failed_blocker(self, report: LookaheadReportSchema) -> bool:
        return any(check.severity == "blocker" and not check.passed for check in report.checks)

    def _write_state(self, state: ResearchRunState) -> None:
        self.store.write_json(state.research_id, "run_state", state.to_dict())
```

Update `src/quant_research/orchestration/__init__.py` to export `ResearchOrchestrator`.

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/orchestration/__init__.py src/quant_research/orchestration/orchestrator.py tests/test_research_orchestrator.py
git commit -m "feat: add research orchestrator skeleton"
```

## Task 6: End-to-End Failure Paths

**Files:**
- Modify: `tests/test_research_orchestrator.py`
- Modify: `src/quant_research/orchestration/orchestrator.py` if tests expose a gap.

- [ ] **Step 1: Write failing tests for schema blockers and exceptions**

Append to `tests/test_research_orchestrator.py`:

```python
from quant_research.orchestration import AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import DataQualitySchema


class BadDataAgent(BaseAgent):
    name = "data"

    def run(self, context):
        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={"data_quality": DataQualitySchema.from_dict({"schema_version": "1.0", "research_id": context.research_id, "checks": [{"check_name": "", "severity": "critical", "passed": False, "affected_dates": [], "affected_assets": [], "evidence": "", "recommendation": ""}]})},
        )


class ExplodingFactorAgent(BaseAgent):
    name = "factor"

    def run(self, context):
        raise RuntimeError("factor exploded")


class ResearchOrchestratorFailurePathTests(unittest.TestCase):
    def test_schema_validation_blocker_stops_run(self):
        with TemporaryDirectory() as tmpdir:
            result = ResearchOrchestrator(tmpdir, data_agent=BadDataAgent()).run(valid_config())

            self.assertEqual(result.status, RunStatus.BLOCKED)
            self.assertEqual(result.blocked_stage, "data")
            self.assertNotIn("factor", result.completed_stages)

    def test_agent_exception_marks_failed_and_preserves_prior_artifacts(self):
        with TemporaryDirectory() as tmpdir:
            result = ResearchOrchestrator(tmpdir, factor_agent=ExplodingFactorAgent()).run(valid_config())

            self.assertEqual(result.status, RunStatus.FAILED)
            self.assertEqual(result.blocked_stage, "factor")
            self.assertIn("data_quality", result.artifact_paths)
            self.assertEqual(result.error_message, "factor exploded")
```

- [ ] **Step 2: Run test to verify it fails if behavior is missing**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
```

Expected before implementation support: FAIL on at least one new failure path if Task 5 did not cover it.

- [ ] **Step 3: Implement the minimum fix if needed**

If tests fail, adjust `ResearchOrchestrator._apply_result()` or exception handling so schema blockers and agent exceptions produce the expected state. Keep changes limited to `src/quant_research/orchestration/orchestrator.py`.

- [ ] **Step 4: Run orchestrator tests and full suite**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_research_orchestrator.py -q
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/quant_research/orchestration/orchestrator.py tests/test_research_orchestrator.py
git commit -m "test: cover orchestrator failure gates"
```

## Task 7: Final Review Checkpoint

**Files:**
- Inspect: `src/quant_research/orchestration/*.py`
- Inspect: `src/quant_research/agents/*.py`
- Inspect: `tests/test_*orchestration*.py`
- Inspect: `tests/test_artifact_store.py`
- Inspect: `tests/test_stub_agents.py`
- Inspect: `tests/test_research_orchestrator.py`

- [ ] **Step 1: Run full verification**

Run:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS.

- [ ] **Step 2: Capture review range**

Run:

```bash
BASE_SHA=$(git rev-parse 002f500)
HEAD_SHA=$(git rev-parse HEAD)
printf "BASE_SHA=%s\nHEAD_SHA=%s\n" "$BASE_SHA" "$HEAD_SHA"
```

Expected: prints the orchestrator design commit and the latest implementation commit.

- [ ] **Step 3: Request final code review**

Use the `superpowers:requesting-code-review` workflow with this context:

```text
DESCRIPTION: Added local ResearchOrchestrator skeleton, artifact store, run state, deterministic stage agents, and gate tests.
PLAN_OR_REQUIREMENTS: docs/superpowers/specs/2026-06-26-orchestrator-skeleton-design.md and docs/superpowers/plans/2026-06-26-orchestrator-skeleton.md.
BASE_SHA: value printed by Step 2.
HEAD_SHA: value printed by Step 2.
```

- [ ] **Step 4: Fix Critical and Important review findings**

For every Critical or Important finding, add or update a failing test first, run it to confirm the failure, make the minimum code change, and rerun:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
```

Expected: PASS.

- [ ] **Step 5: Commit review fixes if any**

If review required code changes, run:

```bash
git add src/quant_research/orchestration src/quant_research/agents tests
git commit -m "fix: address orchestrator skeleton review"
```

If there were no code changes, do not create an empty commit.

## Self-Review

- Spec coverage: The tasks cover protocols, artifact store, run state, deterministic agents, orchestrator gates, end-to-end failure paths, and final review.
- Scope check: Real data reads, factor computation, backtests, stats, registry writes, scheduler, and report rendering are excluded.
- Type consistency: Agent status values are `passed`, `blocked`, `failed`; run status values are `created`, `running`, `blocked`, `completed`, `failed`; artifact names match the design.
