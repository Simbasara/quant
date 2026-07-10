from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


RESERVED_LEAKAGE_FIELDS = frozenset(
    {"future_return", "forward_return", "target_return", "label", "next_close", "next_open"}
)


def _freeze_json_like(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_json_like(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_json_like(item) for item in value)
    return value


def _thaw_json_like(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_json_like(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_thaw_json_like(item) for item in value]
    return value


@dataclass(frozen=True)
class FactorExecutionContext:
    research_id: str
    start_date: str
    end_date: str
    frequency: str
    factor_name: str
    module: str
    function: str
    evaluation_date: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "research_id": self.research_id,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "frequency": self.frequency,
            "factor_name": self.factor_name,
            "module": self.module,
            "function": self.function,
            "evaluation_date": self.evaluation_date,
        }


@dataclass(frozen=True)
class FactorInputBundle:
    rows: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    source: str = "injected"
    field_availability: Mapping[str, str] = field(default_factory=dict)
    research_id: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __init__(
        self,
        rows: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...] = (),
        source: str = "injected",
        field_availability: Mapping[str, str] | None = None,
        research_id: str = "",
        metadata: Mapping[str, Any] | None = None,
    ) -> None:
        copied_rows = tuple(_freeze_json_like(row) for row in rows)
        object.__setattr__(self, "rows", copied_rows)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "field_availability", _freeze_json_like(field_availability or {}))
        object.__setattr__(self, "research_id", research_id)
        object.__setattr__(self, "metadata", _freeze_json_like(metadata or {}))

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [_thaw_json_like(row) for row in self.rows]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "research_id": self.research_id,
            "rows": self.rows_as_dicts(),
            "source": self.source,
            "field_availability": _thaw_json_like(self.field_availability),
            "metadata": _thaw_json_like(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: object) -> FactorInputBundle:
        if not isinstance(payload, dict):
            payload = {}

        raw_rows = payload.get("rows", ())
        rows = (
            raw_rows
            if isinstance(raw_rows, (list, tuple)) and all(isinstance(row, Mapping) for row in raw_rows)
            else ()
        )

        raw_source = payload.get("source")
        source = raw_source if isinstance(raw_source, str) and raw_source else "artifact"

        raw_research_id = payload.get("research_id")
        research_id = raw_research_id if isinstance(raw_research_id, str) else ""

        raw_field_availability = payload.get("field_availability")
        field_availability = raw_field_availability if isinstance(raw_field_availability, Mapping) else {}

        raw_metadata = payload.get("metadata")
        metadata = raw_metadata if isinstance(raw_metadata, Mapping) else {}

        return cls(
            rows=rows,
            source=source,
            field_availability=field_availability,
            research_id=research_id,
            metadata=metadata,
        )
