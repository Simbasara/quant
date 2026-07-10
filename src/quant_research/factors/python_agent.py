from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path

from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.factors.loader import FactorFunctionLoader
from quant_research.orchestration import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import FactorValueSchema, Severity, ValidationIssue


class PythonFactorAgent(BaseAgent):
    name = "factor"

    def __init__(self, input_bundle: FactorInputBundle | None = None, loader: FactorFunctionLoader | None = None) -> None:
        self.input_bundle = input_bundle
        self.loader = loader or FactorFunctionLoader()

    def run(self, context: AgentContext) -> AgentResult:
        module_name = context.config.factor.get("module")
        function_name = context.config.factor.get("function")
        factor_name = str(function_name) if isinstance(function_name, str) and function_name else "python_factor"
        load_result = self.loader.load(module_name, function_name)
        if load_result.has_blockers or load_result.callable is None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=load_result.issues)

        resolved_bundle, input_issue = self._resolve_input_bundle(context)
        if input_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(input_issue,))

        leakage_issue = self._reserved_field_issue(resolved_bundle)
        if leakage_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(leakage_issue,))

        raw_parameters = context.config.factor.get("parameters", {})
        if not isinstance(raw_parameters, Mapping):
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.parameters", "factor.parameters must be a dict"),),
            )

        all_rows = resolved_bundle.rows_as_dicts()
        evaluation_dates = sorted(
            {
                row.get("date")
                for row in all_rows
                if isinstance(row.get("date"), str)
                and str(context.config.start_date) <= row.get("date") <= str(context.config.end_date)
            }
        )
        output_rows = []
        for evaluation_date in evaluation_dates:
            date_context = FactorExecutionContext(
                research_id=context.research_id,
                start_date=context.config.start_date,
                end_date=context.config.end_date,
                frequency=context.config.frequency,
                factor_name=factor_name,
                module=str(module_name) if isinstance(module_name, str) else "",
                function=str(function_name) if isinstance(function_name, str) else "",
                evaluation_date=evaluation_date,
            )
            prefix_rows = [
                row
                for row in all_rows
                if isinstance(row.get("date"), str) and row["date"] <= evaluation_date
            ]
            try:
                daily_rows = load_result.callable(
                    rows=prefix_rows,
                    parameters=dict(raw_parameters),
                    context=date_context,
                )
            except Exception as error:
                return AgentResult(
                    stage=self.name,
                    status=AgentStatus.BLOCKED,
                    issues=(
                        _blocker(
                            "factor.execution",
                            f"factor function raised {error.__class__.__name__}: {error}",
                        ),
                    ),
                )

            if not isinstance(daily_rows, list):
                return AgentResult(
                    stage=self.name,
                    status=AgentStatus.BLOCKED,
                    issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
                )

            for row in daily_rows:
                if not isinstance(row, Mapping):
                    return AgentResult(
                        stage=self.name,
                        status=AgentStatus.BLOCKED,
                        issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
                    )
                if row.get("date") != evaluation_date:
                    return AgentResult(
                        stage=self.name,
                        status=AgentStatus.BLOCKED,
                        issues=(
                            _blocker(
                                "factor.output.date",
                                f"factor output date {row.get('date')!r} must equal evaluation_date {evaluation_date!r}",
                            ),
                        ),
                    )
                metadata = row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {}
                output_rows.append(
                    {
                        **row,
                        "metadata": {
                            **dict(metadata),
                            "execution_mode": "point_in_time_prefix",
                            "evaluation_date": evaluation_date,
                        },
                    }
                )

        artifact = FactorValueSchema.from_dict(
            {"schema_version": "1.0", "research_id": context.research_id, "rows": output_rows}
        )
        validation = artifact.validate()
        if validation.has_blockers:
            first_issue = validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    _blocker(
                        f"factor_values.{first_issue.field}",
                        first_issue.message,
                    ),
                ),
            )

        try:
            json.dumps(artifact.to_dict(), ensure_ascii=False, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as error:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    _blocker(
                        "factor_values.serialization",
                        "factor values must be JSON serializable: "
                        f"{error.__class__.__name__}: {error}",
                    ),
                ),
            )

        return AgentResult(stage=self.name, status=AgentStatus.PASSED, artifacts={"factor_values": artifact})

    def _resolve_input_bundle(self, context: AgentContext) -> tuple[FactorInputBundle, ValidationIssue | None]:
        if self.input_bundle is not None:
            return self.input_bundle, None

        artifact_paths = context.metadata.get("artifact_paths", {})
        factor_input_path = artifact_paths.get("factor_input") if isinstance(artifact_paths, Mapping) else None
        if not isinstance(factor_input_path, str) or not factor_input_path:
            return FactorInputBundle(), _blocker(
                "factor.input",
                "missing factor_input artifact path in context.metadata['artifact_paths']",
            )

        try:
            payload = json.loads(Path(factor_input_path).read_text())
        except Exception as error:
            return FactorInputBundle(), _blocker(
                "factor.input",
                f"failed to read factor_input artifact: {error.__class__.__name__}: {error}",
            )

        if not isinstance(payload, dict):
            return FactorInputBundle(), _blocker(
                "factor.input",
                f"factor_input artifact payload must be a JSON object, got {type(payload).__name__}",
            )

        rows_issue = self._artifact_rows_issue(payload)
        if rows_issue is not None:
            return FactorInputBundle(), rows_issue

        try:
            return FactorInputBundle.from_dict(payload), None
        except Exception as error:
            return FactorInputBundle(), _blocker(
                "factor.input",
                f"failed to parse factor_input artifact: {error.__class__.__name__}: {error}",
            )

    def _artifact_rows_issue(self, payload: dict) -> ValidationIssue | None:
        rows = payload.get("rows")
        if "rows" not in payload or not isinstance(rows, list):
            return _blocker(
                "factor.input.rows",
                "factor_input artifact rows must be a list of row objects",
            )

        for row_index, row in enumerate(rows):
            if not isinstance(row, Mapping):
                return _blocker(
                    f"factor.input.rows.{row_index}",
                    "factor_input artifact rows must be a list of row objects",
                )

        return None

    def _reserved_field_issue(self, input_bundle: FactorInputBundle) -> ValidationIssue | None:
        for row_index, row in enumerate(input_bundle.rows):
            for field_name in sorted(RESERVED_LEAKAGE_FIELDS.intersection(row.keys())):
                return _blocker(
                    f"factor.input.{field_name}",
                    f"input row {row_index} contains reserved leakage field {field_name!r}",
                )
        return None


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
