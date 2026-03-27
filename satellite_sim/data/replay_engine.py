"""Replay engine: interpolates CSV data at arbitrary simulation timestamps."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import numpy as np
import pandas as pd

from satellite_sim.core.types import TelemetryFrame


class ReplayEngine:
    """
    Given loaded DataFrames, returns TelemetryFrames at any sim_time
    by interpolating (numeric) or forward-filling (categorical) values.
    """

    def __init__(self, frames: dict[str, pd.DataFrame], loop: bool = True) -> None:
        self._frames = frames
        self.loop = loop
        self._time_ranges: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
        for pid, df in frames.items():
            if not df.empty:
                self._time_ranges[pid] = (df.index[0], df.index[-1])

    def get_frame(self, packet_id: str, sim_time: datetime) -> TelemetryFrame | None:
        df = self._frames.get(packet_id)
        if df is None or df.empty:
            return None

        ts = pd.Timestamp(sim_time).tz_localize("UTC") if sim_time.tzinfo is None \
            else pd.Timestamp(sim_time).tz_convert("UTC")

        t_start, t_end = self._time_ranges[packet_id]
        duration = (t_end - t_start).total_seconds()

        if self.loop and duration > 0:
            offset_s = (ts - t_start).total_seconds() % duration
            ts = t_start + pd.Timedelta(seconds=offset_s)

        ts = max(t_start, min(ts, t_end))

        # Find surrounding rows
        idx = df.index.searchsorted(ts)
        idx = max(0, min(idx, len(df) - 1))

        row = df.iloc[idx]
        fields = self._row_to_fields(row, df, idx, ts)

        return TelemetryFrame(
            packet_id=packet_id,
            sim_time=sim_time,
            fields=fields,
            source="replay",
        )

    def _row_to_fields(
        self,
        row: pd.Series,
        df: pd.DataFrame,
        idx: int,
        ts: pd.Timestamp,
    ) -> dict[str, Any]:
        fields: dict[str, Any] = {}

        if idx < len(df) - 1:
            row_next = df.iloc[idx + 1]
            t0 = df.index[idx]
            t1 = df.index[idx + 1]
            dt = (t1 - t0).total_seconds()
            alpha = (ts - t0).total_seconds() / dt if dt > 0 else 0.0
            alpha = max(0.0, min(1.0, alpha))
        else:
            row_next = row
            alpha = 0.0

        for col in df.columns:
            v0 = row[col]
            v1 = row_next[col]
            if v0 is None or (isinstance(v0, float) and np.isnan(v0)):
                fields[col] = None
                continue
            # Numeric interpolation
            if isinstance(v0, (int, float)) and isinstance(v1, (int, float)):
                fields[col] = float(v0 + alpha * (v1 - v0))
            else:
                # String / categorical: forward-fill
                fields[col] = v0

        return fields

    def get_all_frames(self, sim_time: datetime) -> dict[str, TelemetryFrame]:
        result = {}
        for pid in self._frames:
            frame = self.get_frame(pid, sim_time)
            if frame:
                result[pid] = frame
        return result
