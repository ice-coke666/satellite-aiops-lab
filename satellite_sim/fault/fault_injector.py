"""Fault injector: applies and tracks active faults."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from satellite_sim.core.types import FaultEvent, FaultSeverity, TelemetryFrame
from satellite_sim.fault.fault_catalog import FaultCatalog


_SEVERITY_MAP = {
    "info": FaultSeverity.INFO,
    "warning": FaultSeverity.WARNING,
    "critical": FaultSeverity.CRITICAL,
    "fatal": FaultSeverity.FATAL,
}


class FaultInjector:
    def __init__(self, catalog: FaultCatalog) -> None:
        self._catalog = catalog
        self._active: dict[str, FaultEvent] = {}
        self._fault_drift_state: dict[str, float] = {}  # fault_instance_id -> accum

    def inject(self, fault_type: str, sim_time: datetime) -> FaultEvent | None:
        definition = self._catalog.get(fault_type)
        if definition is None:
            return None
        instance_id = f"{fault_type}_{uuid.uuid4().hex[:6]}"
        event = FaultEvent(
            fault_id=instance_id,
            fault_type=fault_type,
            subsystem=definition.get("subsystem", "unknown"),
            severity=_SEVERITY_MAP.get(definition.get("severity", "warning"), FaultSeverity.WARNING),
            injected_at=sim_time,
            description=definition.get("description", ""),
            effects=definition.get("effects", []),
        )
        self._active[instance_id] = event
        return event

    def remove(self, fault_id: str, sim_time: datetime) -> bool:
        if fault_id in self._active:
            self._active[fault_id].resolved_at = sim_time
            del self._active[fault_id]
            self._fault_drift_state.pop(fault_id, None)
            return True
        return False

    def remove_all(self, sim_time: datetime) -> int:
        count = len(self._active)
        for fid in list(self._active.keys()):
            self.remove(fid, sim_time)
        return count

    def get_active(self) -> list[FaultEvent]:
        return list(self._active.values())

    def apply_to_frame(self, frame: TelemetryFrame, dt_s: float) -> TelemetryFrame:
        """Apply all active fault effects to a telemetry frame. Modifies in-place."""
        active = [f for f in self._active.values() if f.subsystem in (frame.packet_id, "any") or True]
        active = [f for f in self._active.values()]

        for fault in active:
            for effect in fault.effects:
                pattern = effect.get("field_pattern", "")
                effect_type = effect.get("type", "")
                self._apply_effect(frame, fault.fault_id, pattern, effect_type, effect, dt_s)

            if fault.fault_id not in frame.faults_active:
                frame.faults_active.append(fault.fault_id)

        return frame

    def _apply_effect(
        self,
        frame: TelemetryFrame,
        fault_id: str,
        pattern: str,
        effect_type: str,
        effect: dict,
        dt_s: float,
    ) -> None:
        regex = re.compile(pattern)
        matching_fields = [k for k in frame.fields if regex.search(k)]

        for field in matching_fields:
            v = frame.fields[field]
            if v is None:
                continue

            if effect_type == "set_value":
                frame.fields[field] = effect.get("value", v)

            elif effect_type == "multiply":
                if isinstance(v, (int, float)):
                    frame.fields[field] = float(v) * effect.get("factor", 1.0)

            elif effect_type == "add_offset":
                if isinstance(v, (int, float)):
                    frame.fields[field] = float(v) + effect.get("offset", 0.0)

            elif effect_type == "set_string":
                frame.fields[field] = effect.get("value", v)

            elif effect_type == "exponential_decay":
                if isinstance(v, (int, float)):
                    key = f"{fault_id}_{field}"
                    current = self._fault_drift_state.get(key, float(v))
                    target = effect.get("target", 0.0)
                    tau = effect.get("time_constant", 30.0)
                    current += (target - current) * (dt_s / tau)
                    self._fault_drift_state[key] = current
                    frame.fields[field] = current

            elif effect_type == "linear_drift":
                if isinstance(v, (int, float)):
                    key = f"{fault_id}_{field}"
                    accum = self._fault_drift_state.get(key, 0.0)
                    accum += effect.get("rate_per_s", 0.0) * dt_s
                    self._fault_drift_state[key] = accum
                    frame.fields[field] = float(v) + accum

            elif effect_type == "increment":
                if isinstance(v, (int, float)):
                    frame.fields[field] = float(v) + effect.get("delta", 1)

            elif effect_type == "increment_random":
                if isinstance(v, (int, float)):
                    import random
                    frame.fields[field] = float(v) + random.randint(0, effect.get("max_delta", 1))
