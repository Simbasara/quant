from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


ALLOWED_FACTOR_STATUSES = {"draft", "candidate", "rejected", "deprecated"}
ALLOWED_REVIEW_DECISIONS = {"pending", "rejected", "deprecated"}
_CYCLIC_REFERENCE = object()


def _copy_json_like(value: object, active_container_ids: set[int] | None = None) -> object:
    if not isinstance(value, dict | list):
        return value

    active_container_ids = active_container_ids if active_container_ids is not None else set()
    container_id = id(value)
    if container_id in active_container_ids:
        return _CYCLIC_REFERENCE

    active_container_ids.add(container_id)
    try:
        if isinstance(value, dict):
            return {
                key: _copy_json_like(item, active_container_ids)
                for key, item in value.items()
            }
        return [_copy_json_like(item, active_container_ids) for item in value]
    finally:
        active_container_ids.remove(container_id)


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_non_empty_dict(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty dict"))


def _validate_json_compatible(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if value is _CYCLIC_REFERENCE:
        issues.append(blocker(field_name, f"{field_name} contains a cyclic container reference"))
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                child_field = f"{field_name}.{key}"
            else:
                key_label = str(key) if isinstance(key, int | float | bool) else "non-string-key"
                child_field = f"{field_name}[{key_label}]"
                issues.append(blocker(child_field, f"{field_name} keys must be strings"))
            _validate_json_compatible(child_field, item, issues)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_compatible(f"{field_name}[{index}]", item, issues)
        return
    if value is None or isinstance(value, str | bool | int):
        return
    if isinstance(value, float) and math.isfinite(value):
        return
    issues.append(blocker(field_name, f"{field_name} must contain only JSON-compatible values"))


def _validate_status(value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, str) or value not in ALLOWED_FACTOR_STATUSES:
        allowed = ", ".join(sorted(ALLOWED_FACTOR_STATUSES))
        issues.append(blocker("status", f"status must be one of {allowed}"))


def _validate_review(value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict):
        issues.append(blocker("review", "review must be a dict"))
        value = {}

    decision = _mapping_value(value, "decision")
    _require_non_empty_string("review.decision", decision, issues)
    if isinstance(decision, str) and decision != "" and decision not in ALLOWED_REVIEW_DECISIONS:
        allowed = ", ".join(sorted(ALLOWED_REVIEW_DECISIONS))
        issues.append(blocker("review.decision", f"review.decision must be one of {allowed}"))
    _require_non_empty_string("review.notes", _mapping_value(value, "notes"), issues)


@dataclass(frozen=True)
class FactorRegistrySchema:
    schema_version: object
    research_id: object
    factor_name: object
    factor_version: object
    status: object = ""
    definition: object = field(default_factory=dict)
    dependencies: object = field(default_factory=dict)
    quality_summary: object = field(default_factory=dict)
    backtest_summary: object = field(default_factory=dict)
    stat_summary: object = field(default_factory=dict)
    review: object = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: object) -> "FactorRegistrySchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            factor_name=payload.get("factor_name", ""),
            factor_version=payload.get("factor_version", ""),
            status=payload.get("status", ""),
            definition=_copy_json_like(payload.get("definition", {})),
            dependencies=_copy_json_like(payload.get("dependencies", {})),
            quality_summary=_copy_json_like(payload.get("quality_summary", {})),
            backtest_summary=_copy_json_like(payload.get("backtest_summary", {})),
            stat_summary=_copy_json_like(payload.get("stat_summary", {})),
            review=_copy_json_like(payload.get("review", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "factor_name": self.factor_name,
            "factor_version": self.factor_version,
            "status": self.status,
            "definition": _copy_json_like(self.definition),
            "dependencies": _copy_json_like(self.dependencies),
            "quality_summary": _copy_json_like(self.quality_summary),
            "backtest_summary": _copy_json_like(self.backtest_summary),
            "stat_summary": _copy_json_like(self.stat_summary),
            "review": _copy_json_like(self.review),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []

        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("factor_name", self.factor_name, issues)
        _require_non_empty_string("factor_version", self.factor_version, issues)
        _validate_status(self.status, issues)
        _require_non_empty_dict("definition", self.definition, issues)
        _require_non_empty_dict("dependencies", self.dependencies, issues)
        _require_non_empty_dict("quality_summary", self.quality_summary, issues)
        _require_non_empty_dict("backtest_summary", self.backtest_summary, issues)
        _require_non_empty_dict("stat_summary", self.stat_summary, issues)
        _validate_review(self.review, issues)
        _validate_json_compatible("definition", self.definition, issues)
        _validate_json_compatible("dependencies", self.dependencies, issues)
        _validate_json_compatible("quality_summary", self.quality_summary, issues)
        _validate_json_compatible("backtest_summary", self.backtest_summary, issues)
        _validate_json_compatible("stat_summary", self.stat_summary, issues)
        _validate_json_compatible("review", self.review, issues)

        return ValidationResult(issues)
