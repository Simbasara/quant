from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from quant_research.factors import FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.schemas import FactorValueSchema, LookaheadCheck, LookaheadReportSchema, ResearchConfigSchema


class LookaheadGuard:
    def run(
        self,
        config: ResearchConfigSchema,
        factor_input: FactorInputBundle,
        factor_values: FactorValueSchema,
    ) -> LookaheadReportSchema:
        input_rows = [dict(row) for row in factor_input.rows if isinstance(row, Mapping)]
        factor_rows = factor_values.to_dict().get("rows", [])

        checks = [
            self._input_as_of_date_present(input_rows),
            self._input_as_of_date_not_future(input_rows),
            self._reserved_leakage_fields_absent(input_rows),
            self._factor_output_dates_in_window(config, factor_rows),
            self._factor_output_assets_in_input(input_rows, factor_rows),
            self._historical_membership_reconstruction(config),
        ]

        return LookaheadReportSchema(
            schema_version="1.0",
            research_id=config.research_id,
            checks=checks,
        )

    def _input_as_of_date_present(self, rows: list[dict[str, Any]]) -> LookaheadCheck:
        affected_dates: set[str] = set()
        affected_assets: set[str] = set()
        missing_count = 0
        has_unknown_date = False
        has_unknown_asset = False

        for row in rows:
            if _parse_date(row.get("as_of_date")) is None:
                missing_count += 1
                date_recorded = _add_if_string(affected_dates, row.get("date"))
                asset_recorded = _add_if_string(affected_assets, row.get("asset_id"))
                has_unknown_date = has_unknown_date or not date_recorded
                has_unknown_asset = has_unknown_asset or not asset_recorded

        passed = missing_count == 0
        return _blocker_check(
            "input_as_of_date_present",
            missing_count,
            affected_dates,
            affected_assets,
            "All input rows include valid ISO as_of_date."
            if passed
            else _missing_as_of_date_evidence(has_unknown_date, has_unknown_asset),
            "Provide an as_of_date for every input row before factor generation.",
        )

    def _input_as_of_date_not_future(self, rows: list[dict[str, Any]]) -> LookaheadCheck:
        affected_dates: set[str] = set()
        affected_assets: set[str] = set()
        future_count = 0

        for row in rows:
            row_date = _parse_date(row.get("date"))
            as_of_date = _parse_date(row.get("as_of_date"))
            if row_date is not None and as_of_date is not None and as_of_date > row_date:
                future_count += 1
                _add_if_string(affected_dates, row.get("date"))
                _add_if_string(affected_assets, row.get("asset_id"))

        passed = future_count == 0
        return _blocker_check(
            "input_as_of_date_not_future",
            future_count,
            affected_dates,
            affected_assets,
            "All input as_of_date values are on or before the factor date."
            if passed
            else "Input rows include as_of_date after factor date.",
            "Align inputs to data available on or before each factor date.",
        )

    def _reserved_leakage_fields_absent(self, rows: list[dict[str, Any]]) -> LookaheadCheck:
        affected_dates: set[str] = set()
        affected_assets: set[str] = set()
        leaked_fields: set[str] = set()

        for row in rows:
            row_leaks = RESERVED_LEAKAGE_FIELDS.intersection(row)
            if row_leaks:
                leaked_fields.update(row_leaks)
                _add_if_string(affected_dates, row.get("date"))
                _add_if_string(affected_assets, row.get("asset_id"))

        passed = not leaked_fields
        return _check(
            "reserved_leakage_fields_absent",
            "blocker",
            passed,
            affected_dates,
            affected_assets,
            "No reserved leakage fields are present in factor inputs."
            if passed
            else f"Reserved leakage fields found in factor inputs: {', '.join(sorted(leaked_fields))}.",
            "Remove target, label, or future-return fields from factor input bundles.",
        )

    def _factor_output_dates_in_window(
        self,
        config: ResearchConfigSchema,
        rows: object,
    ) -> LookaheadCheck:
        start_date = _parse_date(config.start_date)
        end_date = _parse_date(config.end_date)
        affected_dates: set[str] = set()
        affected_assets: set[str] = set()
        invalid_date_count = 0

        for row in _dict_rows(rows):
            raw_date = row.get("date")
            output_date = _parse_date(raw_date)
            if output_date is None:
                invalid_date_count += 1
                _add_display_value(affected_dates, raw_date)
                _add_if_string(affected_assets, row.get("asset_id"))
                continue
            if start_date is None or end_date is None or output_date < start_date or output_date > end_date:
                affected_dates.add(output_date.isoformat())
                _add_if_string(affected_assets, row.get("asset_id"))

        passed = not affected_dates and invalid_date_count == 0
        return _check(
            "factor_output_dates_in_window",
            "blocker",
            passed,
            affected_dates,
            affected_assets,
            "All factor output dates are valid and inside the configured research window."
            if passed
            else "Factor output dates are invalid or outside configured research window.",
            "Restrict factor outputs to valid dates between config start_date and end_date.",
        )

    def _factor_output_assets_in_input(
        self,
        input_rows: list[dict[str, Any]],
        factor_rows: object,
    ) -> LookaheadCheck:
        input_assets = {asset for row in input_rows if isinstance((asset := row.get("asset_id")), str) and asset}
        affected_dates: set[str] = set()
        affected_assets: set[str] = set()
        invalid_asset_count = 0

        for row in _dict_rows(factor_rows):
            asset = row.get("asset_id")
            if not isinstance(asset, str) or not asset:
                invalid_asset_count += 1
                _add_if_string(affected_dates, row.get("date"))
                continue
            if asset not in input_assets:
                _add_if_string(affected_dates, row.get("date"))
                affected_assets.add(asset)

        passed = not affected_assets and invalid_asset_count == 0
        return _check(
            "factor_output_assets_in_input",
            "blocker",
            passed,
            affected_dates,
            affected_assets,
            "All factor output assets are present in the factor input bundle."
            if passed
            else "Factor output assets are invalid or missing from factor input.",
            "Generate factor values only for assets included in the validated input bundle.",
        )

    def _historical_membership_reconstruction(self, config: ResearchConfigSchema) -> LookaheadCheck:
        if config.universe.get("type") == "index":
            return _check(
                "historical_membership_reconstruction",
                "warning",
                True,
                set(),
                set(),
                "Index universe must avoid current index membership when reconstructing historical samples.",
                "Use point-in-time index constituents when available and document any fallback.",
            )

        return _check(
            "historical_membership_reconstruction",
            "info",
            True,
            set(),
            set(),
            "Universe is not index-based, so index membership reconstruction is not required.",
            "No action required.",
        )


