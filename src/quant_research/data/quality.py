from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from quant_research.schemas import DataQualityCheck, DataQualitySchema, Severity


REQUIRED_FACTOR_INPUT_FIELDS = (
    "date",
    "asset_id",
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "vol",
    "amount",
)


def build_daily_data_quality(
    research_id: str,
    rows: Iterable[Mapping[str, Any]],
    asset_ids: Iterable[str],
    start_date: str,
    end_date: str,
    extra_checks: Iterable[DataQualityCheck | Mapping[str, Any]] | None = None,
) -> DataQualitySchema:
    rows_list = list(rows or [])
    asset_id_list = list(asset_ids)

    checks: list[dict[str, object]] = [
        _daily_rows_present_check(rows_list, asset_id_list, start_date, end_date),
        _daily_required_fields_check(rows_list),
        _daily_duplicate_rows_check(rows_list),
        _daily_coverage_check(rows_list, asset_id_list, start_date, end_date),
    ]

    if extra_checks:
        checks.extend(_check_to_dict(check) for check in extra_checks)

    return DataQualitySchema.from_dict(
        {
            "schema_version": "1.0",
            "research_id": research_id,
            "checks": checks,
        }
    )


def _daily_rows_present_check(
    rows: list[Mapping[str, Any]],
    asset_ids: list[str],
    start_date: str,
    end_date: str,
) -> dict[str, object]:
    passed = bool(rows)
    return {
        "check_name": "daily_rows_present",
        "severity": Severity.INFO.value if passed else Severity.BLOCKER.value,
        "passed": passed,
        "affected_dates": [],
        "affected_assets": list(asset_ids),
        "evidence": _evidence(
            {
                "row_count": len(rows),
                "start_date": start_date,
                "end_date": end_date,
            }
        ),
        "recommendation": "Ensure the configured universe and date range return daily bar rows before research.",
    }


def _daily_required_fields_check(rows: list[Mapping[str, Any]]) -> dict[str, object]:
    missing_fields: set[str] = set()
    affected_dates: set[str] = set()
    affected_assets: set[str] = set()
    missing_count = 0

    for row in rows:
        row_missing = [
            field
            for field in REQUIRED_FACTOR_INPUT_FIELDS
            if field not in row or row.get(field) in (None, "")
        ]
        if not row_missing:
            continue

        missing_fields.update(row_missing)
        missing_count += len(row_missing)
        _add_scope_value(affected_dates, row.get("date"))
        _add_scope_value(affected_assets, row.get("asset_id"))

    passed = missing_count == 0
    return {
        "check_name": "daily_required_fields",
        "severity": Severity.INFO.value if passed else Severity.BLOCKER.value,
        "passed": passed,
        "affected_dates": sorted(affected_dates),
        "affected_assets": sorted(affected_assets),
        "evidence": _evidence(
            {
                "missing_fields": sorted(missing_fields),
                "missing_count": missing_count,
                "row_count": len(rows),
            }
        ),
        "recommendation": "Backfill or remove rows missing required factor input fields before factor generation.",
    }


def _daily_duplicate_rows_check(rows: list[Mapping[str, Any]]) -> dict[str, object]:
    seen_keys: set[tuple[object, object]] = set()
    affected_dates: set[str] = set()
    affected_assets: set[str] = set()
    duplicate_count = 0

    for row in rows:
        key = (row.get("date"), row.get("asset_id"))
        if key not in seen_keys:
            seen_keys.add(key)
            continue

        duplicate_count += 1
        _add_scope_value(affected_dates, key[0])
        _add_scope_value(affected_assets, key[1])

    passed = duplicate_count == 0
    return {
        "check_name": "daily_duplicate_rows",
        "severity": Severity.INFO.value if passed else Severity.BLOCKER.value,
        "passed": passed,
        "affected_dates": sorted(affected_dates),
        "affected_assets": sorted(affected_assets),
        "evidence": _evidence({"duplicate_count": duplicate_count}),
        "recommendation": "Deduplicate daily bars by date and asset_id before research.",
    }


def _daily_coverage_check(
    rows: list[Mapping[str, Any]],
    asset_ids: list[str],
    start_date: str,
    end_date: str,
) -> dict[str, object]:
    observed_dates = sorted(
        str(row["date"])
        for row in rows
        if row.get("date") not in (None, "")
    )
    unique_observed_dates = sorted(set(observed_dates))
    denominator = max(len(asset_ids) * max(len(unique_observed_dates), 1), 1)
    coverage = len(rows) / denominator
    actual_start = unique_observed_dates[0] if unique_observed_dates else ""
    actual_end = unique_observed_dates[-1] if unique_observed_dates else ""
    incomplete_requested_range = bool(rows) and (
        actual_start > start_date or actual_end < end_date
    )
    low_coverage = bool(rows) and coverage < 0.8

    return {
        "check_name": "daily_coverage",
        "severity": Severity.WARNING.value
        if low_coverage or incomplete_requested_range
        else Severity.INFO.value,
        "passed": True,
        "affected_dates": unique_observed_dates,
        "affected_assets": list(asset_ids),
        "evidence": _evidence(
            {
                "row_count": len(rows),
                "asset_count": len(asset_ids),
                "date_count": len(unique_observed_dates),
                "coverage": coverage,
                "requested_start": start_date,
                "requested_end": end_date,
                "actual_start": actual_start,
                "actual_end": actual_end,
            }
        ),
        "recommendation": "Review low coverage against the intended universe and trading calendar before relying on results.",
    }


def _check_to_dict(check: DataQualityCheck | Mapping[str, Any]) -> dict[str, object]:
    if isinstance(check, DataQualityCheck):
        return check.to_dict()
    if isinstance(check, Mapping):
        return dict(check)
    if hasattr(check, "to_dict"):
        return check.to_dict()
    return DataQualityCheck.from_dict(check).to_dict()


def _add_scope_value(values: set[str], value: object) -> None:
    if value in (None, ""):
        return
    values.add(str(value))


def _evidence(payload: Mapping[str, object]) -> str:
    return json.dumps(dict(payload), sort_keys=True)
