from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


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


def _list_or_empty(value: object) -> list[object]:
    return _snapshot(value) if isinstance(value, list) else []


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _require_numeric(field_name: str, value: object, issues: list[ValidationIssue]) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a number"))
        return False
    if isinstance(value, float) and not math.isfinite(value):
        issues.append(blocker(field_name, f"{field_name} must be a finite number"))
        return False
    return True


def _require_bounded_numeric(
    field_name: str,
    value: object,
    minimum: int,
    maximum: int,
    issues: list[ValidationIssue],
) -> None:
    if _require_numeric(field_name, value, issues) and not minimum <= value <= maximum:
        issues.append(blocker(field_name, f"{field_name} must be between {minimum} and {maximum} inclusive"))


def _require_nonnegative_numeric(
    field_name: str, value: object, issues: list[ValidationIssue]
) -> None:
    if _require_numeric(field_name, value, issues) and value < 0:
        issues.append(blocker(field_name, f"{field_name} must be greater than or equal to 0"))


def _require_iso_date(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    parse_iso_date(field_name, value, issues)


def _require_string_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        issues.append(blocker(field_name, f"{field_name} must be a list of strings"))


def _require_positive_integer_list(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value or any(
        isinstance(item, bool) or not isinstance(item, int) or item < 1 for item in value
    ):
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list of positive integers"))


def _require_non_empty_dict(field_name: str, value: object, issues: list[ValidationIssue]) -> dict[str, object]:
    if not isinstance(value, dict) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty dict"))
        return {}
    return value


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


def _validate_summary_metrics(value: object, issues: list[ValidationIssue]) -> None:
    metrics = _require_non_empty_dict("summary_metrics", value, issues)
    for key, metric_value in metrics.items():
        if isinstance(key, str):
            metric_field = f"summary_metrics.{key}" if key else "summary_metrics"
        else:
            key_label = str(key) if isinstance(key, int | float | bool) else "invalid-key"
            metric_field = f"summary_metrics[{key_label}]"
        if not isinstance(key, str) or not key:
            issues.append(blocker(metric_field, "summary_metrics keys must be non-empty strings"))
        _require_numeric(metric_field, metric_value, issues)


def _require_list(field_name: str, value: object, issues: list[ValidationIssue]) -> list[object]:
    if not isinstance(value, list):
        issues.append(blocker(field_name, f"{field_name} must be a list"))
        return []
    return value


def _require_non_empty_list(field_name: str, value: object, issues: list[ValidationIssue]) -> list[object]:
    if not isinstance(value, list) or not value:
        issues.append(blocker(field_name, f"{field_name} must be a non-empty list"))
        return []
    return value


def _validate_ic_rows(field_name: str, rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_non_empty_list(field_name, rows, issues)):
        prefix = f"{field_name}[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_positive_int(f"{prefix}.horizon", _mapping_value(row, "horizon"), issues)
        _require_bounded_numeric(f"{prefix}.value", _mapping_value(row, "value"), -1, 1, issues)
        _require_positive_int(f"{prefix}.sample_size", _mapping_value(row, "sample_size"), issues)


def _validate_group_returns(rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_non_empty_list("group_returns", rows, issues)):
        prefix = f"group_returns[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_positive_int(f"{prefix}.horizon", _mapping_value(row, "horizon"), issues)
        _require_positive_int(f"{prefix}.group", _mapping_value(row, "group"), issues)
        _require_numeric(f"{prefix}.return", _mapping_value(row, "return"), issues)
        _require_positive_int(f"{prefix}.asset_count", _mapping_value(row, "asset_count"), issues)


def _validate_long_short_returns(rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_non_empty_list("long_short_returns", rows, issues)):
        prefix = f"long_short_returns[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_positive_int(f"{prefix}.horizon", _mapping_value(row, "horizon"), issues)
        _require_numeric(f"{prefix}.return", _mapping_value(row, "return"), issues)
        _require_positive_int(f"{prefix}.long_group", _mapping_value(row, "long_group"), issues)
        _require_positive_int(f"{prefix}.short_group", _mapping_value(row, "short_group"), issues)


def _validate_turnover(rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_list("turnover", rows, issues)):
        prefix = f"turnover[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_non_empty_string(f"{prefix}.portfolio", _mapping_value(row, "portfolio"), issues)
        _require_nonnegative_numeric(f"{prefix}.value", _mapping_value(row, "value"), issues)


def _validate_coverage(rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_non_empty_list("coverage", rows, issues)):
        prefix = f"coverage[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_positive_int(f"{prefix}.asset_count", _mapping_value(row, "asset_count"), issues)
        _require_positive_int(f"{prefix}.factor_count", _mapping_value(row, "factor_count"), issues)
        _require_bounded_numeric(f"{prefix}.coverage", _mapping_value(row, "coverage"), 0, 1, issues)


@dataclass(frozen=True)
class BacktestResultSchema:
    schema_version: object
    research_id: object
    factor_name: object
    forward_return_horizons: object = field(default_factory=list)
    ic_series: object = field(default_factory=list)
    rank_ic_series: object = field(default_factory=list)
    summary_metrics: object = field(default_factory=dict)
    group_returns: object = field(default_factory=list)
    long_short_returns: object = field(default_factory=list)
    turnover: object = field(default_factory=list)
    coverage: object = field(default_factory=list)
    assumptions: object = field(default_factory=dict)
    warnings: object = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: object) -> "BacktestResultSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            factor_name=payload.get("factor_name", ""),
            forward_return_horizons=_list_or_empty(payload.get("forward_return_horizons")),
            ic_series=_list_or_empty(payload.get("ic_series")),
            rank_ic_series=_list_or_empty(payload.get("rank_ic_series")),
            summary_metrics=_snapshot(payload.get("summary_metrics", {})),
            group_returns=_list_or_empty(payload.get("group_returns")),
            long_short_returns=_list_or_empty(payload.get("long_short_returns")),
            turnover=_snapshot(payload.get("turnover", [])),
            coverage=_list_or_empty(payload.get("coverage")),
            assumptions=_snapshot(payload.get("assumptions", {})),
            warnings=_snapshot(payload.get("warnings", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "factor_name": self.factor_name,
            "forward_return_horizons": _snapshot(self.forward_return_horizons),
            "ic_series": _snapshot(self.ic_series),
            "rank_ic_series": _snapshot(self.rank_ic_series),
            "summary_metrics": _snapshot(self.summary_metrics),
            "group_returns": _snapshot(self.group_returns),
            "long_short_returns": _snapshot(self.long_short_returns),
            "turnover": _snapshot(self.turnover),
            "coverage": _snapshot(self.coverage),
            "assumptions": _snapshot(self.assumptions),
            "warnings": _snapshot(self.warnings),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []

        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("factor_name", self.factor_name, issues)
        _require_positive_integer_list("forward_return_horizons", self.forward_return_horizons, issues)
        _validate_ic_rows("ic_series", self.ic_series, issues)
        _validate_ic_rows("rank_ic_series", self.rank_ic_series, issues)
        _validate_summary_metrics(self.summary_metrics, issues)
        _validate_group_returns(self.group_returns, issues)
        _validate_long_short_returns(self.long_short_returns, issues)
        _validate_turnover(self.turnover, issues)
        _validate_coverage(self.coverage, issues)

        assumptions = self.assumptions if isinstance(self.assumptions, dict) else {}
        if not isinstance(self.assumptions, dict):
            issues.append(blocker("assumptions", "assumptions must be a dict"))
        _require_non_empty_string("assumptions.price_rule", _mapping_value(assumptions, "price_rule"), issues)
        _require_non_empty_string("assumptions.adjustment", _mapping_value(assumptions, "adjustment"), issues)
        _require_string_list("warnings", self.warnings, issues)
        _validate_json_compatible("forward_return_horizons", self.forward_return_horizons, issues)
        _validate_json_compatible("ic_series", self.ic_series, issues)
        _validate_json_compatible("rank_ic_series", self.rank_ic_series, issues)
        _validate_json_compatible("summary_metrics", self.summary_metrics, issues)
        _validate_json_compatible("group_returns", self.group_returns, issues)
        _validate_json_compatible("long_short_returns", self.long_short_returns, issues)
        _validate_json_compatible("turnover", self.turnover, issues)
        _validate_json_compatible("coverage", self.coverage, issues)
        _validate_json_compatible("assumptions", self.assumptions, issues)
        _validate_json_compatible("warnings", self.warnings, issues)

        return ValidationResult(issues)
