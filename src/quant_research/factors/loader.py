from __future__ import annotations

from dataclasses import dataclass, field
from importlib import import_module
from typing import Any, Callable

from quant_research.schemas import Severity, ValidationIssue


@dataclass(frozen=True)
class FactorFunctionLoadResult:
    callable: Callable[..., Any] | None = None
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    @property
    def has_blockers(self) -> bool:
        return any(issue.severity == Severity.BLOCKER for issue in self.issues)


class FactorFunctionLoader:
    def load(self, module_name: object, function_name: object) -> FactorFunctionLoadResult:
        if not isinstance(module_name, str) or module_name == "":
            return FactorFunctionLoadResult(issues=(_blocker("factor.module", "factor.module must be a non-empty string"),))
        if not isinstance(function_name, str) or function_name == "":
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", "factor.function must be a non-empty string"),)
            )
        if module_name.strip() == "":
            return FactorFunctionLoadResult(issues=(_blocker("factor.module", "factor.module must be a non-empty string"),))
        if not _is_valid_module_name(module_name):
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.module", f"invalid module name {module_name!r}"),)
            )
        if not function_name.isidentifier():
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", f"invalid function name {function_name!r}"),)
            )

        try:
            module = import_module(module_name)
        except Exception as error:
            return FactorFunctionLoadResult(
                issues=(
                    _blocker(
                        "factor.module",
                        f"failed to import factor module {module_name!r}: {error.__class__.__name__}: {error}",
                    ),
                )
            )

        try:
            function = getattr(module, function_name)
        except AttributeError:
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", f"factor function {function_name!r} was not found in {module_name!r}"),)
            )

        if not callable(function):
            return FactorFunctionLoadResult(
                issues=(_blocker("factor.function", f"factor function {function_name!r} is not callable"),)
            )

        return FactorFunctionLoadResult(callable=function)


def _blocker(field: str, message: str) -> ValidationIssue:
    return ValidationIssue(field=field, severity=Severity.BLOCKER, message=message)


def _is_valid_module_name(module_name: str) -> bool:
    return all(segment.isidentifier() for segment in module_name.split("."))
