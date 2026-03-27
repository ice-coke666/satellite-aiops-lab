"""Health monitor: threshold checks on telemetry fields."""
from __future__ import annotations

from datetime import datetime

from satellite_sim.core.types import (
    FaultSeverity, HealthAlert, SatelliteState, SubsystemStatus
)


# Thresholds: (packet_id, field_pattern, low_warn, low_crit, high_warn, high_crit)
THRESHOLDS = [
    # Power
    ("0x3030", "母线电压", 27.0, 26.0, 32.0, 33.0),
    ("0x3030", "蓄电池电流", -8.0, -12.0, 10.0, 15.0),
    ("0x0821", "ZTMS005-太阳电池阵1电压", 5.0, 0.1, 25.0, 30.0),
    # Thermal
    ("0x0823", "ZTMS211-蓄电池测温1", -5.0, -15.0, 40.0, 50.0),
    ("0x0823", "ZTMS212-蓄电池测温2", -5.0, -15.0, 40.0, 50.0),
    ("0x0823", "ZTMS213-+X展开式帆板温度", -20.0, -40.0, 80.0, 95.0),
    # ADCS
    ("0x090D", "ZTMK034-Z轮转速", -8000.0, -9000.0, 8000.0, 9000.0),
    ("0x090D", "ZTMK032-X轮转速", -8000.0, -9000.0, 8000.0, 9000.0),
    ("0x090D", "ZTMK033-Y轮转速", -8000.0, -9000.0, 8000.0, 9000.0),
    # Bus voltage from integrated packet
    ("0x0826", "ZTMD214-母线电压", 27.0, 26.0, 32.0, 33.0),
]


class HealthMonitor:
    def __init__(self) -> None:
        self._alert_history: list[HealthAlert] = []

    def check(self, state: SatelliteState) -> list[HealthAlert]:
        """Check all thresholds and return new alerts."""
        alerts = []
        for (pid, field, lo_w, lo_c, hi_w, hi_c) in THRESHOLDS:
            frame = state.telemetry.get(pid)
            if frame is None:
                continue
            value = frame.fields.get(field)
            if value is None or not isinstance(value, (int, float)):
                continue
            alert = self._check_value(state.sim_time, pid, field, float(value),
                                       lo_w, lo_c, hi_w, hi_c)
            if alert:
                alerts.append(alert)

        self._alert_history.extend(alerts)
        return alerts

    def _check_value(
        self, sim_time: datetime, subsystem: str, field: str, value: float,
        lo_w: float, lo_c: float, hi_w: float, hi_c: float
    ) -> HealthAlert | None:
        if value <= lo_c:
            return HealthAlert(subsystem, field, value, lo_c, "low",
                               FaultSeverity.CRITICAL, sim_time,
                               f"{field} critically low: {value:.3f}")
        if value <= lo_w:
            return HealthAlert(subsystem, field, value, lo_w, "low",
                               FaultSeverity.WARNING, sim_time,
                               f"{field} low warning: {value:.3f}")
        if value >= hi_c:
            return HealthAlert(subsystem, field, value, hi_c, "high",
                               FaultSeverity.CRITICAL, sim_time,
                               f"{field} critically high: {value:.3f}")
        if value >= hi_w:
            return HealthAlert(subsystem, field, value, hi_w, "high",
                               FaultSeverity.WARNING, sim_time,
                               f"{field} high warning: {value:.3f}")
        return None

    def assess_subsystem_status(self, state: SatelliteState) -> dict[str, SubsystemStatus]:
        """Return status for each subsystem based on active faults and alerts."""
        status: dict[str, SubsystemStatus] = {}
        active_subsystems = {"power", "adcs", "thermal", "ttc", "gnss", "payload", "star_mgmt"}

        # Determine from active faults
        fault_subsystems: dict[str, FaultSeverity] = {}
        for fault in state.active_faults:
            existing = fault_subsystems.get(fault.subsystem, FaultSeverity.INFO)
            if fault.severity.value > existing.value:
                fault_subsystems[fault.subsystem] = fault.severity

        for sub in active_subsystems:
            sev = fault_subsystems.get(sub, None)
            if sev is None:
                status[sub] = SubsystemStatus.NOMINAL
            elif sev == FaultSeverity.INFO:
                status[sub] = SubsystemStatus.NOMINAL
            elif sev == FaultSeverity.WARNING:
                status[sub] = SubsystemStatus.DEGRADED
            else:
                status[sub] = SubsystemStatus.FAILED

        return status
