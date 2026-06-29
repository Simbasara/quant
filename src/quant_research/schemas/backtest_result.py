from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


def _copy_mapping(value: object) -> object:
    return dict(value) if isinstance(value, dict) else value


def _copy_sequence(value: object) -> object:
    return list(value) if isinstance(value, list) else value


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _require_numeric(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a number"))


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
        _require_numeric(f"{prefix}.value", _mapping_value(row, "value"), issues)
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
        _require_numeric(f"{prefix}.value", _mapping_value(row, "value"), issues)


def _validate_coverage(rows: object, issues: list[ValidationIssue]) -> None:
    for index, row in enumerate(_require_non_empty_list("coverage", rows, issues)):
        prefix = f"coverage[{index}]"
        _require_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        _require_positive_int(f"{prefix}.asset_count", _mapping_value(row, "asset_count"), issues)
        _require_positive_int(f"{prefix}.factor_count", _mapping_value(row, "factor_count"), issues)
        _require_numeric(f"{prefix}.coverage", _mapping_value(row, "coverage"), issues)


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
            summary_metrics=_copy_mapping(payload.get("summary_metrics", {})),
            group_returns=_list_or_empty(payload.get("group_returns")),
            long_short_returns=_list_or_empty(payload.get("long_short_returns")),
            turnover=payload.get("turnover", []),
            coverage=_list_or_empty(payload.get("coverage")),
            assumptions=_copy_mapping(payload.get("assumptions", {})),
            warnings=payload.get("warnings", []),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "factor_name": self.factor_name,
            "forward_return_horizons": _copy_sequence(self.forward_return_horizons),
            "ic_series": _copy_sequence(self.ic_series),
            "rank_ic_series": _copy_sequence(self.rank_ic_series),
            "summary_metrics": _copy_mapping(self.summary_metrics),
            "group_returns": _copy_sequence(self.group_returns),
            "long_short_returns": _copy_sequence(self.long_short_returns),
            "turnover": _copy_sequence(self.turnover),
            "coverage": _copy_sequence(self.coverage),
            "assumptions": _copy_mapping(self.assumptions),
            "warnings": _copy_sequence(self.warnings),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []

        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("factor_name", self.factor_name, issues)
        _require_positive_integer_list("forward_return_horizons", self.forward_return_horizons, issues)
        _validate_ic_rows("ic_series", self.ic_series, issues)
        _validate_ic_rows("rank_ic_series", self.rank_ic_series, issues)
        _require_non_empty_dict("summary_metrics", self.summary_metrics, issues)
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

        return ValidationResult(issues)
