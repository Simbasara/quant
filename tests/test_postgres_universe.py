import unittest

from psycopg.rows import dict_row

from quant_research.data import PostgresUniverseResolver
from quant_research.schemas import Severity
from tests.fixtures.fake_postgres import FakeConnection


class RecordingConnection(FakeConnection):
    def __init__(self, result_queue=None):
        super().__init__(result_queue)
        self.cursor_args = []

    def cursor(self, *args, **kwargs):
        self.cursor_args.append((args, kwargs))
        return super().cursor(*args, **kwargs)


class PostgresUniverseResolverTests(unittest.TestCase):
    def test_single_asset_returns_without_sql(self):
        connection = RecordingConnection()

        result = PostgresUniverseResolver(connection).resolve(
            {"type": "asset", "value": "000001.SZ"}, "2024-01-31"
        )

        self.assertEqual(result.asset_ids, ("000001.SZ",))
        self.assertEqual(result.issues, ())
        self.assertFalse(result.has_blockers)
        self.assertEqual(connection.executed, [])
        self.assertEqual(connection.cursor_args, [])

    def test_unsupported_type_returns_blocker(self):
        result = PostgresUniverseResolver(FakeConnection()).resolve(
            {"type": "custom", "value": "x"}, "2024-01-31"
        )

        self.assertEqual(result.asset_ids, ())
        self.assertEqual(result.issues[0].field, "universe.type")
        self.assertEqual(result.issues[0].severity, Severity.BLOCKER)
        self.assertTrue(result.has_blockers)

    def test_index_uses_latest_snapshot_and_returns_sorted_members_with_warning(self):
        connection = RecordingConnection(
            result_queue=[
                [
                    {"con_code": "000002.SZ"},
                    {"con_code": "000001.SZ"},
                ]
            ]
        )

        result = PostgresUniverseResolver(connection).resolve(
            {"type": "index", "value": "000300.SH"}, "2024-01-31"
        )

        sql, params = connection.executed[0]
        normalized_sql = " ".join(sql.split())
        self.assertIn("FROM dim_index_weight", normalized_sql)
        self.assertIn("index_code = %(index_code)s", normalized_sql)
        self.assertIn("max(trade_date)", normalized_sql)
        self.assertIn("trade_date <= %(end_date)s", normalized_sql)
        self.assertIn("ORDER BY con_code", normalized_sql)
        self.assertEqual(
            params, {"index_code": "000300.SH", "end_date": "20240131"}
        )
        self.assertEqual(result.asset_ids, ("000001.SZ", "000002.SZ"))
        self.assertEqual(result.issues[0].field, "universe.index_membership")
        self.assertEqual(result.issues[0].severity, Severity.WARNING)
        self.assertIn("latest", result.issues[0].message)
        self.assertIn("historical membership reconstruction", result.issues[0].message)
        self.assertFalse(result.has_blockers)

    def test_empty_index_membership_returns_blocker(self):
        result = PostgresUniverseResolver(
            RecordingConnection(result_queue=[[]])
        ).resolve({"type": "index", "value": "000300.SH"}, "2024-01-31")

        self.assertEqual(result.asset_ids, ())
        self.assertEqual(result.issues[0].field, "universe.value")
        self.assertEqual(result.issues[0].severity, Severity.BLOCKER)
        self.assertTrue(result.has_blockers)

    def test_index_query_uses_psycopg_dict_row_factory(self):
        connection = RecordingConnection(result_queue=[[]])

        PostgresUniverseResolver(connection).resolve(
            {"type": "index", "value": "000300.SH"}, "2024-01-31"
        )

        self.assertEqual(connection.cursor_args, [((), {"row_factory": dict_row})])

    def test_invalid_end_date_raises_value_error(self):
        resolver = PostgresUniverseResolver(RecordingConnection())

        for value in ("2024-02-30", "20240131", "2024-1-31"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    resolver.resolve(
                        {"type": "index", "value": "000300.SH"}, value
                    )


if __name__ == "__main__":
    unittest.main()
