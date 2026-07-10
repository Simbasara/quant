from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from psycopg import connect

from quant_research.data import (
    REQUIRED_FACTOR_INPUT_FIELDS,
    PostgresDailyBarReader,
    PostgresUniverseResolver,
    build_daily_data_quality,
)
from quant_research.factors import FactorInputBundle
from quant_research.orchestration.protocols import AgentContext, AgentResult, AgentStatus, BaseAgent
from quant_research.schemas import BacktestPriceSchema, DataQualityCheck, Severity, ValidationIssue


class PostgresDataAgent(BaseAgent):
    name = "data"

    def __init__(
        self,
        database_url: str | None = None,
        connection_factory: Callable[[str], Any] = connect,
    ) -> None:
        self.database_url = database_url
        self.connection_factory = connection_factory

    def run(self, context: AgentContext) -> AgentResult:
        database_url = self.database_url if self.database_url is not None else os.environ.get("QUANT_DATABASE_URL")
        if not database_url:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                issues=(
                    ValidationIssue(
                        field="database_url",
                        severity=Severity.BLOCKER,
                        message="database_url is required; set QUANT_DATABASE_URL or pass database_url explicitly",
                    ),
                ),
            )

        try:
            connection = self.connection_factory(database_url)
            blocked_result = None
            try:
                resolver = PostgresUniverseResolver(connection)
                resolution = resolver.resolve(context.config.universe, str(context.config.end_date))
                if resolution.has_blockers:
                    blocked_result = AgentResult(
                        stage=self.name,
                        status=AgentStatus.BLOCKED,
                        issues=resolution.issues,
                    )
                else:
                    reader = PostgresDailyBarReader(connection)
                    rows = reader.fetch_daily_bars(
                        resolution.asset_ids,
                        str(context.config.start_date),
                        str(context.config.end_date),
                    )
                    backtest_prices_payload = reader.fetch_backtest_prices(
                        resolution.asset_ids,
                        str(context.config.start_date),
                        str(context.config.end_date),
                        max(context.config.forward_returns),
                        context.research_id,
                    )
            except Exception as exc:
                close_error = _close_connection(connection)
                if close_error is not None:
                    raise _with_close_context(exc, close_error) from exc
                raise
            close_error = _close_connection(connection)
            if close_error is not None:
                raise close_error
            if blocked_result is not None:
                return blocked_result
        except ValueError as exc:
            return _error_result(AgentStatus.BLOCKED, "data.postgres", exc)
        except Exception as exc:
            return _error_result(AgentStatus.FAILED, "data.postgres", exc)

        quality = build_daily_data_quality(
            context.research_id,
            rows,
            resolution.asset_ids,
            str(context.config.start_date),
            str(context.config.end_date),
            extra_checks=_resolution_quality_checks(resolution.issues, resolution.asset_ids),
        )

        schema_result = quality.validate()
        if schema_result.has_blockers:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                artifacts={"data_quality": quality},
                issues=tuple(
                    ValidationIssue(
                        field=f"data_quality.{issue.field}",
                        severity=Severity.BLOCKER,
                        message=issue.message,
                    )
                    for issue in schema_result.issues
                    if issue.severity == Severity.BLOCKER
                ),
            )

        quality_blockers = tuple(
            ValidationIssue(
                field=f"data_quality.{check.check_name}",
                severity=Severity.BLOCKER,
                message=str(check.evidence),
            )
            for check in quality.checks
            if check.severity == Severity.BLOCKER.value and check.passed is False
        )
        if quality_blockers:
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                artifacts={"data_quality": quality},
                issues=quality_blockers,
            )

        backtest_prices = BacktestPriceSchema.from_dict(backtest_prices_payload)
        backtest_price_validation = backtest_prices.validate()
        if backtest_price_validation.has_blockers:
            first_issue = backtest_price_validation.issues[0]
            return AgentResult(
                stage=self.name,
                status=AgentStatus.BLOCKED,
                artifacts={"data_quality": quality},
                issues=(
                    ValidationIssue(
                        field=f"backtest_prices.{first_issue.field}",
                        severity=Severity.BLOCKER,
                        message=first_issue.message,
                    ),
                ),
            )

        bundle = FactorInputBundle(
            rows=rows,
            source="postgres.fact_stock_daily",
            field_availability={field: "as_of_date" for field in REQUIRED_FACTOR_INPUT_FIELDS},
            research_id=context.research_id,
            metadata={
                "row_count": len(rows),
                "asset_count": len(resolution.asset_ids),
                "date_count": len({row.get("date") for row in rows if row.get("date") not in (None, "")}),
            },
        )

        return AgentResult(
            stage=self.name,
            status=AgentStatus.PASSED,
            artifacts={
                "data_quality": quality,
                "factor_input": bundle.to_dict(),
                "backtest_prices": backtest_prices,
            },
            issues=(
                tuple(issue for issue in resolution.issues if issue.severity != Severity.BLOCKER)
                + _quality_warning_issues(quality.checks)
            ),
        )


def _resolution_quality_checks(
    issues: tuple[ValidationIssue, ...],
    asset_ids: tuple[str, ...],
) -> tuple[DataQualityCheck, ...]:
    return tuple(
        DataQualityCheck.from_dict(
            {
                "check_name": issue.field.replace(".", "_"),
                "severity": issue.severity.value,
                "passed": True,
                "affected_dates": [],
                "affected_assets": list(asset_ids),
                "evidence": issue.message,
                "recommendation": "Review the universe resolution caveat before relying on research results.",
            }
        )
        for issue in issues
        if issue.severity != Severity.BLOCKER
    )


def _error_result(status: AgentStatus, field: str, exc: Exception) -> AgentResult:
    return AgentResult(
        stage=PostgresDataAgent.name,
        status=status,
        issues=(
            ValidationIssue(
                field=field,
                severity=Severity.BLOCKER,
                message=str(exc),
            ),
        ),
    )


def _close_connection(connection: Any) -> Exception | None:
    close = getattr(connection, "close", None)
    if not callable(close):
        return None
    try:
        close()
    except Exception as exc:
        return exc
    return None


def _with_close_context(primary: Exception, close_error: Exception) -> Exception:
    message = f"{primary} (connection close failed: {close_error})"
    if isinstance(primary, ValueError):
        return ValueError(message)
    return RuntimeError(message)


def _quality_warning_issues(checks: list[DataQualityCheck]) -> tuple[ValidationIssue, ...]:
    return tuple(
        ValidationIssue(
            field=f"data_quality.{check.check_name}",
            severity=Severity.WARNING,
            message=str(check.evidence),
        )
        for check in checks
        if check.severity == Severity.WARNING.value
    )
