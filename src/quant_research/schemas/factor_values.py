from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker, parse_iso_date
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string

_ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _rows_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _row_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _row_to_dict(row: object) -> dict[str, object]:
    if isinstance(row, FactorValueRow):
        return row.to_dict()
    if isinstance(row, dict):
        return row
    return FactorValueRow.from_dict(row).to_dict()


def _require_numeric(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        issues.append(blocker(field_name, f"{field_name} must be a number"))


def _require_dict(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, dict):
        issues.append(blocker(field_name, f"{field_name} must be a dict"))


def _require_iso_date(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, str) and not _ISO_DATE_PATTERN.match(value):
        issues.append(blocker(field_name, f"{field_name} must be an ISO date"))
        return
    parse_iso_date(field_name, value, issues)


@dataclass(frozen=True)
class FactorValueRow:
    date: object = ""
    asset_id: object = ""
    factor_name: object = ""
    factor_value: object = None
    metadata: object = None
    has_metadata: bool = True

    @classmethod
    def from_dict(cls, payload: object) -> "FactorValueRow":
        if not isinstance(payload, dict):
            return cls(has_metadata=False)
        payload = _payload_or_empty(payload)
        return cls(
            date=payload.get("date", ""),
            asset_id=payload.get("asset_id", ""),
            factor_name=payload.get("factor_name", ""),
            factor_value=payload.get("factor_value"),
            metadata=payload.get("metadata"),
            has_metadata="metadata" in payload,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "date": self.date,
            "asset_id": self.asset_id,
            "factor_name": self.factor_name,
            "factor_value": self.factor_value,
            "metadata": dict(self.metadata) if isinstance(self.metadata, dict) else self.metadata,
        }


@dataclass(frozen=True)
class FactorValueSchema:
    schema_version: object
    research_id: object
    rows: list[FactorValueRow]

    @classmethod
    def from_dict(cls, payload: object) -> "FactorValueSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            rows=[FactorValueRow.from_dict(row) for row in _rows_or_empty(payload.get("rows"))],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "rows": [_row_to_dict(row) for row in self.rows],
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        if not self.rows:
            issues.append(blocker("rows", "rows must be a non-empty list"))
        for index, row in enumerate(self.rows):
            prefix = f"rows[{index}]"
            row_dict = _row_to_dict(row)
            has_metadata = row.has_metadata if isinstance(row, FactorValueRow) else "metadata" in row_dict
            _require_iso_date(f"{prefix}.date", _row_value(row_dict, "date"), issues)
            _require_non_empty_string(f"{prefix}.asset_id", _row_value(row_dict, "asset_id"), issues)
            _require_non_empty_string(f"{prefix}.factor_name", _row_value(row_dict, "factor_name"), issues)
            _require_numeric(f"{prefix}.factor_value", _row_value(row_dict, "factor_value"), issues)
            if not has_metadata:
                issues.append(blocker(f"{prefix}.metadata", f"{prefix}.metadata is required"))
            else:
                _require_dict(f"{prefix}.metadata", _row_value(row_dict, "metadata"), issues)
        return ValidationResult(issues)
