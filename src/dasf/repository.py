from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from dasf.schemas import AnalysisResponse


class RunRepository:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    @property
    def writable(self) -> bool:
        try:
            probe = self.directory / ".write-probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def save(self, response: AnalysisResponse) -> Path:
        payload = response.model_dump(mode="json")
        target = self.directory / f"{response.run_id}.json"
        descriptor, temp_name = tempfile.mkstemp(prefix=f".{response.run_id}-", suffix=".tmp", dir=self.directory)
        temp_path = Path(temp_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            temp_path.replace(target)
        finally:
            temp_path.unlink(missing_ok=True)
        return target

    def get(self, run_id: str) -> AnalysisResponse | None:
        if not run_id.replace("-", "").isalnum():
            return None
        path = self.directory / f"{run_id}.json"
        if not path.exists():
            return None
        return AnalysisResponse.model_validate_json(path.read_text(encoding="utf-8"))

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for path in sorted(self.directory.glob("run-*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                entries.append(
                    {
                        "run_id": payload["run_id"],
                        "case_id": payload["case"]["case_id"],
                        "title": payload["case"]["title"],
                        "created_at": payload["created_at"],
                        "paradigm": payload["paradigm"]["selected"],
                        "execution_mode": payload.get("execution_mode", "deterministic"),
                        "provider": payload.get("provenance", {}).get("provider", "deterministic"),
                        "confidence": payload["consensus"]["overall_confidence"],
                        "emergency_escalation": payload["safety"]["emergency_escalation"],
                    }
                )
            except (OSError, KeyError, json.JSONDecodeError):
                continue
            if len(entries) >= limit:
                break
        return entries
