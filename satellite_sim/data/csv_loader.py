"""CSV loader: reads all 16 telemetry CSV files and normalizes timestamps."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import pandas as pd
import numpy as np


class CSVLoader:
    """Load and normalize all satellite telemetry CSV files."""

    def __init__(self, data_dir: str | Path, packet_configs: list[dict]) -> None:
        self.data_dir = Path(data_dir)
        self.packet_configs = packet_configs
        self._frames: dict[str, pd.DataFrame] = {}

    def load_all(self) -> dict[str, pd.DataFrame]:
        """Load all configured CSV files. Returns packet_id -> DataFrame."""
        for cfg in self.packet_configs:
            pid = cfg["id"]
            fname = cfg["file"]
            fpath = self.data_dir / fname
            if fpath.exists():
                try:
                    df = self._load_one(fpath)
                    self._frames[pid] = df
                    print(f"[CSVLoader] Loaded {pid}: {len(df)} rows from {fname}")
                except Exception as e:
                    print(f"[CSVLoader] Failed to load {pid} ({fname}): {e}")
            else:
                print(f"[CSVLoader] File not found: {fpath}")
        return self._frames

    def _load_one(self, fpath: Path) -> pd.DataFrame:
        df = pd.read_csv(fpath, encoding="utf-8-sig")
        df = self._normalize_timestamps(df)
        # Replace NaN with None for JSON compatibility
        df = df.where(pd.notna(df), other=None)
        return df

    def _normalize_timestamps(self, df: pd.DataFrame) -> pd.DataFrame:
        if "time" in df.columns:
            df["time"] = pd.to_datetime(df["time"], utc=True)
            df = df.set_index("time").sort_index()
        return df

    def get_frame(self, packet_id: str) -> pd.DataFrame | None:
        return self._frames.get(packet_id)

    def get_time_range(self) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        """Return the common time range across all loaded packets."""
        starts, ends = [], []
        for df in self._frames.values():
            if not df.empty:
                starts.append(df.index[0])
                ends.append(df.index[-1])
        if not starts:
            return None
        return max(starts), min(ends)

    def loaded_packets(self) -> list[str]:
        return list(self._frames.keys())
