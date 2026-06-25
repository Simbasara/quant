import unittest
from datetime import date

from quant_research.ingest_hs300_incremental import (
    build_sync_commands,
    daily_start_date_from_max_trade_date,
    financial_start_date_for_lookback,
)


class Hs300IncrementalSyncTests(unittest.TestCase):
    def test_daily_start_date_uses_next_day_after_existing_max_trade_date(self):
        self.assertEqual(
            daily_start_date_from_max_trade_date("20260625", "20110101", "20260626"),
            "20260626",
        )

    def test_daily_start_date_falls_back_to_default_when_table_is_empty(self):
        self.assertEqual(
            daily_start_date_from_max_trade_date(None, "20110101", "20260626"),
            "20110101",
        )

    def test_daily_start_date_does_not_move_past_end_date(self):
        self.assertEqual(
            daily_start_date_from_max_trade_date("20260626", "20110101", "20260626"),
            "20260626",
        )

    def test_financial_start_date_uses_recent_lookback_window(self):
        self.assertEqual(
            financial_start_date_for_lookback(date(2026, 6, 26), 730, "20110101"),
            "20240626",
        )

    def test_build_sync_commands_runs_daily_then_financial_incremental_jobs(self):
        commands = build_sync_commands(
            python_executable="/repo/.venv/bin/python",
            daily_start_date="20260626",
            financial_start_date="20240626",
            end_date="20260626",
            sleep_seconds=0.1,
            database_url="postgresql://simba@localhost:5432/quant_research",
        )

        self.assertEqual(commands[0][:3], ["/repo/.venv/bin/python", "-m", "quant_research.ingest_hs300_daily"])
        self.assertIn("--start-date", commands[0])
        self.assertIn("20260626", commands[0])
        self.assertEqual(commands[1][:3], ["/repo/.venv/bin/python", "-m", "quant_research.ingest_hs300_financials"])
        self.assertIn("20240626", commands[1])


if __name__ == "__main__":
    unittest.main()
