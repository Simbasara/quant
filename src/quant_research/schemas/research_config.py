from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import (
    ValidationIssue,
    ValidationResult,
    blocker,
    parse_iso_date,
    require_non_empty,
)


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _get_mapping_value(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, dict) else None


def _require_non_empty_string(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, str) or value == "":
        issues.append(blocker(field_name, f"{field_name} must be a non-empty string"))


def _require_bool(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if not isinstance(value, bool):
        issues.append(blocker(field_name, f"{field_name} must be a boolean"))


def _require_non_negative_number(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        issues.append(blocker(field_name, f"{field_name} must be a non-negative number"))


def _require_positive_int(field_name: str, value: object, issues: list[ValidationIssue]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        issues.append(blocker(field_name, f"{field_name} must be a positive integer"))


@dataclass(frozen=True)
class ResearchConfigSchema:
    schema_version: str
    research_id: str
    research_name: str
    hypothesis: str
    market: str
    universe: dict[str, Any]
    start_date: str
    end_date: str
    frequency: str
    factor: dict[str, Any]
    forward_returns: list[int]
    costs: dict[str, float]
    rebalance: dict[str, Any]
    neutralization: dict[str, bool]

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ResearchConfigSchema":
        payload = payload if isinstance(payload, dict) else {}
        universe = payload.get("universe")
        factor = payload.get("factor")
        forward_returns = payload.get("forward_returns")
        costs = payload.get("costs")
        rebalance = payload.get("rebalance")
        neutralization = payload.get("neutralization")

        return cls(
            schema_version=payload.get("schema_version", "1.0"),
            research_id=payload.get("research_id", ""),
            research_name=payload.get("research_name", ""),
            hypothesis=payload.get("hypothesis", ""),
            market=payload.get("market", ""),
            universe=_dict_or_empty(universe),
            start_date=payload.get("start_date", ""),
            end_date=payload.get("end_date", ""),
            frequency=payload.get("frequency", ""),
            factor=_dict_or_empty(factor),
            forward_returns=list(forward_returns) if isinstance(forward_returns, list) else [],
            costs=_dict_or_empty(costs),
            rebalance=_dict_or_empty(rebalance),
            neutralization=_dict_or_empty(neutralization),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "research_name": self.research_name,
            "hypothesis": self.hypothesis,
            "market": self.market,
            "universe": dict(self.universe),
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor": dict(self.factor),
            "forward_returns": list(self.forward_returns),
            "costs": dict(self.costs),
            "rebalance": dict(self.rebalance),
            "neutralization": dict(self.neutralization),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("research_name", self.research_name, issues)
        _require_non_empty_string("hypothesis", self.hypothesis, issues)
        _require_non_empty_string("market", self.market, issues)
        _require_non_empty_string("frequency", self.frequency, issues)
        _require_non_empty_string("universe.type", _get_mapping_value(self.universe, "type"), issues)
        _require_non_empty_string("universe.value", _get_mapping_value(self.universe, "value"), issues)
        _require_non_empty_string("factor.module", _get_mapping_value(self.factor, "module"), issues)
        _require_non_empty_string("factor.function", _get_mapping_value(self.factor, "function"), issues)
        if not isinstance(self.forward_returns, list) or not self.forward_returns or any(
            isinstance(value, bool) or not isinstance(value, int) or value < 1 for value in self.forward_returns
        ):
            issues.append(blocker("forward_returns", "forward_returns must be a non-empty list of positive integers"))
        _require_non_negative_number("costs.commission_bps", _get_mapping_value(self.costs, "commission_bps"), issues)
        _require_non_negative_number("costs.slippage_bps", _get_mapping_value(self.costs, "slippage_bps"), issues)
        _require_non_empty_string("rebalance.frequency", _get_mapping_value(self.rebalance, "frequency"), issues)
        _require_bool("neutralization.industry", _get_mapping_value(self.neutralization, "industry"), issues)
        _require_bool("neutralization.market_cap", _get_mapping_value(self.neutralization, "market_cap"), issues)

        start = parse_iso_date("start_date", self.start_date, issues)
        end = parse_iso_date("end_date", self.end_date, issues)
        if start and end and start > end:
            issues.append(blocker("date_range", "start_date must be less than or equal to end_date"))

        _require_positive_int("rebalance.groups", _get_mapping_value(self.rebalance, "groups"), issues)

        return ValidationResult(issues)
