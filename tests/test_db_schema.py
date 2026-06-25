import unittest

from quant_research.db import ensure_schema
from quant_research.financial_statement import SUPPORTED_STATEMENT_TYPES


class RecordingCursor:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql):
        self.statements.append(sql)


class RecordingConnection:
    def __init__(self):
        self.cursor_instance = RecordingCursor()
        self.commits = 0

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.commits += 1


class DbSchemaTests(unittest.TestCase):
    def test_ensure_schema_applies_table_and_column_comments(self):
        connection = RecordingConnection()

        ensure_schema(connection)

        executed_sql = "\n".join(connection.cursor_instance.statements)
        self.assertIn("COMMENT ON TABLE ingestion_runs", executed_sql)
        self.assertIn("COMMENT ON TABLE fact_stock_daily", executed_sql)
        self.assertIn("COMMENT ON TABLE dim_index_weight", executed_sql)
        self.assertIn("COMMENT ON TABLE fact_income_statement", executed_sql)
        self.assertIn("COMMENT ON COLUMN fact_income_statement.ann_date_dt", executed_sql)
        self.assertEqual(executed_sql.count("COMMENT ON TABLE fact_"), len(SUPPORTED_STATEMENT_TYPES) + 1)
        self.assertEqual(connection.commits, 1)


if __name__ == "__main__":
    unittest.main()
