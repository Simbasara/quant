from __future__ import annotations

from collections.abc import Mapping
import json

from quant_research.factors.contracts import FactorExecutionContext, FactorInputBundle, RESERVED_LEAKAGE_FIELDS
from quant_research.factors.loader import FactorFunctionLoader
from quant_research.orchestration import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import FactorValueSchema, Severity, ValidationIssue


class PythonFactorAgent(BaseAgent):
    name = "factor"

    def __init__(self, input_bundle: FactorInputBundle | None = None, loader: FactorFunctionLoader | None = None) -> None:
        self.input_bundle = input_bundle or FactorInputBundle()
        self.loader = loader or FactorFunctionLoader()

    def run(self, context: AgentContext) -> AgentResult:
        module_name = context.config.factor.get("module")
        function_name = context.config.factor.get("function")
        factor_name = str(function_name) if isinstance(function_name, str) and function_name else "python_factor"
        execution_context = FactorExecutionContext(
            research_id=context.research_id,
            start_date=context.config.start_date,
            end_date=context.config.end_date,
            frequency=context.config.frequency,
            factor_name=factor_name,
            module=str(module_name) if isinstance(module_name, str) else "",
            function=str(function_name) if isinstance(function_name, str) else "",
        )

        load_result = self.loader.load(module_name, function_name)
        if load_result.has_blockers or load_result.callable is None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=load_result.issues)

        leakage_issue = self._reserved_field_issue()
        if leakage_issue is not None:
            return AgentResult(stage=self.name, status=AgentStatus.BLOCKED, issues=(leakage_issue,))

        raw_parameters = context.config.factor.get("parameters", {})
        if not isinstance(raw_parameters, Mapping):
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.parameters", "factor.parameters must be a dict"),),
            )

        try:
            output_rows = load_result.callable(
                rows=self.input_bundle.rows_as_dicts(),
                parameters=dict(raw_parameters),
                context=execution_context,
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

        if not isinstance(output_rows, list):
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(_blocker("factor.output", "factor function output must be a list of row dicts"),),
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

    def _reserved_field_issue(self) -> ValidationIssue | None:
        for row_index, row in enumerate(self.input_bundle.rows):
            for field_name in sorted(RESERVED_LEAKAGE_FIELDS.intersection(row.keys())):
                return _blocker(
                    f"factor.input.{field_name}",
                    f"input row {row_index} contains reserved leakage field {field_name!r}",
                )
        return None


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)
