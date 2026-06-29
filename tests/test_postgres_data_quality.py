import json
import unittest

from quant_research.data import REQUIRED_FACTOR_INPUT_FIELDS, build_daily_data_quality
from quant_research.schemas import DataQualityCheck


def check_by_name(schema, check_name):
    return next(check for check in schema.checks if check.check_name == check_name)


class PostgresDataQualityBuilderTests(unittest.TestCase):
    def test_empty_rows_returns_valid_schema_and_blocking_rows_present_check(self):
        schema = build_daily_data_quality(
            "research-001",
            [],
            ["000001.SZ", "000002.SZ"],
            "2024-01-01",
            "2024-01-31",
        )

        validation = schema.validate()
        rows_present = check_by_name(schema, "daily_rows_present")
        evidence = json.loads(rows_present.evidence)

        self.assertFalse(validation.has_blockers)
        self.assertFalse(rows_present.passed)
        self.assertEqual(rows_present.severity, "blocker")
        self.assertEqual(rows_present.affected_assets, ["000001.SZ", "000002.SZ"])
        self.assertEqual(rows_present.affected_dates, [])
        self.assertEqual(evidence["row_count"], 0)
        self.assertEqual(evidence["start_date"], "2024-01-01")
        self.assertEqual(evidence["end_date"], "2024-01-31")

    def test_low_coverage_warns_without_blocking(self):
        schema = build_daily_data_quality(
            "research-001",
            [
                {
                    "date": "2024-01-02",
                    "asset_id": "000001.SZ",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "pre_close": 1,
                    "vol": 100,
                    "amount": 200,
                }
            ],
            ["000001.SZ", "000002.SZ"],
            "2024-01-01",
            "2024-01-31",
        )

        coverage = check_by_name(schema, "daily_coverage")
        evidence = json.loads(coverage.evidence)

        self.assertTrue(coverage.passed)
        self.assertEqual(coverage.severity, "warning")
        self.assertEqual(evidence["row_count"], 1)
        self.assertEqual(evidence["asset_count"], 2)
        self.assertEqual(evidence["date_count"], 1)
        self.assertEqual(evidence["coverage"], 0.5)

    def test_incomplete_requested_date_range_warns_even_with_full_observed_coverage(self):
        schema = build_daily_data_quality(
            "research-001",
            [
                {
                    "date": "2024-06-24",
                    "asset_id": "000001.SZ",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "pre_close": 1,
                    "vol": 100,
                    "amount": 200,
                }
            ],
            ["000001.SZ"],
            "2024-01-01",
            "2024-12-31",
        )

        coverage = check_by_name(schema, "daily_coverage")
        evidence = json.loads(coverage.evidence)

        self.assertTrue(coverage.passed)
        self.assertEqual(coverage.severity, "warning")
        self.assertEqual(evidence["row_count"], 1)
        self.assertEqual(evidence["asset_count"], 1)
        self.assertEqual(evidence["date_count"], 1)
        self.assertEqual(evidence["coverage"], 1.0)
        self.assertEqual(evidence["requested_start"], "2024-01-01")
        self.assertEqual(evidence["requested_end"], "2024-12-31")
        self.assertEqual(evidence["actual_start"], "2024-06-24")
        self.assertEqual(evidence["actual_end"], "2024-06-24")

    def test_missing_required_fields_blocks_and_lists_missing_fields(self):
        schema = build_daily_data_quality(
            "research-001",
            [
                {
                    "date": "2024-01-02",
                    "asset_id": "000001.SZ",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": "",
                    "pre_close": 1,
                    "vol": 100,
                }
            ],
            ["000001.SZ"],
            "2024-01-01",
            "2024-01-31",
        )

        required = check_by_name(schema, "daily_required_fields")
        evidence = json.loads(required.evidence)

        self.assertFalse(required.passed)
        self.assertEqual(required.severity, "blocker")
        self.assertEqual(required.affected_dates, ["2024-01-02"])
        self.assertEqual(required.affected_assets, ["000001.SZ"])
        self.assertEqual(evidence["missing_fields"], ["amount", "close"])
        self.assertEqual(evidence["missing_count"], 2)

    def test_duplicate_date_asset_blocks_and_lists_affected_scope(self):
        row = {
            "date": "2024-01-02",
            "asset_id": "000001.SZ",
            "open": 1,
            "high": 2,
            "low": 1,
            "close": 2,
            "pre_close": 1,
            "vol": 100,
            "amount": 200,
        }

        schema = build_daily_data_quality(
            "research-001",
            [row, dict(row)],
            ["000001.SZ"],
            "2024-01-01",
            "2024-01-31",
        )

        duplicate = check_by_name(schema, "daily_duplicate_rows")
        evidence = json.loads(duplicate.evidence)

        self.assertFalse(duplicate.passed)
        self.assertEqual(duplicate.severity, "blocker")
        self.assertEqual(duplicate.affected_dates, ["2024-01-02"])
        self.assertEqual(duplicate.affected_assets, ["000001.SZ"])
        self.assertEqual(evidence["duplicate_count"], 1)

    def test_extra_checks_are_appended_in_given_order(self):
        extra_check = DataQualityCheck.from_dict(
            {
                "check_name": "custom_check",
                "severity": "warning",
                "passed": True,
                "affected_dates": [],
                "affected_assets": [],
                "evidence": "custom evidence",
                "recommendation": "custom recommendation",
            }
        )

        schema = build_daily_data_quality(
            "research-001",
            [],
            [],
            "2024-01-01",
            "2024-01-31",
            extra_checks=[
                {
                    "check_name": "dict_check",
                    "severity": "info",
                    "passed": True,
                    "affected_dates": [],
                    "affected_assets": [],
                    "evidence": "dict evidence",
                    "recommendation": "dict recommendation",
                },
                extra_check,
            ],
        )

        self.assertEqual(
            [check.check_name for check in schema.checks],
            [
                "daily_rows_present",
                "daily_required_fields",
                "daily_duplicate_rows",
                "daily_coverage",
                "dict_check",
                "custom_check",
            ],
        )
        self.assertTrue(schema.validate().passed)

    def test_data_package_exports_quality_builder(self):
        self.assertEqual(
            REQUIRED_FACTOR_INPUT_FIELDS,
            (
                "date",
                "asset_id",
                "open",
                "high",
                "low",
                "close",
                "pre_close",
                "vol",
                "amount",
            ),
        )
        self.assertTrue(callable(build_daily_data_quality))


if __name__ == "__main__":
    unittest.main()
