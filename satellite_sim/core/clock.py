"""Simulation clock supporting real-time and accelerated playback."""
from __future__ import annotations

import time
from datetime import datetime, timezone


class SimulationClock:
    def __init__(self) -> None:
        self._sim_time: datetime | None = None
        self._real_start: float = 0.0
        self._sim_start: datetime | None = None
        self.speed_factor: float = 10.0
        self._paused: bool = False
        self._pause_real_time: float = 0.0
        self._accumulated_real_s: float = 0.0

    def start(self, sim_start: datetime, speed: float = 10.0) -> None:
        self._sim_start = sim_start
        self._sim_time = sim_start
        self.speed_factor = speed
        self._real_start = time.monotonic()
        self._paused = False
        self._accumulated_real_s = 0.0

    def pause(self) -> None:
        if not self._paused:
            self._paused = True
            self._pause_real_time = time.monotonic()

    def resume(self) -> None:
        if self._paused:
            paused_duration = time.monotonic() - self._pause_real_time
            self._real_start += paused_duration
            self._paused = False

    def set_speed(self, factor: float) -> None:
        # Recalibrate so current sim_time stays consistent
        if self._sim_time and self._sim_start:
            sim_elapsed = (self._sim_time - self._sim_start).total_seconds()
            real_elapsed = sim_elapsed / max(self.speed_factor, 0.001)
            self._real_start = time.monotonic() - real_elapsed
        self.speed_factor = max(0.1, min(factor, 1000.0))

    def now(self) -> datetime:
        if self._sim_time is None:
            return datetime.now(timezone.utc)
        if self._paused:
            return self._sim_time
        real_elapsed = time.monotonic() - self._real_start
        sim_elapsed_s = real_elapsed * self.speed_factor
        from datetime import timedelta
        return self._sim_start + timedelta(seconds=sim_elapsed_s)

    def advance(self, real_delta_s: float) -> datetime:
        self._sim_time = self.now()
        return self._sim_time

    def elapsed_sim_seconds(self) -> float:
        if self._sim_start is None:
            return 0.0
        return (self.now() - self._sim_start).total_seconds()

    @property
    def is_paused(self) -> bool:
        return self._paused
