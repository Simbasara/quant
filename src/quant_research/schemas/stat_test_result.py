from __future__ import annotations

from dataclasses import dataclass, field
import math
import sys
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


_MAX_FLOAT_INT = int(sys.float_info.max)
_CYCLIC_REFERENCE = object()


def _snapshot(value: object, active_container_ids: set[int] | None = None) -> object:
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
                key: _snapshot(item, active_container_ids)
                for key, item in value.items()
            }
        return [_snapshot(item, active_container_ids) for item in value]
    finally:
        active_container_ids.remove(container_id)


def _copy_sequence(value: object) -> object:
    if isinstance(value, list):
        return _snapshot(value)
    return value


def _list_or_original(value: object) -> object:
    return _snapshot(value) if isinstance(value, list) else value


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _is_finite_numeric(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if isinstance(value, int):
        return -_MAX_FLOAT_INT <= value <= _MAX_FLOAT_INT
    return math.isfinite(value)


def _require_numeric(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a number"))
        return
    if not _is_finite_numeric(value):
        issues.append(blocker(field_name, f"{field_name} must be a finite number"))


def _require_p_value(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a number"))
        return
    if not _is_finite_numeric(value) or value < 0 or value > 1:
        issues.append(blocker(field_name, f"{field_name} must be between 0 and 1 inclusive"))


def _validate_confidence_interval(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict):
        issues.append(blocker(field_name, f"{field_name} must be a dict"))
        return

    low = value.get("low")
    high = value.get("high")
    before_count = len(issues)
    _require_numeric(f"{field_name}.low", low, issues)
    _require_numeric(f"{field_name}.high", high, issues)
    if len(issues) == before_count and low > high:
        issues.append(blocker(field_name, f"{field_name}.low must be less than or equal to high"))


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _append_json_blocker(
    field_name: str, message: str, issues: list[ValidationIssue]
) -> None:
    if not any(issue.field == field_name for issue in issues):
        issues.append(blocker(field_name, message))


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
                _append_json_blocker(child_field, f"{field_name} keys must be strings", issues)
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
    _append_json_blocker(
        field_name,
        f"{field_name} must contain only JSON-compatible values",
        issues,
    )


def _validate_stat_tests(rows: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(rows, list) or not rows:
        issues.append(blocker("tests", "tests must be a non-empty list"))
        return

    for index, row in enumerate(rows):
        prefix = f"tests[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
        _require_non_empty_string(f"{prefix}.method", _mapping_value(row, "method"), issues)
        _require_non_empty_string(f"{prefix}.target", _mapping_value(row, "target"), issues)
        _require_numeric(f"{prefix}.statistic", _mapping_value(row, "statistic"), issues)
        _require_p_value(f"{prefix}.p_value", _mapping_value(row, "p_value"), issues)
        _validate_confidence_interval(
            f"{prefix}.confidence_interval", _mapping_value(row, "confidence_interval"), issues
        )
        _require_positive_int(f"{prefix}.sample_size", _mapping_value(row, "sample_size"), issues)
        _require_non_empty_string(f"{prefix}.interpretation", _mapping_value(row, "interpretation"), issues)


def _validate_robustness_slices(rows: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(rows, list):
        issues.append(blocker("robustness_slices", "robustness_slices must be a list"))
        return

    for index, row in enumerate(rows):
        prefix = f"robustness_slices[{index}]"
        if not isinstance(row, dict):
            issues.append(blocker(prefix, f"{prefix} must be a dict"))
        _require_non_empty_string(f"{prefix}.slice_name", _mapping_value(row, "slice_name"), issues)
        _require_non_empty_string(f"{prefix}.metric", _mapping_value(row, "metric"), issues)
        _require_numeric(f"{prefix}.value", _mapping_value(row, "value"), issues)
        _require_positive_int(f"{prefix}.sample_size", _mapping_value(row, "sample_size"), issues)


@dataclass(frozen=True)
class StatTestResultSchema:
    schema_version: object
    research_id: object
    tests: object = field(default_factory=list)
    robustness_slices: object = field(default_factory=list)
    multiple_testing_warning: object = ""
    interpretation: object = ""

    @classmethod
    def from_dict(cls, payload: object) -> "StatTestResultSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            tests=_list_or_original(payload.get("tests", [])),
            robustness_slices=_list_or_original(payload.get("robustness_slices", [])),
            multiple_testing_warning=payload.get("multiple_testing_warning", ""),
            interpretation=payload.get("interpretation", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "tests": _copy_sequence(self.tests),
            "robustness_slices": _copy_sequence(self.robustness_slices),
            "multiple_testing_warning": self.multiple_testing_warning,
            "interpretation": self.interpretation,
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []

        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _validate_stat_tests(self.tests, issues)
        _validate_robustness_slices(self.robustness_slices, issues)
        _require_non_empty_string("multiple_testing_warning", self.multiple_testing_warning, issues)
        _require_non_empty_string("interpretation", self.interpretation, issues)
        _validate_json_compatible("tests", self.tests, issues)
        _validate_json_compatible("robustness_slices", self.robustness_slices, issues)

        return ValidationResult(issues)