def _check(
    check_name: str,
    severity: str,
    passed: bool,
    affected_dates: set[str],
    affected_assets: set[str],
    evidence: str,
    recommendation: str,
) -> LookaheadCheck:
    return LookaheadCheck(
        check_name=check_name,
        severity=severity,
        passed=passed,
        affected_dates=sorted(affected_dates),
        affected_assets=sorted(affected_assets),
        evidence=evidence,
        recommendation=recommendation,
    )


def _blocker_check(
    check_name: str,
    finding_count: int,
    affected_dates: set[str],
    affected_assets: set[str],
    evidence: str,
    recommendation: str,
) -> LookaheadCheck:
    return _check(
        check_name,
        "blocker",
        finding_count == 0,
        affected_dates,
        affected_assets,
        evidence,
        recommendation,
    )


def _parse_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return None
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _dict_rows(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _missing_as_of_date_evidence(has_unknown_date: bool, has_unknown_asset: bool) -> str:
    evidence = "Input rows have missing as_of_date or invalid ISO as_of_date."
    placeholders = []
    if has_unknown_date:
        placeholders.append("unknown date")
    if has_unknown_asset:
        placeholders.append("unknown asset")
    if placeholders:
        evidence = f"{evidence} Rows include {', '.join(placeholders)} placeholders."
    return evidence


def _add_if_string(values: set[str], value: object) -> bool:
    if isinstance(value, str) and value:
        values.add(value)
        return True
    return False


def _add_display_value(values: set[str], value: object) -> None:
    if isinstance(value, str) and value:
        values.add(value)
    elif value is not None:
        values.add(str(value))
