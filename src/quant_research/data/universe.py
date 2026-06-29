from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row

from quant_research.data.postgres_daily import (
    _iso_to_tushare_date as yyyymmdd_from_iso,
)
from quant_research.schemas import Severity, ValidationIssue


INDEX_MEMBERS_SQL = """
SELECT con_code
FROM dim_index_weight
WHERE index_code = %(index_code)s
  AND trade_date = (
      SELECT max(trade_date)
      FROM dim_index_weight
      WHERE index_code = %(index_code)s
        AND trade_date <= %(end_date)s
  )
ORDER BY con_code
"""


@dataclass(frozen=True)
class UniverseResolution:
    asset_ids: tuple[str, ...] = ()
    issues: tuple[ValidationIssue, ...] = ()

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == Severity.BLOCKER for issue in self.issues)


class PostgresUniverseResolver:
    def __init__(self, connection: Any) -> None:
        self.connection = connection

    def resolve(
        self, universe: dict[str, object], end_date: str
    ) -> UniverseResolution:
        universe_type = universe.get("type")
        universe_value = universe.get("value")

        if (
            universe_type == "asset"
            and isinstance(universe_value, str)
            and universe_value
        ):
            return UniverseResolution(asset_ids=(universe_value,))

        if (
            universe_type == "index"
            and isinstance(universe_value, str)
            and universe_value
        ):
            return self._resolve_index(universe_value, end_date)

        return UniverseResolution(
            issues=(
                ValidationIssue(
                    field="universe.type",
                    severity=Severity.BLOCKER,
                    message=f"unsupported universe type: {universe_type!r}",
                ),
            )
        )

    def _resolve_index(
        self, index_code: str, end_date: str
    ) -> UniverseResolution:
        params = {
            "index_code": index_code,
            "end_date": yyyymmdd_from_iso(end_date),
        }
        with self.connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(INDEX_MEMBERS_SQL, params)
            rows = cursor.fetchall()

        asset_ids = tuple(sorted(row["con_code"] for row in rows))
        if not asset_ids:
            return UniverseResolution(
                issues=(
                    ValidationIssue(
                        field="universe.value",
                        severity=Severity.BLOCKER,
                        message=f"no constituents found for index {index_code}",
                    ),
                )
            )

        return UniverseResolution(
            asset_ids=asset_ids,
            issues=(
                ValidationIssue(
                    field="universe.index_membership",
                    severity=Severity.WARNING,
                    message=(
                        "uses only the latest index membership at or before "
                        "end_date; historical membership reconstruction is not "
                        "implemented"
                    ),
                ),
            ),
        )
