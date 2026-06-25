from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import Severity, ValidationIssue, ValidationResult, blocker


VALID_SEVERITIES = {severity.value for severity in Severity}


def _payload_or_empty(payload: object) -> dict[str, Any]:
    return payload if isinstance(payload, dict) else {}


def _checks_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _check_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_non_empty_string(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, str) or value == "":
        issues.append(blocker(field_name, f"{field_name} must be a non-empty string"))


def _require_bool(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, bool):
        issues.append(blocker(field_name, f"{field_name} must be a boolean"))


def _require_non_empty_string_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list of non-empty strings"))
        return
    if any(not isinstance(item, str) or item == "" for item in value):
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list of non-empty strings"))


def validate_check_fields(prefix: str, check: object, issues: list[ValidationIssue]) -> None:
    _require_non_empty_string(f"{prefix}.check_name", _check_value(check, "check_name"), issues)
    severity = _check_value(check, "severity")
    if not isinstance(severity, str) or severity not in VALID_SEVERITIES:
        issues.append(blocker(f"{prefix}.severity", f"{prefix}.severity must be one of blocker, warning, info"))
    _require_bool(f"{prefix}.passed", _check_value(check, "passed"), issues)
    _require_non_empty_string_list(f"{prefix}.affected_dates", _check_value(check, "affected_dates"), issues)
    _require_non_empty_string_list(f"{prefix}.affected_assets", _check_value(check, "affected_assets"), issues)
    _require_non_empty_string(f"{prefix}.evidence", _check_value(check, "evidence"), issues)
    _require_non_empty_string(f"{prefix}.recommendation", _check_value(check, "recommendation"), issues)


@dataclass(frozen=True)
class DataQualityCheck:
    check_name: object = ""
    severity: object = ""
    passed: object = None
    affected_dates: object = None
    affected_assets: object = None
    evidence: object = ""
    recommendation: object = ""

    @classmethod
    def from_dict(cls, payload: object) -> "DataQualityCheck":
        payload = _payload_or_empty(payload)
        return cls(
            check_name=payload.get("check_name", ""),
            severity=payload.get("severity", ""),
            passed=payload.get("passed"),
            affected_dates=payload.get("affected_dates", []),
            affected_assets=payload.get("affected_assets", []),
            evidence=payload.get("evidence", ""),
            recommendation=payload.get("recommendation", ""),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "check_name": self.check_name,
            "severity": self.severity,
            "passed": self.passed,
            "affected_dates": list(self.affected_dates) if isinstance(self.affected_dates, list) else self.affected_dates,
            "affected_assets": list(self.affected_assets)
            if isinstance(self.affected_assets, list)
            else self.affected_assets,
            "evidence": self.evidence,
            "recommendation": self.recommendation,
        }


@dataclass(frozen=True)
class DataQualitySchema:
    schema_version: object
    research_id: object
    checks: list[DataQualityCheck]

    @classmethod
    def from_dict(cls, payload: object) -> "DataQualitySchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            checks=[DataQualityCheck.from_dict(check) for check in _checks_or_empty(payload.get("checks"))],
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "checks": [check.to_dict() for check in self.checks],
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        if not self.checks:
            issues.append(blocker("checks", "checks must be a non-empty list"))
        for index, check in enumerate(self.checks):
            validate_check_fields(f"checks[{index}]", check.to_dict(), issues)
        return ValidationResult(issues)
