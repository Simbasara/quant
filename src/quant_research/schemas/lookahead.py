from __future__ import annotations

from dataclasses import dataclass

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import (
    _checks_or_empty,
    _payload_or_empty,
    _require_non_empty_string,
    validate_check_fields,
)


@dataclass(frozen=True)
class LookaheadCheck:
    check_name: object = ""
    severity: object = ""
    passed: object = None
    affected_dates: object = None
    affected_assets: object = None
    evidence: object = ""
    recommendation: object = ""

    @classmethod
    def from_dict(cls, payload: object) -> "LookaheadCheck":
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
class LookaheadReportSchema:
    schema_version: object
    research_id: object
    checks: list[LookaheadCheck]

    @classmethod
    def from_dict(cls, payload: object) -> "LookaheadReportSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            checks=[LookaheadCheck.from_dict(check) for check in _checks_or_empty(payload.get("checks"))],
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
