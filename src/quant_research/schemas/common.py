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
    if not isinstance(value, str):
        issues.append(blocker(field_name, f"{field_name} must be an ISO date"))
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
