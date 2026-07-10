"""Local factor fixtures for PythonFactorAgent tests.

These functions are deterministic test fixtures and are not research-ready factors.
"""


def close_to_open_return(*, rows, parameters, context):
    del parameters
    factor_rows = []
    for row in rows:
        open_value = row["open"]
        close_value = row["close"]
        factor_rows.append(
            {
                "date": row["date"],
                "asset_id": row["asset_id"],
                "factor_name": context.factor_name,
                "factor_value": round(close_value / open_value - 1.0, 10),
                "metadata": {
                    "dependencies": ["open", "close"],
                    "source": "python_factor_agent_fixture",
                    "research_id": context.research_id,
                },
            }
        )
    return factor_rows


def missing_field_factor(*, rows, parameters, context):
    del parameters, context
    for row in rows:
        _ = row["close"]
    return []


def bad_shape_factor(*, rows, parameters, context):
    del rows, parameters, context
    return {"invalid": "shape"}


NOT_CALLABLE = "not callable"


CALL_COUNTS = []


def point_in_time_close_to_open(*, rows, parameters, context):
    del parameters
    CALL_COUNTS.append({"evaluation_date": context.evaluation_date, "row_dates": sorted({row["date"] for row in rows})})
    return [
        {
            "date": row["date"],
            "asset_id": row["asset_id"],
            "factor_name": context.factor_name,
            "factor_value": round(row["close"] / row["open"] - 1.0, 10),
            "metadata": {"source": "point_in_time_fixture"},
        }
        for row in rows
        if row["date"] == context.evaluation_date
    ]


def future_date_factor(*, rows, parameters, context):
    del rows, parameters
    return [
        {
            "date": "2024-01-03",
            "asset_id": "000001.SZ",
            "factor_name": context.factor_name,
            "factor_value": 1.0,
            "metadata": {},
        }
    ]


def invalid_metadata_factor(*, rows, parameters, context):
    del rows, parameters
    return [
        {
            "date": context.evaluation_date,
            "asset_id": "000001.SZ",
            "factor_name": context.factor_name,
            "factor_value": 1.0,
            "metadata": [],
        }
    ]
