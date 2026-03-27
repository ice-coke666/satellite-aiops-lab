"""Fault catalog: loads fault definitions from YAML."""
from __future__ import annotations

from pathlib import Path
import yaml


class FaultCatalog:
    def __init__(self, catalog_path: str | Path) -> None:
        self._path = Path(catalog_path)
        self._faults: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        with open(self._path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        for fault in data.get("faults", []):
            self._faults[fault["id"]] = fault

    def get(self, fault_id: str) -> dict | None:
        return self._faults.get(fault_id)

    def list_all(self) -> list[dict]:
        return list(self._faults.values())

    def list_by_subsystem(self, subsystem: str) -> list[dict]:
        return [f for f in self._faults.values() if f.get("subsystem") == subsystem]

    def list_by_severity(self, severity: str) -> list[dict]:
        return [f for f in self._faults.values() if f.get("severity") == severity]
