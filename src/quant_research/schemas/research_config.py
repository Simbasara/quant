from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quant_research.schemas.common import (
    ValidationIssue,
    ValidationResult,
    blocker,
    parse_iso_date,
    require_list,
    require_non_empty,
)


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
            universe=dict(universe) if isinstance(universe, dict) else {},
            start_date=payload.get("start_date", ""),
            end_date=payload.get("end_date", ""),
            frequency=payload.get("frequency", ""),
            factor=dict(factor) if isinstance(factor, dict) else {},
            forward_returns=list(forward_returns) if isinstance(forward_returns, list) else [],
            costs=dict(costs) if isinstance(costs, dict) else {},
            rebalance=dict(rebalance) if isinstance(rebalance, dict) else {},
            neutralization=dict(neutralization) if isinstance(neutralization, dict) else {},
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
        require_non_empty("schema_version", self.schema_version, issues)
        require_non_empty("research_id", self.research_id, issues)
        require_non_empty("research_name", self.research_name, issues)
        require_non_empty("hypothesis", self.hypothesis, issues)
        require_non_empty("market", self.market, issues)
        require_non_empty("frequency", self.frequency, issues)
        require_non_empty("universe.type", self.universe.get("type"), issues)
        require_non_empty("universe.value", self.universe.get("value"), issues)
        require_non_empty("factor.module", self.factor.get("module"), issues)
        require_non_empty("factor.function", self.factor.get("function"), issues)
        require_list("forward_returns", self.forward_returns, issues)
        require_non_empty("costs.commission_bps", self.costs.get("commission_bps"), issues)
        require_non_empty("costs.slippage_bps", self.costs.get("slippage_bps"), issues)
        require_non_empty("rebalance.frequency", self.rebalance.get("frequency"), issues)
        require_non_empty("neutralization.industry", self.neutralization.get("industry"), issues)
        require_non_empty("neutralization.market_cap", self.neutralization.get("market_cap"), issues)

        start = parse_iso_date("start_date", self.start_date, issues)
        end = parse_iso_date("end_date", self.end_date, issues)
        if start and end and start > end:
            issues.append(blocker("date_range", "start_date must be less than or equal to end_date"))

        rebalance_groups = self.rebalance.get("groups")
        if (
            rebalance_groups is None
            or isinstance(rebalance_groups, bool)
            or not isinstance(rebalance_groups, int | float)
            or rebalance_groups < 1
        ):
            issues.append(blocker("rebalance.groups", "rebalance.groups must be greater than zero"))

        return ValidationResult(issues)
