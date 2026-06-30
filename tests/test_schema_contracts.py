import json
import math
import unittest

from quant_research.schemas import Severity, ValidationIssue, ValidationResult
from quant_research.schemas.common import parse_iso_date


class SchemaContractTests(unittest.TestCase):
    def test_validation_result_reports_blockers(self):
        result = ValidationResult(
            issues=[
                ValidationIssue(
                    field="research_id",
                    severity=Severity.BLOCKER,
                    message="research_id is required",
                )
            ]
        )

        self.assertFalse(result.passed)
        self.assertTrue(result.has_blockers)
        self.assertEqual(
            result.to_dict(),
            {
                "passed": False,
                "has_blockers": True,
                "issues": [
                    {
                        "field": "research_id",
                        "severity": "blocker",
                        "message": "research_id is required",
                    }
                ],
            },
        )

    def test_validation_result_passes_without_issues(self):
        result = ValidationResult()

        self.assertTrue(result.passed)
        self.assertFalse(result.has_blockers)
        self.assertEqual(result.to_dict(), {"passed": True, "has_blockers": False, "issues": []})

    def test_parse_iso_date_reports_non_string_values_as_blockers(self):
        issues = []

        parsed = parse_iso_date("start_date", 123, issues)

        self.assertIsNone(parsed)
        self.assertEqual(
            [issue.to_dict() for issue in issues],
            [
                {
                    "field": "start_date",
                    "severity": "blocker",
                    "message": "start_date must be an ISO date",
                }
            ],
        )

    def test_research_config_round_trips_and_validates(self):
        from quant_research.schemas import ResearchConfigSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "research_name": "Five day reversal",
            "hypothesis": "Recent losers mean revert over one week",
            "market": "cn_a",
            "universe": {"type": "index", "value": "000300.SH"},
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "frequency": "1d",
            "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
            "forward_returns": [1, 5, 20],
            "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
            "rebalance": {"frequency": "5d", "groups": 5},
            "neutralization": {"industry": True, "market_cap": False},
        }

        schema = ResearchConfigSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_research_config_blocks_missing_required_fields_and_bad_dates(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "",
                "research_name": "Broken",
                "hypothesis": "",
                "market": "cn_a",
                "universe": {"type": "index", "value": ""},
                "start_date": "2024-12-31",
                "end_date": "2024-01-01",
                "frequency": "1d",
                "factor": {"module": "", "function": "build_factor", "parameters": {}},
                "forward_returns": [],
                "costs": {"commission_bps": 0.0, "slippage_bps": 0.0},
                "rebalance": {"frequency": "5d", "groups": 5},
                "neutralization": {"industry": False, "market_cap": False},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("research_id", fields)
        self.assertIn("hypothesis", fields)
        self.assertIn("universe.value", fields)
        self.assertIn("factor.module", fields)
        self.assertIn("forward_returns", fields)
        self.assertIn("date_range", fields)

    def test_research_config_blocks_missing_rebalance_groups(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "research_name": "Five day reversal",
                "hypothesis": "Recent losers mean revert over one week",
                "market": "cn_a",
                "universe": {"type": "index", "value": "000300.SH"},
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": "1d",
                "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
                "forward_returns": [1, 5, 20],
                "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
                "rebalance": {"frequency": "5d"},
                "neutralization": {"industry": True, "market_cap": False},
            }
        )

        result = schema.validate()

        self.assertTrue(result.has_blockers)
        self.assertIn("rebalance.groups", {issue.field for issue in result.issues})

    def test_research_config_blocks_invalid_rebalance_groups_type_without_raising(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "research_name": "Five day reversal",
                "hypothesis": "Recent losers mean revert over one week",
                "market": "cn_a",
                "universe": {"type": "index", "value": "000300.SH"},
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": "1d",
                "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
                "forward_returns": [1, 5, 20],
                "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
                "rebalance": {"frequency": "5d", "groups": "5"},
                "neutralization": {"industry": True, "market_cap": False},
            }
        )

        result = schema.validate()

        self.assertTrue(result.has_blockers)
        self.assertIn("rebalance.groups", {issue.field for issue in result.issues})

    def test_research_config_blocks_incomplete_required_sections(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "research_name": "Five day reversal",
                "hypothesis": "Recent losers mean revert over one week",
                "market": "cn_a",
                "universe": {"type": "index", "value": "000300.SH"},
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": "1d",
                "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
                "forward_returns": [1, 5, 20],
                "costs": {},
                "rebalance": {"groups": 5},
                "neutralization": {},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("costs.commission_bps", fields)
        self.assertIn("costs.slippage_bps", fields)
        self.assertIn("rebalance.frequency", fields)
        self.assertIn("neutralization.industry", fields)
        self.assertIn("neutralization.market_cap", fields)

    def test_research_config_malformed_sections_validate_without_raising(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "research_name": "Five day reversal",
                "hypothesis": "Recent losers mean revert over one week",
                "market": "cn_a",
                "universe": "bad",
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": "1d",
                "factor": "bad",
                "forward_returns": 5,
                "costs": "bad",
                "rebalance": "bad",
                "neutralization": "bad",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("universe.type", fields)
        self.assertIn("universe.value", fields)
        self.assertIn("factor.module", fields)
        self.assertIn("factor.function", fields)
        self.assertIn("forward_returns", fields)
        self.assertIn("costs.commission_bps", fields)
        self.assertIn("costs.slippage_bps", fields)
        self.assertIn("rebalance.frequency", fields)
        self.assertIn("rebalance.groups", fields)
        self.assertIn("neutralization.industry", fields)
        self.assertIn("neutralization.market_cap", fields)

    def test_research_config_from_dict_accepts_non_dict_roots_without_raising(self):
        from quant_research.schemas import ResearchConfigSchema

        for payload in (None, [], "bad", 3):
            with self.subTest(payload=payload):
                schema = ResearchConfigSchema.from_dict(payload)
                result = schema.validate()

                self.assertTrue(result.has_blockers)

    def test_research_config_direct_malformed_sections_validate_without_raising(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema(
            schema_version="1.0",
            research_id="research-001",
            research_name="Five day reversal",
            hypothesis="Recent losers mean revert over one week",
            market="cn_a",
            universe="bad",
            start_date="2024-01-01",
            end_date="2024-12-31",
            frequency="1d",
            factor="bad",
            forward_returns=5,
            costs="bad",
            rebalance="bad",
            neutralization="bad",
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("universe.type", fields)
        self.assertIn("universe.value", fields)
        self.assertIn("factor.module", fields)
        self.assertIn("factor.function", fields)
        self.assertIn("forward_returns", fields)
        self.assertIn("costs.commission_bps", fields)
        self.assertIn("costs.slippage_bps", fields)
        self.assertIn("rebalance.frequency", fields)
        self.assertIn("rebalance.groups", fields)
        self.assertIn("neutralization.industry", fields)
        self.assertIn("neutralization.market_cap", fields)

    def test_research_config_enforces_strict_scalar_types(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "research_name": "Five day reversal",
                "hypothesis": "Recent losers mean revert over one week",
                "market": "cn_a",
                "universe": {"type": "index", "value": "000300.SH"},
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": "1d",
                "factor": {"module": "factors.reversal", "function": "build_factor", "parameters": {"window": 5}},
                "forward_returns": ["5"],
                "costs": {"commission_bps": "3.0", "slippage_bps": True},
                "rebalance": {"frequency": "5d", "groups": 1.5},
                "neutralization": {"industry": "yes", "market_cap": 0},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("forward_returns", fields)
        self.assertIn("costs.commission_bps", fields)
        self.assertIn("costs.slippage_bps", fields)
        self.assertIn("rebalance.groups", fields)
        self.assertIn("neutralization.industry", fields)
        self.assertIn("neutralization.market_cap", fields)

    def test_research_config_requires_string_fields(self):
        from quant_research.schemas import ResearchConfigSchema

        schema = ResearchConfigSchema.from_dict(
            {
                "schema_version": 1,
                "research_id": True,
                "research_name": ["bad"],
                "hypothesis": {"bad": "value"},
                "market": 3,
                "universe": {"type": False, "value": ["000300.SH"]},
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "frequency": {"bad": "value"},
                "factor": {"module": 5, "function": True, "parameters": {"window": 5}},
                "forward_returns": [1, 5, 20],
                "costs": {"commission_bps": 3.0, "slippage_bps": 5.0},
                "rebalance": {"frequency": 5, "groups": 5},
                "neutralization": {"industry": True, "market_cap": False},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("schema_version", fields)
        self.assertIn("research_id", fields)
        self.assertIn("research_name", fields)
        self.assertIn("hypothesis", fields)
        self.assertIn("market", fields)
        self.assertIn("universe.type", fields)
        self.assertIn("universe.value", fields)
        self.assertIn("frequency", fields)
        self.assertIn("factor.module", fields)
        self.assertIn("factor.function", fields)
        self.assertIn("rebalance.frequency", fields)

    def test_data_quality_schema_validates_check_severity(self):
        from quant_research.schemas import DataQualitySchema

        schema = DataQualitySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "checks": [
                    {
                        "check_name": "missing_close",
                        "severity": "warning",
                        "passed": False,
                        "affected_dates": ["2024-01-02"],
                        "affected_assets": ["000001.SZ"],
                        "evidence": "close missing for one row",
                        "recommendation": "drop or refill row before formal research",
                    }
                ],
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(schema.to_dict()["checks"][0]["severity"], "warning")

    def test_lookahead_report_blocks_invalid_severity(self):
        from quant_research.schemas import LookaheadReportSchema

        schema = LookaheadReportSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "checks": [
                    {
                        "check_name": "future_return_leakage",
                        "severity": "critical",
                        "passed": False,
                        "affected_dates": ["2024-01-02"],
                        "affected_assets": ["000001.SZ"],
                        "evidence": "factor referenced future_return_5d",
                        "recommendation": "remove target return from factor inputs",
                    }
                ],
            }
        )

        result = schema.validate()
        self.assertTrue(result.has_blockers)
        self.assertEqual(result.issues[0].field, "checks[0].severity")

    def test_data_quality_and_lookahead_allow_empty_affected_lists_for_passed_checks(self):
        from quant_research.schemas import DataQualitySchema, LookaheadReportSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "checks": [
                {
                    "check_name": "missing_close",
                    "severity": "info",
                    "passed": True,
                    "affected_dates": [],
                    "affected_assets": [],
                    "evidence": "no missing close values",
                    "recommendation": "no action required",
                }
            ],
        }

        for schema_type in (DataQualitySchema, LookaheadReportSchema):
            with self.subTest(schema_type=schema_type.__name__):
                schema = schema_type.from_dict(payload)

                self.assertTrue(schema.validate().passed)

    def test_data_quality_and_lookahead_from_dict_accept_non_dict_roots_without_raising(self):
        from quant_research.schemas import DataQualitySchema, LookaheadReportSchema

        cases = [(DataQualitySchema, None), (LookaheadReportSchema, "bad")]
        for schema_type, payload in cases:
            with self.subTest(schema_type=schema_type.__name__, payload=payload):
                schema = schema_type.from_dict(payload)
                result = schema.validate()

                self.assertTrue(result.has_blockers)

    def test_data_quality_and_lookahead_malformed_check_items_validate_without_raising(self):
        from quant_research.schemas import DataQualitySchema, LookaheadReportSchema

        for schema_type in (DataQualitySchema, LookaheadReportSchema):
            with self.subTest(schema_type=schema_type.__name__):
                schema = schema_type.from_dict(
                    {
                        "schema_version": "1.0",
                        "research_id": "research-001",
                        "checks": ["bad"],
                    }
                )
                result = schema.validate()
                fields = {issue.field for issue in result.issues}

                self.assertTrue(result.has_blockers)
                self.assertIn("checks[0].check_name", fields)
                self.assertIn("checks[0].severity", fields)
                self.assertIn("checks[0].evidence", fields)
                self.assertIn("checks[0].recommendation", fields)

    def test_data_quality_and_lookahead_enforce_strict_field_types(self):
        from quant_research.schemas import DataQualitySchema, LookaheadReportSchema

        for schema_type in (DataQualitySchema, LookaheadReportSchema):
            with self.subTest(schema_type=schema_type.__name__):
                schema = schema_type.from_dict(
                    {
                        "schema_version": 1,
                        "research_id": True,
                        "checks": [
                            {
                                "check_name": 3,
                                "severity": False,
                                "passed": "no",
                                "affected_dates": ["2024-01-02", ""],
                                "affected_assets": "000001.SZ",
                                "evidence": ["bad"],
                                "recommendation": {"bad": "value"},
                            }
                        ],
                    }
                )
                result = schema.validate()
                fields = {issue.field for issue in result.issues}

                self.assertTrue(result.has_blockers)
                self.assertIn("schema_version", fields)
                self.assertIn("research_id", fields)
                self.assertIn("checks[0].check_name", fields)
                self.assertIn("checks[0].severity", fields)
                self.assertIn("checks[0].passed", fields)
                self.assertIn("checks[0].affected_dates", fields)
                self.assertIn("checks[0].affected_assets", fields)
                self.assertIn("checks[0].evidence", fields)
                self.assertIn("checks[0].recommendation", fields)

    def test_factor_value_schema_requires_standard_matrix_fields(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "factor_name": "reversal_5d",
                        "factor_value": -0.0123,
                        "metadata": {"window": 5},
                    }
                ],
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(schema.to_dict()["rows"][0]["asset_id"], "000001.SZ")

    def test_factor_value_schema_blocks_bad_date_and_missing_asset(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "20240102",
                        "asset_id": "",
                        "factor_name": "reversal_5d",
                        "factor_value": 1.0,
                        "metadata": {},
                    }
                ],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("rows[0].date", fields)
        self.assertIn("rows[0].asset_id", fields)

    def test_factor_value_schema_from_dict_accepts_non_dict_roots_without_raising(self):
        from quant_research.schemas import FactorValueSchema

        for payload in (None, "bad"):
            with self.subTest(payload=payload):
                schema = FactorValueSchema.from_dict(payload)
                result = schema.validate()

                self.assertTrue(result.has_blockers)

    def test_factor_value_schema_requires_non_empty_rows_list(self):
        from quant_research.schemas import FactorValueSchema

        for rows in ([], "bad"):
            with self.subTest(rows=rows):
                schema = FactorValueSchema.from_dict(
                    {
                        "schema_version": "1.0",
                        "research_id": "research-001",
                        "rows": rows,
                    }
                )

                self.assertIn("rows", {issue.field for issue in schema.validate().issues})

    def test_factor_value_schema_malformed_row_items_validate_without_raising(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": ["bad"],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("rows[0].date", fields)
        self.assertIn("rows[0].asset_id", fields)
        self.assertIn("rows[0].factor_name", fields)
        self.assertIn("rows[0].factor_value", fields)
        self.assertIn("rows[0].metadata", fields)

    def test_factor_value_schema_direct_malformed_rows_validate_and_serialize_without_raising(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema(schema_version="1.0", research_id="r1", rows=[{"date": "2024-01-02"}])

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("rows[0].asset_id", fields)
        self.assertIn("rows[0].factor_name", fields)
        self.assertIn("rows[0].factor_value", fields)
        self.assertIn("rows[0].metadata", fields)
        self.assertEqual(schema.to_dict()["rows"][0]["date"], "2024-01-02")

    def test_factor_value_schema_requires_non_empty_string_fields(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "",
                "research_id": True,
                "rows": [
                    {
                        "date": "",
                        "asset_id": 123,
                        "factor_name": "",
                        "factor_value": 1.0,
                        "metadata": {},
                    }
                ],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("schema_version", fields)
        self.assertIn("research_id", fields)
        self.assertIn("rows[0].date", fields)
        self.assertIn("rows[0].asset_id", fields)
        self.assertIn("rows[0].factor_name", fields)

    def test_factor_value_schema_requires_numeric_factor_value(self):
        from quant_research.schemas import FactorValueSchema

        for factor_value in (None, True, "1.0"):
            with self.subTest(factor_value=factor_value):
                schema = FactorValueSchema.from_dict(
                    {
                        "schema_version": "1.0",
                        "research_id": "research-001",
                        "rows": [
                            {
                                "date": "2024-01-02",
                                "asset_id": "000001.SZ",
                                "factor_name": "reversal_5d",
                                "factor_value": factor_value,
                                "metadata": {},
                            }
                        ],
                    }
                )

                self.assertIn("rows[0].factor_value", {issue.field for issue in schema.validate().issues})

    def test_factor_value_schema_requires_metadata_dict(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "factor_name": "reversal_5d",
                        "factor_value": 1.0,
                        "metadata": "bad",
                    }
                ],
            }
        )

        self.assertIn("rows[0].metadata", {issue.field for issue in schema.validate().issues})

    def test_factor_value_schema_requires_metadata_field(self):
        from quant_research.schemas import FactorValueSchema

        schema = FactorValueSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "rows": [
                    {
                        "date": "2024-01-02",
                        "asset_id": "000001.SZ",
                        "factor_name": "reversal_5d",
                        "factor_value": 1.0,
                    }
                ],
            }
        )

        self.assertIn("rows[0].metadata", {issue.field for issue in schema.validate().issues})

    def test_backtest_result_round_trips_and_validates(self):
        from quant_research.schemas import BacktestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "forward_return_horizons": [1, 5, 20],
            "ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.12, "sample_size": 300}
            ],
            "rank_ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
            ],
            "summary_metrics": {"ic_mean_1d": 0.12, "rank_ic_mean_1d": 0.10, "icir_1d": 1.5},
            "group_returns": [
                {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60},
                {"date": "2024-01-02", "horizon": 1, "group": 5, "return": 0.02, "asset_count": 60},
            ],
            "long_short_returns": [
                {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
            ],
            "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": 1.5}],
            "coverage": [{"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}],
            "assumptions": {"price_rule": "close_to_forward_close", "adjustment": "unadjusted"},
            "warnings": ["uses current HS300 membership at or before end_date"],
        }

        schema = BacktestResultSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_backtest_result_blocks_missing_required_content(self):
        from quant_research.schemas import BacktestResultSchema

        schema = BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "",
                "forward_return_horizons": [],
                "ic_series": [],
                "rank_ic_series": "bad",
                "summary_metrics": [],
                "group_returns": [],
                "long_short_returns": [],
                "turnover": "bad",
                "coverage": [],
                "assumptions": {},
                "warnings": "bad",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("factor_name", fields)
        self.assertIn("forward_return_horizons", fields)
        self.assertIn("ic_series", fields)
        self.assertIn("rank_ic_series", fields)
        self.assertIn("summary_metrics", fields)
        self.assertIn("group_returns", fields)
        self.assertIn("long_short_returns", fields)
        self.assertIn("turnover", fields)
        self.assertIn("coverage", fields)
        self.assertIn("assumptions.price_rule", fields)
        self.assertIn("warnings", fields)

    def test_backtest_result_blocks_malformed_turnover_rows(self):
        from quant_research.schemas import BacktestResultSchema

        schema = BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "forward_return_horizons": [1],
                "ic_series": [
                    {"date": "2024-01-02", "horizon": 1, "value": 0.12, "sample_size": 300}
                ],
                "rank_ic_series": [
                    {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
                ],
                "summary_metrics": {"ic_mean_1d": 0.12},
                "group_returns": [
                    {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60}
                ],
                "long_short_returns": [
                    {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
                ],
                "turnover": [{"date": "not-a-date", "portfolio": "", "value": "bad"}],
                "coverage": [{"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}],
                "assumptions": {"price_rule": "close_to_forward_close", "adjustment": "unadjusted"},
                "warnings": [],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}

        self.assertIn("turnover[0].date", fields)
        self.assertIn("turnover[0].portfolio", fields)
        self.assertIn("turnover[0].value", fields)

    def test_backtest_result_blocks_non_finite_and_out_of_range_numeric_results(self):
        from quant_research.schemas import BacktestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "forward_return_horizons": [1],
            "ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": math.nan, "sample_size": 300}
            ],
            "rank_ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 1.01, "sample_size": 300}
            ],
            "summary_metrics": {"": 0.12, "icir_1d": math.inf, "bool_metric": True},
            "group_returns": [
                {"date": "2024-01-02", "horizon": 1, "group": 1, "return": math.inf, "asset_count": 60}
            ],
            "long_short_returns": [
                {
                    "date": "2024-01-02",
                    "horizon": 1,
                    "return": math.nan,
                    "long_group": 5,
                    "short_group": 1,
                }
            ],
            "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": -0.01}],
            "coverage": [
                {"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": -0.01}
            ],
            "assumptions": {"price_rule": "close_to_forward_close", "adjustment": "unadjusted"},
            "warnings": [],
        }

        result = BacktestResultSchema.from_dict(payload).validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertTrue(
            {
                "ic_series[0].value",
                "rank_ic_series[0].value",
                "summary_metrics",
                "summary_metrics.icir_1d",
                "summary_metrics.bool_metric",
                "group_returns[0].return",
                "long_short_returns[0].return",
                "turnover[0].value",
                "coverage[0].coverage",
            }.issubset(fields)
        )

        invalid_key_result = BacktestResultSchema.from_dict(
            {**payload, "summary_metrics": {1: object()}}
        ).validate()
        invalid_key_issues = [
            issue for issue in invalid_key_result.issues if issue.field == "summary_metrics[1]"
        ]
        self.assertEqual(len(invalid_key_issues), 2)

    def test_backtest_result_recursively_snapshots_input_and_serialized_values(self):
        from quant_research.schemas import BacktestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "forward_return_horizons": [1],
            "ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.12, "sample_size": 300}
            ],
            "rank_ic_series": [
                {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
            ],
            "summary_metrics": {"ic_mean_1d": 0.12},
            "group_returns": [
                {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60}
            ],
            "long_short_returns": [
                {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
            ],
            "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": 0.25}],
            "coverage": [{"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}],
            "assumptions": {
                "price_rule": "close_to_forward_close",
                "adjustment": "unadjusted",
                "execution": {"venues": ["primary"]},
            },
            "warnings": ["warning-1"],
        }

        schema = BacktestResultSchema.from_dict(payload)
        payload["ic_series"][0]["value"] = 0.99
        payload["turnover"][0]["value"] = 0.75
        payload["assumptions"]["execution"]["venues"].append("future")
        payload["warnings"].append("warning-2")

        serialized = schema.to_dict()
        self.assertEqual(serialized["ic_series"][0]["value"], 0.12)
        self.assertEqual(serialized["turnover"][0]["value"], 0.25)
        self.assertEqual(serialized["assumptions"]["execution"]["venues"], ["primary"])
        self.assertEqual(serialized["warnings"], ["warning-1"])

        serialized["ic_series"][0]["value"] = -0.99
        serialized["turnover"][0]["value"] = 0.5
        serialized["assumptions"]["execution"]["venues"].append("secondary")
        serialized["warnings"].append("warning-3")

        next_serialized = schema.to_dict()
        self.assertEqual(next_serialized["ic_series"][0]["value"], 0.12)
        self.assertEqual(next_serialized["turnover"][0]["value"], 0.25)
        self.assertEqual(next_serialized["assumptions"]["execution"]["venues"], ["primary"])
        self.assertEqual(next_serialized["warnings"], ["warning-1"])

    def test_backtest_result_blocks_cyclic_containers_without_recreating_the_cycle(self):
        from quant_research.schemas import BacktestResultSchema

        execution_steps = []
        execution_steps.append(execution_steps)
        schema = BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "forward_return_horizons": [1],
                "ic_series": [
                    {"date": "2024-01-02", "horizon": 1, "value": 0.12, "sample_size": 300}
                ],
                "rank_ic_series": [
                    {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
                ],
                "summary_metrics": {"ic_mean_1d": 0.12},
                "group_returns": [
                    {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60}
                ],
                "long_short_returns": [
                    {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
                ],
                "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": 1.5}],
                "coverage": [
                    {"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}
                ],
                "assumptions": {
                    "price_rule": "close_to_forward_close",
                    "adjustment": "unadjusted",
                    "execution_steps": execution_steps,
                },
                "warnings": [],
            }
        )

        cycle_issues = [
            issue
            for issue in schema.validate().issues
            if issue.field == "assumptions.execution_steps[0]"
        ]
        serialized = schema.to_dict()

        self.assertEqual(len(cycle_issues), 1)
        self.assertIn("cyclic", cycle_issues[0].message)
        self.assertIsNot(
            serialized["assumptions"]["execution_steps"][0],
            serialized["assumptions"]["execution_steps"],
        )

        summary_metrics = {}
        summary_metrics["self"] = summary_metrics
        summary_cycle_schema = BacktestResultSchema.from_dict(
            {
                **serialized,
                "summary_metrics": summary_metrics,
                "assumptions": {
                    "price_rule": "close_to_forward_close",
                    "adjustment": "unadjusted",
                },
            }
        )
        summary_cycle_issues = [
            issue
            for issue in summary_cycle_schema.validate().issues
            if issue.field == "summary_metrics.self" and "cyclic" in issue.message
        ]
        self.assertEqual(len(summary_cycle_issues), 1)

    def test_backtest_result_blocks_non_json_nested_values_with_useful_paths(self):
        from quant_research.schemas import BacktestResultSchema

        schema = BacktestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "forward_return_horizons": [1],
                "ic_series": [
                    {
                        "date": "2024-01-02",
                        "horizon": 1,
                        "value": 0.12,
                        "sample_size": 300,
                        "metadata": {"source": object()},
                    }
                ],
                "rank_ic_series": [
                    {"date": "2024-01-02", "horizon": 1, "value": 0.10, "sample_size": 300}
                ],
                "summary_metrics": {"ic_mean_1d": 0.12},
                "group_returns": [
                    {"date": "2024-01-02", "horizon": 1, "group": 1, "return": -0.01, "asset_count": 60}
                ],
                "long_short_returns": [
                    {"date": "2024-01-02", "horizon": 1, "return": 0.03, "long_group": 5, "short_group": 1}
                ],
                "turnover": [{"date": "2024-01-03", "portfolio": "long_short", "value": 1.5}],
                "coverage": [
                    {"date": "2024-01-02", "asset_count": 300, "factor_count": 298, "coverage": 0.9933}
                ],
                "assumptions": {
                    "price_rule": "close_to_forward_close",
                    "adjustment": "unadjusted",
                    "execution": {1: "primary"},
                },
                "warnings": ["known limitation", math.inf],
            }
        )

        fields = {issue.field for issue in schema.validate().issues}

        self.assertTrue(
            {
                "ic_series[0].metadata.source",
                "assumptions.execution[1]",
                "warnings[1]",
            }.issubset(fields)
        )

    def test_report_manifest_links_research_artifacts(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                },
                "summary": {"recommendation": "candidate"},
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertEqual(
            schema.to_dict()["artifact_paths"]["lookahead_report"],
            "artifacts/research-001/lookahead_report.json",
        )

    def test_report_manifest_blocks_missing_required_paths(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "",
                "config_path": "",
                "artifact_paths": {},
                "summary": {},
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("markdown_path", fields)
        self.assertIn("config_path", fields)
        self.assertIn("artifact_paths.data_quality", fields)
        self.assertIn("artifact_paths.factor_values", fields)
        self.assertIn("artifact_paths.lookahead_report", fields)

    def test_report_manifest_from_dict_accepts_non_dict_roots_without_raising(self):
        from quant_research.schemas import ReportManifestSchema

        for payload in (None, "bad"):
            with self.subTest(payload=payload):
                schema = ReportManifestSchema.from_dict(payload)
                result = schema.validate()

                self.assertTrue(result.has_blockers)

    def test_report_manifest_validates_required_string_fields(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "",
                "research_id": None,
                "markdown_path": 1,
                "config_path": [],
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                },
                "summary": {},
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("schema_version", fields)
        self.assertIn("research_id", fields)
        self.assertIn("markdown_path", fields)
        self.assertIn("config_path", fields)

    def test_report_manifest_validates_artifact_paths_shape(self):
        from quant_research.schemas import ReportManifestSchema

        malformed_root = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": "bad",
                "summary": {},
            }
        )
        missing_values = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "",
                    "factor_values": None,
                    "lookahead_report": [],
                },
                "summary": {},
            }
        )

        self.assertIn("artifact_paths", {issue.field for issue in malformed_root.validate().issues})
        fields = {issue.field for issue in missing_values.validate().issues}
        self.assertIn("artifact_paths.data_quality", fields)
        self.assertIn("artifact_paths.factor_values", fields)
        self.assertIn("artifact_paths.lookahead_report", fields)

    def test_report_manifest_validates_extra_artifact_path_values(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                    "chart_ic": [],
                    "report_html": "",
                },
                "summary": {},
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("artifact_paths.chart_ic", fields)
        self.assertIn("artifact_paths.report_html", fields)

    def test_report_manifest_validates_extra_artifact_path_keys(self):
        from quant_research.schemas import ReportManifestSchema

        schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                    "": "artifacts/research-001/chart_ic.png",
                    False: "artifacts/research-001/report.html",
                },
                "summary": {},
            }
        )

        fields = {issue.field for issue in schema.validate().issues}
        self.assertIn("artifact_paths.<key>", fields)

    def test_report_manifest_malformed_summary_validate_and_serialize_without_raising(self):
        from quant_research.schemas import ReportManifestSchema

        from_dict_schema = ReportManifestSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "markdown_path": "artifacts/research-001/research_report.md",
                "config_path": "artifacts/research-001/research_config.yaml",
                "artifact_paths": {
                    "data_quality": "artifacts/research-001/data_quality.json",
                    "factor_values": "artifacts/research-001/factor_values.parquet",
                    "lookahead_report": "artifacts/research-001/lookahead_report.json",
                },
                "summary": "bad",
            }
        )
        direct_schema = ReportManifestSchema(
            schema_version="1.0",
            research_id="research-001",
            markdown_path="artifacts/research-001/research_report.md",
            config_path="artifacts/research-001/research_config.yaml",
            artifact_paths="bad",
            summary="bad",
        )

        self.assertIn("summary", {issue.field for issue in from_dict_schema.validate().issues})
        fields = {issue.field for issue in direct_schema.validate().issues}
        self.assertIn("artifact_paths", fields)
        self.assertIn("summary", fields)
        self.assertEqual(direct_schema.to_dict()["artifact_paths"], "bad")
        self.assertEqual(direct_schema.to_dict()["summary"], "bad")

    def test_stat_test_result_round_trips_and_validates(self):
        from quant_research.schemas import StatTestResultSchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "tests": [
                {
                    "method": "ic_mean_t_test",
                    "target": "ic_1d",
                    "statistic": 2.4,
                    "p_value": 0.02,
                    "confidence_interval": {"low": 0.01, "high": 0.05},
                    "sample_size": 240,
                    "interpretation": "IC mean is positive with first-pass statistical significance.",
                }
            ],
            "robustness_slices": [
                {"slice_name": "year_2024", "metric": "ic_mean_1d", "value": 0.03, "sample_size": 240}
            ],
            "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
            "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
        }

        schema = StatTestResultSchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_stat_test_result_blocks_malformed_tests(self):
        from quant_research.schemas import StatTestResultSchema

        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [{"method": "", "target": "", "statistic": "bad", "sample_size": 0}],
                "robustness_slices": "bad",
                "multiple_testing_warning": "",
                "interpretation": "",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].method", fields)
        self.assertIn("tests[0].target", fields)
        self.assertIn("tests[0].statistic", fields)
        self.assertIn("tests[0].p_value", fields)
        self.assertIn("tests[0].confidence_interval", fields)
        self.assertIn("tests[0].sample_size", fields)
        self.assertIn("robustness_slices", fields)
        self.assertIn("multiple_testing_warning", fields)
        self.assertIn("interpretation", fields)

    def test_stat_test_result_blocks_non_finite_and_out_of_range_values(self):
        import math

        from quant_research.schemas import StatTestResultSchema

        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [
                    {
                        "method": "ic_mean_t_test",
                        "target": "ic_1d",
                        "statistic": math.nan,
                        "p_value": 2,
                        "confidence_interval": {"low": 0.01, "high": 0.05},
                        "sample_size": 240,
                        "interpretation": "Invalid numeric payload should be blocked.",
                    },
                    {
                        "method": "rank_ic_t_test",
                        "target": "rank_ic_1d",
                        "statistic": math.inf,
                        "p_value": math.inf,
                        "confidence_interval": {"low": 0.01, "high": 0.05},
                        "sample_size": 240,
                        "interpretation": "Invalid finite checks should be blocked.",
                    },
                ],
                "robustness_slices": [
                    {"slice_name": "year_2024", "metric": "ic_mean_1d", "value": math.inf, "sample_size": 240}
                ],
                "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
                "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].statistic", fields)
        self.assertIn("tests[0].p_value", fields)
        self.assertIn("tests[1].statistic", fields)
        self.assertIn("tests[1].p_value", fields)
        self.assertIn("robustness_slices[0].value", fields)

    def test_stat_test_result_blocks_unrepresentable_large_integers_without_raising(self):
        from quant_research.schemas import StatTestResultSchema

        huge_integer = 10**1000
        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [
                    {
                        "method": "ic_mean_t_test",
                        "target": "ic_1d",
                        "statistic": huge_integer,
                        "p_value": huge_integer,
                        "confidence_interval": {"low": -huge_integer, "high": huge_integer},
                        "sample_size": 240,
                        "interpretation": "Unrepresentable integers should be blocked, not raised.",
                    }
                ],
                "robustness_slices": [
                    {
                        "slice_name": "year_2024",
                        "metric": "ic_mean_1d",
                        "value": huge_integer,
                        "sample_size": 240,
                    }
                ],
                "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
                "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].statistic", fields)
        self.assertIn("tests[0].p_value", fields)
        self.assertIn("tests[0].confidence_interval.low", fields)
        self.assertIn("tests[0].confidence_interval.high", fields)
        self.assertIn("robustness_slices[0].value", fields)

    def test_stat_test_result_blocks_non_json_extra_fields_without_raising(self):
        from quant_research.schemas import StatTestResultSchema

        cyclic_test = {
            "method": "rank_ic_t_test",
            "target": "rank_ic_1d",
            "statistic": 1.1,
            "p_value": 0.2,
            "confidence_interval": {"low": 0, "high": 1},
            "sample_size": 240,
            "interpretation": "Cyclic evidence should be blocked before artifact write.",
        }
        cyclic_test["evidence"] = cyclic_test
        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [
                    {
                        "method": "ic_mean_t_test",
                        "target": "ic_1d",
                        "statistic": 1.0,
                        "p_value": 0.1,
                        "confidence_interval": {"low": 0, "high": 1},
                        "sample_size": 240,
                        "interpretation": "Object evidence should be blocked before artifact write.",
                        "evidence": object(),
                    },
                    cyclic_test,
                ],
                "robustness_slices": [
                    {
                        "slice_name": "year_2024",
                        "metric": "ic_mean_1d",
                        "value": 1.0,
                        "sample_size": 240,
                        "evidence": object(),
                    }
                ],
                "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
                "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].evidence", fields)
        self.assertIn("tests[1].evidence", fields)
        self.assertIn("robustness_slices[0].evidence", fields)

    def test_stat_test_result_allows_finite_integer_numeric_values(self):
        from quant_research.schemas import StatTestResultSchema

        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [
                    {
                        "method": "ic_mean_t_test",
                        "target": "ic_1d",
                        "statistic": 1,
                        "p_value": 1,
                        "confidence_interval": {"low": 0, "high": 1},
                        "sample_size": 240,
                        "interpretation": "Finite integer numerics remain valid.",
                    }
                ],
                "robustness_slices": [
                    {"slice_name": "year_2024", "metric": "ic_mean_1d", "value": 1, "sample_size": 240}
                ],
                "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
                "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
            }
        )

        result = schema.validate()

        self.assertTrue(result.passed)

    def test_stat_test_result_blocks_malformed_confidence_intervals(self):
        import math

        from quant_research.schemas import StatTestResultSchema

        schema = StatTestResultSchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "tests": [
                    {
                        "method": "ic_mean_t_test",
                        "target": "ic_1d",
                        "statistic": 2.4,
                        "p_value": 0.02,
                        "confidence_interval": "bad",
                        "sample_size": 240,
                        "interpretation": "Confidence interval must be a dict.",
                    },
                    {
                        "method": "rank_ic_t_test",
                        "target": "rank_ic_1d",
                        "statistic": 2.1,
                        "p_value": 0.03,
                        "confidence_interval": {},
                        "sample_size": 240,
                        "interpretation": "Confidence interval bounds are required.",
                    },
                    {
                        "method": "long_short_t_test",
                        "target": "long_short_1d",
                        "statistic": 1.9,
                        "p_value": 0.04,
                        "confidence_interval": {"low": math.nan, "high": math.inf},
                        "sample_size": 240,
                        "interpretation": "Confidence interval bounds must be finite.",
                    },
                    {
                        "method": "monotonicity_test",
                        "target": "group_returns_1d",
                        "statistic": 1.7,
                        "p_value": 0.05,
                        "confidence_interval": {"low": 0.05, "high": 0.01},
                        "sample_size": 240,
                        "interpretation": "Confidence interval low must not exceed high.",
                    },
                ],
                "robustness_slices": [
                    {"slice_name": "year_2024", "metric": "ic_mean_1d", "value": 0.03, "sample_size": 240}
                ],
                "multiple_testing_warning": "Single-factor run; record repeated trials separately before approval.",
                "interpretation": "Candidate requires review; statistical significance is not a trading guarantee.",
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("tests[0].confidence_interval", fields)
        self.assertIn("tests[1].confidence_interval.low", fields)
        self.assertIn("tests[1].confidence_interval.high", fields)
        self.assertIn("tests[2].confidence_interval.low", fields)
        self.assertIn("tests[2].confidence_interval.high", fields)
        self.assertIn("tests[3].confidence_interval", fields)

    def test_factor_registry_round_trips_and_validates_candidate(self):
        from quant_research.schemas import FactorRegistrySchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "factor_version": "v1",
            "status": "candidate",
            "definition": {"module": "tests.fixtures.sample_factors", "function": "close_to_open_return"},
            "dependencies": {"fields": ["open", "close"], "source": "postgres.fact_stock_daily"},
            "quality_summary": {"coverage": 0.99},
            "backtest_summary": {"ic_mean_1d": 0.03},
            "stat_summary": {"ic_t_test_p_value": 0.02},
            "review": {"reviewer": "", "decision": "pending", "notes": "candidate requires human review"},
        }

        schema = FactorRegistrySchema.from_dict(payload)
        result = schema.validate()

        self.assertTrue(result.passed)
        self.assertEqual(schema.to_dict(), payload)

    def test_factor_registry_blocks_approved_without_review_and_bad_status(self):
        from quant_research.schemas import FactorRegistrySchema

        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "approved",
                "definition": {},
                "dependencies": {},
                "quality_summary": {},
                "backtest_summary": {},
                "stat_summary": {},
                "review": {"reviewer": "", "decision": "pending", "notes": ""},
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertIn("status", fields)
        self.assertIn("definition", fields)
        self.assertIn("dependencies", fields)
        self.assertIn("quality_summary", fields)
        self.assertIn("backtest_summary", fields)
        self.assertIn("stat_summary", fields)
        self.assertIn("review.notes", fields)

    def test_factor_registry_snapshots_nested_input_mapping_values(self):
        from quant_research.schemas import FactorRegistrySchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "factor_version": "v1",
            "status": "candidate",
            "definition": {"parameters": {"window": 5}},
            "dependencies": {"fields": ["open", "close"], "source": "postgres.fact_stock_daily"},
            "quality_summary": {"coverage": 0.99},
            "backtest_summary": {"ic_mean_1d": 0.03},
            "stat_summary": {"ic_t_test_p_value": 0.02},
            "review": {"reviewer": "", "decision": "pending", "notes": "candidate requires human review"},
        }

        schema = FactorRegistrySchema.from_dict(payload)
        payload["dependencies"]["fields"].append("future_return")
        payload["definition"]["parameters"]["window"] = 20

        serialized = schema.to_dict()
        self.assertEqual(serialized["dependencies"]["fields"], ["open", "close"])
        self.assertEqual(serialized["definition"]["parameters"]["window"], 5)

    def test_factor_registry_to_dict_returns_nested_snapshot_values(self):
        from quant_research.schemas import FactorRegistrySchema

        payload = {
            "schema_version": "1.0",
            "research_id": "research-001",
            "factor_name": "close_to_open_return",
            "factor_version": "v1",
            "status": "candidate",
            "definition": {"parameters": {"window": 5}},
            "dependencies": {"fields": ["open", "close"], "source": "postgres.fact_stock_daily"},
            "quality_summary": {"coverage": 0.99},
            "backtest_summary": {"ic_mean_1d": 0.03},
            "stat_summary": {"ic_t_test_p_value": 0.02},
            "review": {"reviewer": "", "decision": "pending", "notes": "candidate requires human review"},
        }

        schema = FactorRegistrySchema.from_dict(payload)
        serialized = schema.to_dict()
        serialized["dependencies"]["fields"].append("future_return")
        serialized["definition"]["parameters"]["window"] = 20

        next_serialized = schema.to_dict()
        self.assertEqual(next_serialized["dependencies"]["fields"], ["open", "close"])
        self.assertEqual(next_serialized["definition"]["parameters"]["window"], 5)

    def test_factor_registry_blocks_approved_review_decision(self):
        from quant_research.schemas import FactorRegistrySchema

        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "candidate",
                "definition": {"module": "tests.fixtures.sample_factors", "function": "close_to_open_return"},
                "dependencies": {"fields": ["open", "close"], "source": "postgres.fact_stock_daily"},
                "quality_summary": {"coverage": 0.99},
                "backtest_summary": {"ic_mean_1d": 0.03},
                "stat_summary": {"ic_t_test_p_value": 0.02},
                "review": {"reviewer": "lead", "decision": "approved", "notes": "do not allow through this schema"},
            }
        )

        result = schema.validate()

        self.assertTrue(result.has_blockers)
        self.assertIn("review.decision", {issue.field for issue in result.issues})

    def test_factor_registry_blocks_non_json_values_with_useful_paths(self):
        from quant_research.schemas import FactorRegistrySchema

        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "candidate",
                "definition": {"parameters": [5, object()]},
                "dependencies": {"fields": {1: "open"}},
                "quality_summary": {"coverage": math.nan},
                "backtest_summary": {"ic_mean_1d": math.inf},
                "stat_summary": {"ic_t_test_p_value": -math.inf},
                "review": {
                    "reviewer": "",
                    "decision": "pending",
                    "notes": "candidate requires human review",
                    "evidence": object(),
                },
            }
        )

        result = schema.validate()
        fields = {issue.field for issue in result.issues}

        self.assertTrue(result.has_blockers)
        self.assertTrue(
            {
                "definition.parameters[1]",
                "dependencies.fields[1]",
                "quality_summary.coverage",
                "backtest_summary.ic_mean_1d",
                "stat_summary.ic_t_test_p_value",
                "review.evidence",
            }.issubset(fields)
        )

    def test_factor_registry_blocks_cyclic_containers_without_recreating_the_cycle(self):
        from quant_research.schemas import FactorRegistrySchema

        parameters = {}
        parameters["self"] = parameters
        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "candidate",
                "definition": {"parameters": parameters},
                "dependencies": {"fields": ["open", "close"]},
                "quality_summary": {"coverage": 0.99},
                "backtest_summary": {"ic_mean_1d": 0.03},
                "stat_summary": {"ic_t_test_p_value": 0.02},
                "review": {"reviewer": "", "decision": "pending", "notes": "human review required"},
            }
        )

        cycle_issues = [
            issue
            for issue in schema.validate().issues
            if issue.field == "definition.parameters.self"
        ]
        serialized = schema.to_dict()

        self.assertEqual(len(cycle_issues), 1)
        self.assertIn("cyclic", cycle_issues[0].message)
        self.assertIsNot(
            serialized["definition"]["parameters"]["self"],
            serialized["definition"]["parameters"],
        )

    def test_valid_factor_registry_payload_is_json_serializable(self):
        from quant_research.schemas import FactorRegistrySchema

        schema = FactorRegistrySchema.from_dict(
            {
                "schema_version": "1.0",
                "research_id": "research-001",
                "factor_name": "close_to_open_return",
                "factor_version": "v1",
                "status": "candidate",
                "definition": {"parameters": {"window": 5, "winsorize": None}},
                "dependencies": {"fields": ["open", "close"], "point_in_time": True},
                "quality_summary": {"coverage": 0.99},
                "backtest_summary": {"ic_mean_1d": 0.03},
                "stat_summary": {"ic_t_test_p_value": 0.02},
                "review": {"reviewer": "", "decision": "pending", "notes": "human review required"},
            }
        )

        self.assertTrue(schema.validate().passed)
        self.assertIsInstance(json.dumps(schema.to_dict()), str)


if __name__ == "__main__":
    unittest.main()
