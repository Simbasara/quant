import unittest

from quant_research.ingest_hs300_financials import ingest_constituent_financial_rows


class Hs300FinancialIngestTests(unittest.TestCase):
    def test_ingest_constituent_financial_rows_continues_after_single_statement_failure(self):
        calls = []

        def fetch_financial_rows(token, statement_type, ts_code, start_date, end_date):
            calls.append((statement_type, ts_code))
            if statement_type == "balancesheet" and ts_code == "000001.SZ":
                raise RuntimeError("temporary Tushare failure")
            return [
                {
                    "ts_code": ts_code,
                    "ann_date": "20260429",
                    "f_ann_date": "20260429",
                    "end_date": "20260331",
                    "report_type": "1",
                    "comp_type": "1",
                    "end_type": "1",
                    "update_flag": "1",
                    "value": 100.0,
                }
            ]

        written_batches = []

        def upsert_financial_rows(connection, rows):
            written_batches.append(rows)
            return len(rows)

        result = ingest_constituent_financial_rows(
            connection=None,
            token="token",
            constituents=["000001.SZ", "002594.SZ"],
            start_date="20260101",
            end_date="20260625",
            sync_batch_id="batch-1",
            fetch_financial_rows_func=fetch_financial_rows,
            upsert_financial_rows_func=upsert_financial_rows,
        )

        self.assertEqual(result.row_count, 19)
        self.assertEqual(result.statement_counts["income"], 2)
        self.assertEqual(result.statement_counts["balancesheet"], 1)
        self.assertEqual(result.statement_counts["cashflow"], 2)
        self.assertEqual(result.statement_counts["forecast"], 2)
        self.assertEqual(result.statement_counts["disclosure_date"], 2)
        self.assertEqual(
            result.failures,
            {"000001.SZ:balancesheet": "RuntimeError: temporary Tushare failure"},
        )
        self.assertIn(("income", "000001.SZ"), calls)
        self.assertIn(("cashflow", "002594.SZ"), calls)
        self.assertEqual(written_batches[0][0]["statement_type"], "income")


if __name__ == "__main__":
    unittest.main()
