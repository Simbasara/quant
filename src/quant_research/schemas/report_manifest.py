from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from quant_research.schemas.common import ValidationIssue, ValidationResult, blocker
from quant_research.schemas.data_quality import _payload_or_empty, _require_non_empty_string

REQUIRED_ARTIFACT_KEYS = ("data_quality", "factor_values", "lookahead_report")


def _dict_or_empty(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _copy_mapping(value: object) -> object:
    return dict(value) if isinstance(value, dict) else value


@dataclass(frozen=True)
class ReportManifestSchema:
    schema_version: object
    research_id: object
    markdown_path: object
    config_path: object
    artifact_paths: object = field(default_factory=dict)
    summary: object = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: object) -> "ReportManifestSchema":
        payload = _payload_or_empty(payload)
        return cls(
            schema_version=payload.get("schema_version", ""),
            research_id=payload.get("research_id", ""),
            markdown_path=payload.get("markdown_path", ""),
            config_path=payload.get("config_path", ""),
            artifact_paths=_copy_mapping(payload.get("artifact_paths", {})),
            summary=_copy_mapping(payload.get("summary", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "research_id": self.research_id,
            "markdown_path": self.markdown_path,
            "config_path": self.config_path,
            "artifact_paths": _copy_mapping(self.artifact_paths),
            "summary": _copy_mapping(self.summary),
        }

    def validate(self) -> ValidationResult:
        issues: list[ValidationIssue] = []
        _require_non_empty_string("schema_version", self.schema_version, issues)
        _require_non_empty_string("research_id", self.research_id, issues)
        _require_non_empty_string("markdown_path", self.markdown_path, issues)
        _require_non_empty_string("config_path", self.config_path, issues)

        if not isinstance(self.artifact_paths, dict):
            issues.append(blocker("artifact_paths", "artifact_paths must be a dict"))
        artifact_paths = _dict_or_empty(self.artifact_paths)
        for key, value in artifact_paths.items():
            if not isinstance(key, str) or not key:
                issues.append(blocker("artifact_paths.<key>", "artifact_paths keys must be non-empty strings"))
                continue
            _require_non_empty_string(f"artifact_paths.{key}", value, issues)
        for key in REQUIRED_ARTIFACT_KEYS:
            if key not in artifact_paths:
                _require_non_empty_string(f"artifact_paths.{key}", None, issues)

        if not isinstance(self.summary, dict):
            issues.append(blocker("summary", "summary must be a dict"))

        return ValidationResult(issues)
