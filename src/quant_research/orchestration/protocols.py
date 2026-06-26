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
