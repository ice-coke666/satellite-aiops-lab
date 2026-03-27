"""Central telemetry state store with ring-buffer history."""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
from typing import Any

from satellite_sim.core.types import SatelliteState, TelemetryFrame


class TelemetryStateStore:
    """Thread-safe central state store. Single writer (sim loop), many readers."""

    def __init__(self, max_history: int = 3600) -> None:
        self._current: SatelliteState | None = None
        self._history: dict[str, deque[TelemetryFrame]] = {}
        self._max_history = max_history
        self._lock = asyncio.Lock()

    async def update(self, state: SatelliteState) -> None:
        async with self._lock:
            self._current = state
            for packet_id, frame in state.telemetry.items():
                if packet_id not in self._history:
                    self._history[packet_id] = deque(maxlen=self._max_history)
                self._history[packet_id].append(frame)

    def get_current(self) -> SatelliteState | None:
        return self._current

    def get_history(self, packet_id: str, last_n: int = 60) -> list[TelemetryFrame]:
        buf = self._history.get(packet_id, deque())
        frames = list(buf)
        return frames[-last_n:] if last_n > 0 else frames

    def get_field_series(
        self, packet_id: str, field: str, last_n: int = 60
    ) -> list[tuple[datetime, Any]]:
        """Return [(sim_time, value), ...] for a specific field."""
        frames = self.get_history(packet_id, last_n)
        return [
            (f.sim_time, f.fields.get(field))
            for f in frames
            if field in f.fields
        ]

    def list_packet_ids(self) -> list[str]:
        return list(self._history.keys())

    def snapshot(self) -> dict:
        """Return JSON-serializable snapshot of current state."""
        if self._current is None:
            return {}
        return self._current.to_dict()


# Global singleton
_store: TelemetryStateStore | None = None


def get_state_store() -> TelemetryStateStore:
    global _store
    if _store is None:
        _store = TelemetryStateStore()
    return _store
