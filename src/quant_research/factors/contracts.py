from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


RESERVED_LEAKAGE_FIELDS = frozenset(
    {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
)


@dataclass(frozen=True)
class FactorExecutionContext:
    research_id: str
    start_date: str
    end_date: str
    frequency: str
    factor_name: str
    module: str
    function: str

    def to_dict(self) -> dict[str, str]:
        return {
            "research_id": self.research_id,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor_name": self.factor_name,
            "module": self.module,
            "function": self.function,
        }


@dataclass(frozen=True)
class FactorInputBundle:
    rows: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    source: str = "injected"
    field_availability: Mapping[str, str] = field(default_factory=dict)

    def __init__(
        self,
        rows: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...] = (),
        source: str = "injected",
        field_availability: Mapping[str, str] | None = None,
    ) -> None:
        copied_rows = tuple(MappingProxyType(dict(row)) for row in rows)
        object.__setattr__(self, "rows", copied_rows)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "field_availability", MappingProxyType(dict(field_availability or {})))

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows]
