from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string


def _snapshot(value: object) -> object:
    if isinstance(value, dict):
        return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_snapshot(item) for item in value]
    return value


def _list_or_empty(value: object) -> list[object]:
    return _snapshot(value) if isinstance(value, list) else []


def _mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


def _require_positive_finite_number(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        issues.append(blocker(field_name, f"{field_name} must be a positive finite number"))
        return
    if isinstance(value, float) and not math.isfinite(value):
        issues.append(blocker(field_name, f"{field_name} must be a positive finite number"))
        return
    if value <= 0:
        issues.append(blocker(field_name, f"{field_name} must be greater than 0"))


def _validate_calendar(value: object, issues: list[ValidationIssue]) -> list[str]:
    if not isinstance(value, list) or not value:
        issues.append(blocker("calendar_dates", "calendar_dates must be a non-empty list"))
        return []

    parsed: list[str] = []
    for index, item in enumerate(value):
        parsed_date = parse_iso_date(f"calendar_dates[{index}]", item, issues)
        if parsed_date is not None:
            parsed.append(parsed_date.isoformat())

    if parsed != sorted(parsed) or len(set(parsed)) != len(parsed):
        issues.append(blocker("calendar_dates", "calendar_dates must be sorted and unique"))
    return parsed


def _validate_rows(value: object, calendar_dates: set[str], issues: list[ValidationIssue]) -> None:
    if not isinstance(value, list) or not value:
        issues.append(blocker("rows", "rows must be a non-empty list"))
        return
    seen_keys: set[tuple[str, str]] = set()
    for index, row in enumerate(value):
        prefix = f"rows[{index}]"
        parsed_date = parse_iso_date(f"{prefix}.date", _mapping_value(row, "date"), issues)
        asset_id = _mapping_value(row, "asset_id")
        _require_non_empty_string(f"{prefix}.asset_id", asset_id, issues)
        _require_positive_finite_number(f"{prefix}.close", _mapping_value(row, "close"), issues)
        _require_non_empty_string(f"{prefix}.source", _mapping_value(row, "source"), issues)
        _require_non_empty_string(f"{prefix}.sync_batch_id", _mapping_value(row, "sync_batch_id"), issues)

        if parsed_date is None:
            continue
        row_date = parsed_date.isoformat()
        if row_date not in calendar_dates:
            issues.append(blocker(f"{prefix}.date", f"{prefix}.date must be present in calendar_dates"))
        if not isinstance(asset_id, str) or asset_id == "":
            continue
        key = (row_date, asset_id)
        if key in seen_keys:
            issues.append(blocker(prefix, f"duplicate price row for date={row_date}, asset_id={asset_id}"))
        seen_keys.add(key)


@dataclass(frozen=True)
class BacktestPriceSchema:
    schema_version: object
    research_id: object
    start_date: object
    requested_end_date: object
    buffer_end_date: object
    max_horizon: object
    calendar_dates: object = field(default_factory=list)
    rows: object = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: object) -> "BacktestPriceSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            start_date=payload.get("start_date", ""),
            requested_end_date=payload.get("requested_end_date", ""),
            buffer_end_date=payload.get("buffer_end_date", ""),
            max_horizon=payload.get("max_horizon", 0),
            calendar_dates=_list_or_empty(payload.get("calendar_dates")),
            rows=_list_or_empty(payload.get("rows")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "start_date": self.start_date,
            "requested_end_date": self.requested_end_date,
            "buffer_end_date": self.buffer_end_date,
            "max_horizon": self.max_horizon,
            "calendar_dates": _snapshot(self.calendar_dates),
            "rows": _snapshot(self.rows),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        start = parse_iso_date("start_date", self.start_date, issues)
        requested_end = parse_iso_date("requested_end_date", self.requested_end_date, issues)
        buffer_end = parse_iso_date("buffer_end_date", self.buffer_end_date, issues)
        _require_positive_int("max_horizon", self.max_horizon, issues)
        calendar_dates = _validate_calendar(self.calendar_dates, issues)
        calendar_date_set = set(calendar_dates)
        _validate_rows(self.rows, calendar_date_set, issues)

        if start is not None and requested_end is not None and start > requested_end:
            issues.append(blocker("date_range", "start_date must be on or before requested_end_date"))
        if requested_end is not None and buffer_end is not None and buffer_end < requested_end:
            issues.append(blocker("buffer_end_date", "buffer_end_date must be on or after requested_end_date"))
        if requested_end is not None and requested_end.isoformat() not in calendar_date_set:
            issues.append(blocker("requested_end_date", "requested_end_date must be present in calendar_dates"))
        if buffer_end is not None and buffer_end.isoformat() not in calendar_date_set:
            issues.append(blocker("buffer_end_date", "buffer_end_date must be present in calendar_dates"))
        return ValidationResult(tuple(issues))
