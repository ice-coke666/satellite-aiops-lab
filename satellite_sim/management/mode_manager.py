"""Mode manager: FSM for satellite operational modes."""
from __future__ import annotations

from satellite_sim.core.types import SatelliteMode, FaultSeverity, HealthAlert


class ModeManager:
    """
    FSM transitions:
    NORMAL ↔ SAFE ↔ EMERGENCY
    Any mode → DETUMBLING (high angular rates)
    """

    # Bus voltage thresholds
    BUS_SAFE_V = 27.5
    BUS_NORMAL_V = 28.5
    # Angular rate threshold for detumbling (deg/s)
    DETUMBLE_RATE = 2.0

    def __init__(self) -> None:
        self._mode = SatelliteMode.NORMAL
        self._mode_tick = 0  # ticks in current mode

    @property
    def mode(self) -> SatelliteMode:
        return self._mode

    def evaluate(self, alerts: list[HealthAlert], active_fault_count: int,
                 bus_voltage: float | None, ang_rate: float | None) -> SatelliteMode:
        """Evaluate and possibly transition mode. Returns new mode."""
        self._mode_tick += 1

        # Check detumbling condition
        if ang_rate is not None and abs(ang_rate) > self.DETUMBLE_RATE:
            return self._transition(SatelliteMode.DETUMBLING)

        # Exit detumbling when rates settle
        if self._mode == SatelliteMode.DETUMBLING:
            if ang_rate is None or abs(ang_rate) < 0.5:
                return self._transition(SatelliteMode.SAFE)

        critical_alerts = [a for a in alerts if a.severity == FaultSeverity.CRITICAL]
        fatal_alerts = [a for a in alerts if a.severity == FaultSeverity.FATAL]

        if fatal_alerts or (bus_voltage is not None and bus_voltage < 26.0):
            return self._transition(SatelliteMode.EMERGENCY)

        if critical_alerts or active_fault_count > 2 or (
            bus_voltage is not None and bus_voltage < self.BUS_SAFE_V
        ):
            if self._mode == SatelliteMode.NORMAL:
                return self._transition(SatelliteMode.SAFE)

        # Recovery to NORMAL
        if self._mode in (SatelliteMode.SAFE, SatelliteMode.EMERGENCY):
            if not critical_alerts and active_fault_count == 0 and (
                bus_voltage is None or bus_voltage > self.BUS_NORMAL_V
            ) and self._mode_tick > 30:
                return self._transition(SatelliteMode.NORMAL)

        return self._mode

    def _transition(self, new_mode: SatelliteMode) -> SatelliteMode:
        if new_mode != self._mode:
            print(f"[ModeManager] {self._mode.value} → {new_mode.value}")
            self._mode = new_mode
            self._mode_tick = 0
        return self._mode

    def force_mode(self, mode: SatelliteMode) -> None:
        self._transition(mode)
