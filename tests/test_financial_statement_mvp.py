import unittest
from datetime import date, datetime, timezone

from quant_research.financial_statement import (
    build_financial_statement_comments_sql,
    build_financial_statement_upsert_sql,
    expanded_payload_columns,
    table_name_for_statement_type,
    normalize_financial_statement_rows,
)
from quant_research.tushare_financials import (
    tushare_api_name_for_statement_type,
    tushare_params_for_statement_type,
)


class FinancialStatementMvpTests(unittest.TestCase):
    def test_normalizes_income_statement_row_into_financial_shape(self):
        ingested_at = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)
        rows = [
            {
                "ts_code": "002594.SZ",
                "ann_date": "20260428",
                "f_ann_date": "20260428",
                "end_date": "20260331",
                "report_type": "1",
                "comp_type": "1",
                "total_revenue": 170000000000.0,
                "n_income": 10000000000.0,
            }
        ]

        normalized = normalize_financial_statement_rows("income", rows, "batch-1", ingested_at)

        self.assertEqual(len(normalized), 1)
        record = normalized[0]
        self.assertEqual(record["statement_type"], "income")
        self.assertEqual(record["ts_code"], "002594.SZ")
        self.assertEqual(record["ann_date"], "20260428")
        self.assertEqual(record["ann_date_dt"], date(2026, 4, 28))
        self.assertEqual(record["f_ann_date"], "20260428")
        self.assertEqual(record["end_date"], "20260331")
        self.assertEqual(record["end_date_dt"], date(2026, 3, 31))
        self.assertEqual(record["report_type"], "1")
        self.assertEqual(record["comp_type"], "1")
        self.assertEqual(record["payload"]["total_revenue"], 170000000000.0)
        self.assertEqual(record["source"], "tushare")
        self.assertEqual(record["source_api"], "income")
        self.assertEqual(record["sync_batch_id"], "batch-1")
        self.assertEqual(record["ingested_at"], ingested_at)
        self.assertTrue(record["statement_uid"].startswith("income:002594.SZ:20260331:"))

    def test_rejects_unknown_statement_type(self):
        with self.assertRaisesRegex(ValueError, "unsupported statement_type"):
            normalize_financial_statement_rows(
                "unknown_financial_data",
                [{"ts_code": "002594.SZ", "end_date": "20260331"}],
                "batch-1",
                datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc),
            )

    def test_rejects_rows_without_required_identity_fields(self):
        with self.assertRaisesRegex(ValueError, "missing required fields"):
            normalize_financial_statement_rows(
                "cashflow",
                [{"ts_code": "002594.SZ"}],
                "batch-1",
                datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc),
            )

    def test_financial_statement_upsert_sql_targets_type_specific_table(self):
        sql = build_financial_statement_upsert_sql("income")

        self.assertIn("INSERT INTO fact_income_statement", sql)
        self.assertIn("ON CONFLICT (statement_uid)", sql)
        self.assertIn('"payload" = EXCLUDED."payload"', sql)

    def test_financial_statement_upsert_sql_expands_tushare_payload_fields(self):
        sql = build_financial_statement_upsert_sql("income", ["oth_compr_income", "update_flag"])

        self.assertIn("oth_compr_income", sql)
        self.assertIn("update_flag", sql)
        self.assertIn('"oth_compr_income" = EXCLUDED."oth_compr_income"', sql)

    def test_expanded_payload_columns_excludes_existing_metadata_columns(self):
        rows = [
            {
                "statement_type": "income",
                "ts_code": "002594.SZ",
                "end_date": "20260331",
                "payload": {
                    "ts_code": "002594.SZ",
                    "end_date": "20260331",
                    "oth_compr_income": 111217000.0,
                    "update_flag": "1",
                },
            }
        ]

        self.assertEqual(expanded_payload_columns(rows), ["oth_compr_income", "update_flag"])

    def test_statement_uid_keeps_tushare_update_versions_separate(self):
        ingested_at = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)
        base_row = {
            "ts_code": "002594.SZ",
            "ann_date": "20180830",
            "f_ann_date": "20180830",
            "end_date": "20180630",
            "report_type": "1",
            "comp_type": "1",
            "end_type": "2",
            "total_revenue": 100.0,
        }

        rows = normalize_financial_statement_rows(
            "income",
            [
                {**base_row, "update_flag": "0"},
                {**base_row, "update_flag": "1"},
            ],
            "batch-1",
            ingested_at,
        )

        self.assertNotEqual(rows[0]["statement_uid"], rows[1]["statement_uid"])

    def test_financial_statements_use_vip_tushare_apis(self):
        self.assertEqual(tushare_api_name_for_statement_type("income"), "income_vip")
        self.assertEqual(tushare_api_name_for_statement_type("balancesheet"), "balancesheet_vip")
        self.assertEqual(tushare_api_name_for_statement_type("cashflow"), "cashflow_vip")

    def test_financial_statements_have_separate_postgres_tables(self):
        self.assertEqual(table_name_for_statement_type("income"), "fact_income_statement")
        self.assertEqual(table_name_for_statement_type("balancesheet"), "fact_balance_sheet")
        self.assertEqual(table_name_for_statement_type("cashflow"), "fact_cash_flow")

    def test_additional_financial_tables_have_postgres_tables_and_tushare_apis(self):
        expected = {
            "forecast": ("fact_forecast", "forecast_vip"),
            "express": ("fact_express", "express_vip"),
            "dividend": ("fact_dividend", "dividend"),
            "fina_indicator": ("fact_fina_indicator", "fina_indicator_vip"),
            "fina_audit": ("fact_fina_audit", "fina_audit"),
            "fina_mainbz": ("fact_fina_mainbz", "fina_mainbz"),
            "disclosure_date": ("fact_disclosure_date", "disclosure_date"),
        }

        for statement_type, (table_name, api_name) in expected.items():
            with self.subTest(statement_type=statement_type):
                self.assertEqual(table_name_for_statement_type(statement_type), table_name)
                self.assertEqual(tushare_api_name_for_statement_type(statement_type), api_name)

    def test_statement_uid_keeps_main_business_items_separate(self):
        ingested_at = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)
        base_row = {
            "ts_code": "002594.SZ",
            "ann_date": "20260429",
            "end_date": "20251231",
            "bz_sales": 100.0,
        }

        rows = normalize_financial_statement_rows(
            "fina_mainbz",
            [
                {**base_row, "bz_item": "汽车"},
                {**base_row, "bz_item": "电池"},
            ],
            "batch-1",
            ingested_at,
        )

        self.assertNotEqual(rows[0]["statement_uid"], rows[1]["statement_uid"])

    def test_dividend_and_disclosure_date_fetch_without_start_end_params(self):
        self.assertEqual(
            tushare_params_for_statement_type("dividend", "002594.SZ", "20110101", "20260625"),
            {"ts_code": "002594.SZ"},
        )
        self.assertEqual(
            tushare_params_for_statement_type("disclosure_date", "002594.SZ", "20110101", "20260625"),
            {"ts_code": "002594.SZ"},
        )
        self.assertEqual(
            tushare_params_for_statement_type("income", "002594.SZ", "20110101", "20260625"),
            {"ts_code": "002594.SZ", "start_date": "20110101", "end_date": "20260625"},
        )

    def test_financial_statement_tables_have_core_postgres_comments(self):
        sql = build_financial_statement_comments_sql("income")

        self.assertIn("COMMENT ON TABLE fact_income_statement", sql)
        self.assertIn("COMMENT ON COLUMN fact_income_statement.statement_uid", sql)
        self.assertIn("COMMENT ON COLUMN fact_income_statement.ann_date_dt", sql)
        self.assertIn("COMMENT ON COLUMN fact_income_statement.payload", sql)


if __name__ == "__main__":
    unittest.main()
