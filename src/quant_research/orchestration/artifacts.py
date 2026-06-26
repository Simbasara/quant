from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


_SAFE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


class ArtifactStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def artifact_path(self, research_id: str, artifact: str) -> Path:
        self._validate_name(research_id, "research_id")
        self._validate_name(artifact, "artifact")
        return self.root / research_id / f"{artifact}.json"

    @staticmethod
    def _validate_name(value: str, field_name: str) -> None:
        if not value or value in {".", ".."} or not _SAFE_NAME_PATTERN.fullmatch(value):
            raise ValueError(f"{field_name} must be a simple path name")

    def write_json(self, research_id: str, artifact: str, payload: dict[str, Any]) -> Path:
        path = self.artifact_path(research_id, artifact)
        path.parent.mkdir(parents=True, exist_ok=True)

        temp_path = path.with_name(f".{path.name}.tmp")
        with temp_path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, sort_keys=True)
            file.write("\n")
        temp_path.replace(path)
        return path

    def read_json(self, research_id: str, artifact: str) -> dict[str, Any]:
        path = self.artifact_path(research_id, artifact)
        with path.open("r", encoding="utf-8") as file:
            payload = json.load(file)
        if not isinstance(payload, dict):
            raise TypeError(f"JSON artifact must contain an object: {path}")
        return payload
