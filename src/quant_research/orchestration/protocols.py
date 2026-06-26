from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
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
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True)
class AgentResult:
    stage: str
    status: AgentStatus
    artifacts: Mapping[str, Any] = field(default_factory=dict)
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)
    message: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "artifacts", MappingProxyType(dict(self.artifacts)))
        object.__setattr__(self, "issues", tuple(self.issues))

    @property
    def has_blockers(self) -> bool:
        return self.status in {AgentStatus.BLOCKED, AgentStatus.FAILED} or any(
            issue.severity == Severity.BLOCKER for issue in self.issues
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "status": self.status.value,
            "artifacts": _to_json_friendly(self.artifacts),
            "issues": _to_json_friendly(self.issues),
            "message": self.message,
            "has_blockers": self.has_blockers,
        }


class BaseAgent:
    name = "base"

    def run(self, context: AgentContext) -> AgentResult:
        raise NotImplementedError("agents must implement run()")


def _to_json_friendly(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return _to_json_friendly(value.to_dict())
    if isinstance(value, Mapping):
        return {key: _to_json_friendly(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_to_json_friendly(item) for item in value]
    return value
