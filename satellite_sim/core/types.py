"""Core data types and dataclasses for the satellite simulation."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
import math


def _to_python(v: Any) -> Any:
    """Convert numpy/pandas scalars to plain Python types for JSON serialization."""
    if v is None:
        return None
    try:
        import numpy as np
        if isinstance(v, (np.integer,)):
            return int(v)
        if isinstance(v, (np.floating,)):
            fv = float(v)
            return None if (math.isnan(fv) or math.isinf(fv)) else fv
        if isinstance(v, np.bool_):
            return bool(v)
    except ImportError:
        pass
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


class SatelliteMode(Enum):
    NORMAL = "normal"
    SAFE = "safe"
    EMERGENCY = "emergency"
    DETUMBLING = "detumbling"


class SubsystemStatus(Enum):
    NOMINAL = "nominal"
    DEGRADED = "degraded"
    FAILED = "failed"
    UNKNOWN = "unknown"


class FaultSeverity(Enum):
    INFO = 1
    WARNING = 2
    CRITICAL = 3
    FATAL = 4


@dataclass
class TelemetryFrame:
    """Single snapshot of one packet at one simulation timestamp."""
    packet_id: str
    sim_time: datetime
    fields: dict[str, Any]
    source: str = "replay"   # "replay" | "physics" | "hybrid"
    faults_active: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "packet_id": self.packet_id,
            "sim_time": self.sim_time.isoformat(),
            "fields": {k: _to_python(v) for k, v in self.fields.items()},
            "source": self.source,
            "faults_active": self.faults_active,
        }


@dataclass
class FaultEvent:
    fault_id: str
    fault_type: str
    subsystem: str
    severity: FaultSeverity
    injected_at: datetime
    resolved_at: datetime | None = None
    description: str = ""
    effects: list[dict] = field(default_factory=list)

    @property
    def is_active(self) -> bool:
        return self.resolved_at is None

    def to_dict(self) -> dict:
        return {
            "fault_id": self.fault_id,
            "fault_type": self.fault_type,
            "subsystem": self.subsystem,
            "severity": self.severity.name,
            "injected_at": self.injected_at.isoformat(),
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "description": self.description,
            "is_active": self.is_active,
        }


@dataclass
class SatelliteState:
    """Top-level composite state published on every simulation tick."""
    sim_time: datetime
    mode: SatelliteMode
    subsystem_status: dict[str, SubsystemStatus]
    telemetry: dict[str, TelemetryFrame]
    active_faults: list[FaultEvent]
    elapsed_s: float = 0.0

    def to_dict(self) -> dict:
        return {
            "sim_time": self.sim_time.isoformat(),
            "mode": self.mode.value,
            "subsystem_status": {k: v.value for k, v in self.subsystem_status.items()},
            "telemetry": {k: v.to_dict() for k, v in self.telemetry.items()},
            "active_faults": [f.to_dict() for f in self.active_faults],
            "elapsed_s": self.elapsed_s,
        }


@dataclass
class Command:
    command_id: str
    target_subsystem: str
    action: str
    parameters: dict[str, Any]
    issued_by: str = "operator"
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "command_id": self.command_id,
            "target_subsystem": self.target_subsystem,
            "action": self.action,
            "parameters": self.parameters,
            "issued_by": self.issued_by,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class HealthAlert:
    subsystem: str
    field_name: str
    value: Any
    threshold: Any
    alert_type: str    # "high" | "low" | "anomaly"
    severity: FaultSeverity
    sim_time: datetime
    message: str

    def to_dict(self) -> dict:
        return {
            "subsystem": self.subsystem,
            "field_name": self.field_name,
            "value": self.value,
            "threshold": self.threshold,
            "alert_type": self.alert_type,
            "severity": self.severity.name,
            "sim_time": self.sim_time.isoformat(),
            "message": self.message,
        }
