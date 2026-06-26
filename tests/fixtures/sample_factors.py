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
