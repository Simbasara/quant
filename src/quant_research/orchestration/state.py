from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType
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
    current_stage: str | None = None
    completed_stages: tuple[str, ...] = field(default_factory=tuple)
    blocked_stage: str | None = None
    blockers: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    issues: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    artifact_paths: Mapping[str, str] = field(default_factory=dict)
    error_message: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "completed_stages", tuple(self.completed_stages))
        object.__setattr__(
            self,
            "blockers",
            tuple(MappingProxyType(dict(blocker)) for blocker in self.blockers),
        )
        object.__setattr__(
            self,
            "issues",
            tuple(MappingProxyType(dict(issue)) for issue in self.issues),
        )
        object.__setattr__(self, "artifact_paths", MappingProxyType(dict(self.artifact_paths)))

    @classmethod
    def created(cls, research_id: str) -> ResearchRunState:
        return cls(research_id=research_id, status=RunStatus.CREATED)

    def mark_running(self, stage: str) -> ResearchRunState:
        return replace(
            self,
            status=RunStatus.RUNNING,
            current_stage=stage,
            blocked_stage=None,
            blockers=(),
            error_message=None,
        )

    def mark_stage_completed(
        self, stage: str, artifact_name: str = "", artifact_path: str = ""
    ) -> ResearchRunState:
        completed_stages = list(self.completed_stages)
        if stage not in completed_stages:
            completed_stages.append(stage)
        artifact_paths = dict(self.artifact_paths)
        if artifact_name and artifact_path:
            artifact_paths[artifact_name] = artifact_path
        return replace(self, completed_stages=tuple(completed_stages), current_stage=None, artifact_paths=artifact_paths)

    def with_artifact(self, name: str, path: str) -> ResearchRunState:
        artifact_paths = dict(self.artifact_paths)
        artifact_paths[name] = path
        return replace(self, artifact_paths=artifact_paths)

    def with_non_blocking_issues(self, stage: str, issues: tuple[Any, ...]) -> ResearchRunState:
        issue_records = list(self.issues)
        for issue in issues:
            severity = getattr(issue, "severity", "")
            severity_value = getattr(severity, "value", severity)
            if severity_value == "blocker":
                continue
            issue_records.append(
                {
                    "stage": stage,
                    "field": getattr(issue, "field", ""),
                    "severity": severity_value,
                    "message": getattr(issue, "message", ""),
                }
            )
        return replace(self, issues=tuple(issue_records))

    def mark_blocked(self, stage: str, field: str, message: str) -> ResearchRunState:
        blockers = list(self.blockers)
        blockers.append({"stage": stage, "field": field, "message": message})
        return replace(
            self,
            status=RunStatus.BLOCKED,
            current_stage=None,
            blocked_stage=stage,
            blockers=tuple(blockers),
            error_message=None,
        )

    def mark_failed(self, stage: str, message: str) -> ResearchRunState:
        return replace(
            self,
            status=RunStatus.FAILED,
            current_stage=None,
            blocked_stage=stage,
            blockers=(),
            error_message=message,
        )

    def mark_completed(self) -> ResearchRunState:
        return replace(
            self,
            status=RunStatus.COMPLETED,
            current_stage=None,
            blocked_stage=None,
            blockers=(),
            error_message=None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "research_id": self.research_id,
            "status": self.status.value,
            "current_stage": self.current_stage,
            "completed_stages": list(self.completed_stages),
            "blocked_stage": self.blocked_stage,
            "blockers": [dict(blocker) for blocker in self.blockers],
            "issues": [dict(issue) for issue in self.issues],
            "artifact_paths": dict(self.artifact_paths),
            "error_message": self.error_message,
        }
