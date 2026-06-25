import unittest
from datetime import datetime, timezone

from quant_research.index_weight import (
    CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL,
    build_index_weight_upsert_sql,
    latest_index_constituents,
    normalize_index_weight_rows,
)
from quant_research.ingest_hs300_daily import ingest_constituent_daily_rows


class Hs300DailyIngestTests(unittest.TestCase):
    def test_latest_index_constituents_uses_latest_trade_date(self):
        rows = [
            {"index_code": "000300.SH", "con_code": "000001.SZ", "trade_date": "20260531", "weight": 1.0},
            {"index_code": "000300.SH", "con_code": "002594.SZ", "trade_date": "20260531", "weight": 2.0},
            {"index_code": "000300.SH", "con_code": "600519.SH", "trade_date": "20260430", "weight": 5.0},
        ]

        constituents = latest_index_constituents(rows)

        self.assertEqual(constituents, ["000001.SZ", "002594.SZ"])

    def test_normalizes_index_weight_rows_for_postgres(self):
        ingested_at = datetime(2026, 6, 25, 12, 0, tzinfo=timezone.utc)
        rows = [
            {"index_code": "000300.SH", "con_code": "002594.SZ", "trade_date": "20260531", "weight": 0.61}
        ]

        normalized = normalize_index_weight_rows(rows, "batch-1", ingested_at)

        self.assertEqual(normalized[0]["index_code"], "000300.SH")
        self.assertEqual(normalized[0]["con_code"], "002594.SZ")
        self.assertEqual(normalized[0]["trade_date"], "20260531")
        self.assertEqual(normalized[0]["source_api"], "index_weight")
        self.assertEqual(normalized[0]["sync_batch_id"], "batch-1")

    def test_index_weight_upsert_sql_uses_index_component_date_key(self):
        sql = build_index_weight_upsert_sql()

        self.assertIn("INSERT INTO dim_index_weight", sql)
        self.assertIn("ON CONFLICT (index_code, con_code, trade_date)", sql)

    def test_index_weight_table_has_core_postgres_comments(self):
        self.assertIn("COMMENT ON TABLE dim_index_weight", CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL)
        self.assertIn("COMMENT ON COLUMN dim_index_weight.con_code", CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL)
        self.assertIn("COMMENT ON COLUMN dim_index_weight.trade_date_dt", CREATE_DIM_INDEX_WEIGHT_COMMENTS_SQL)

    def test_ingest_constituent_daily_rows_continues_after_single_stock_failure(self):
        calls = []

        def fetch_daily_rows(token, ts_code, start_date, end_date):
            calls.append(ts_code)
            if ts_code == "000001.SZ":
                raise RuntimeError("temporary Tushare failure")
            return [
                {
                    "ts_code": ts_code,
                    "trade_date": "20260625",
                    "open": 1.0,
                    "high": 1.1,
                    "low": 0.9,
                    "close": 1.0,
                    "pre_close": 0.99,
                    "change": 0.01,
                    "pct_chg": 1.0,
                    "vol": 100.0,
                    "amount": 1000.0,
                }
            ]

        written_batches = []

        def upsert_daily_rows(connection, rows):
            written_batches.append(rows)
            return len(rows)

        result = ingest_constituent_daily_rows(
            connection=None,
            token="token",
            constituents=["000001.SZ", "002594.SZ"],
            start_date="20260625",
            end_date="20260625",
            sync_batch_id="batch-1",
            fetch_daily_rows_func=fetch_daily_rows,
            upsert_daily_rows_func=upsert_daily_rows,
        )

        self.assertEqual(calls, ["000001.SZ", "002594.SZ"])
        self.assertEqual(result.row_count, 1)
        self.assertEqual(result.failures, {"000001.SZ": "RuntimeError: temporary Tushare failure"})
        self.assertEqual(written_batches[0][0]["ts_code"], "002594.SZ")


if __name__ == "__main__":
    unittest.main()
