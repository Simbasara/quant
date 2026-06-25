import unittest
from datetime import date, datetime, timezone

from quant_research.stock_daily import (
    CREATE_FACT_STOCK_DAILY_COMMENTS_SQL,
    CREATE_INGESTION_RUNS_COMMENTS_SQL,
    build_start_ingestion_run_sql,
    build_daily_upsert_sql,
    normalize_tushare_daily_rows,
)


class StockDailyMvpTests(unittest.TestCase):
    def test_normalizes_tushare_daily_rows_for_postgres(self):
        rows = [
            {
                "ts_code": "002594.SZ",
                "trade_date": "20240624",
                "open": 250.1,
                "high": 255.2,
                "low": 249.8,
                "close": 253.0,
                "pre_close": 248.5,
                "change": 4.5,
                "pct_chg": 1.8109,
                "vol": 123456.78,
                "amount": 987654.32,
            }
        ]
        ingested_at = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)

        normalized = normalize_tushare_daily_rows(rows, "batch-1", ingested_at)

        self.assertEqual(len(normalized), 1)
        record = normalized[0]
        self.assertEqual(record["ts_code"], "002594.SZ")
        self.assertEqual(record["trade_date"], "20240624")
        self.assertEqual(record["trade_date_dt"], date(2024, 6, 24))
        self.assertEqual(record["source"], "tushare")
        self.assertEqual(record["source_api"], "daily")
        self.assertEqual(record["sync_batch_id"], "batch-1")
        self.assertEqual(record["ingested_at"], ingested_at)

    def test_rejects_rows_missing_required_daily_fields(self):
        with self.assertRaisesRegex(ValueError, "missing required fields"):
            normalize_tushare_daily_rows(
                [{"ts_code": "002594.SZ", "trade_date": "20240624"}],
                "batch-1",
                datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc),
            )

    def test_daily_upsert_sql_targets_unique_stock_date_key(self):
        sql = build_daily_upsert_sql()

        self.assertIn("INSERT INTO fact_stock_daily", sql)
        self.assertIn("ON CONFLICT (ts_code, trade_date)", sql)
        self.assertIn("DO UPDATE SET", sql)

    def test_ingestion_run_start_sql_uses_caller_supplied_source_api(self):
        sql = build_start_ingestion_run_sql()

        self.assertIn("%(source_api)s", sql)
        self.assertNotIn("'daily'", sql)

    def test_core_daily_tables_have_postgres_comments(self):
        self.assertIn("COMMENT ON TABLE ingestion_runs", CREATE_INGESTION_RUNS_COMMENTS_SQL)
        self.assertIn("COMMENT ON COLUMN ingestion_runs.sync_batch_id", CREATE_INGESTION_RUNS_COMMENTS_SQL)
        self.assertIn("COMMENT ON TABLE fact_stock_daily", CREATE_FACT_STOCK_DAILY_COMMENTS_SQL)
        self.assertIn("COMMENT ON COLUMN fact_stock_daily.trade_date_dt", CREATE_FACT_STOCK_DAILY_COMMENTS_SQL)


if __name__ == "__main__":
    unittest.main()
