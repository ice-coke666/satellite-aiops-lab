"""Autonomous rules engine and FDIR logic."""
from __future__ import annotations

from datetime import datetime

from satellite_sim.core.types import (
    Command, FaultEvent, FaultSeverity, HealthAlert, SatelliteMode
)


class AutonomousRules:
    """IF-THEN rule engine for autonomous satellite responses."""

    RULES = [
        {
            "id": "power_safe_mode",
            "condition": lambda alerts, faults, mode: any(
                "母线电压" in a.field_name and a.severity == FaultSeverity.CRITICAL
                for a in alerts
            ),
            "action": "switch_mode:safe",
            "description": "母线欠压→切换安全模式",
        },
        {
            "id": "ttc_primary_switch",
            "condition": lambda alerts, faults, mode: any(
                f.fault_type == "ttc_primary_loss" for f in faults
            ),
            "action": "switch_ttc:backup",
            "description": "主测控失锁→切换备机",
        },
        {
            "id": "star_tracker_fallback",
            "condition": lambda alerts, faults, mode: any(
                f.fault_type == "star_tracker_a_blind" for f in faults
            ),
            "action": "set_attitude_mode:star_tracker_b",
            "description": "星敏A故障→切换星敏B主用",
        },
        {
            "id": "emergency_load_shed",
            "condition": lambda alerts, faults, mode: mode == SatelliteMode.EMERGENCY,
            "action": "power_off:non_critical_payloads",
            "description": "紧急模式→关断非关键载荷",
        },
        {
            "id": "wheel_failure_compensation",
            "condition": lambda alerts, faults, mode: any(
                "reaction_wheel" in f.fault_type for f in faults
            ),
            "action": "adjust_attitude_control:magnetic_torquer_primary",
            "description": "飞轮故障→磁力矩器补偿",
        },
    ]

    def __init__(self) -> None:
        self._fired: set[str] = set()  # Prevent repeated firing

    def evaluate(
        self,
        alerts: list[HealthAlert],
        faults: list[FaultEvent],
        mode: SatelliteMode,
        sim_time: datetime,
    ) -> list[Command]:
        commands = []
        for rule in self.RULES:
            rule_id = rule["id"]
            try:
                if rule["condition"](alerts, faults, mode):
                    if rule_id not in self._fired:
                        self._fired.add(rule_id)
                        cmd = self._make_command(rule["action"], sim_time)
                        if cmd:
                            print(f"[FDIR] Rule '{rule_id}': {rule['description']}")
                            commands.append(cmd)
                else:
                    self._fired.discard(rule_id)
            except Exception:
                pass
        return commands

    def _make_command(self, action: str, sim_time: datetime) -> Command | None:
        import uuid
        parts = action.split(":")
        if len(parts) != 2:
            return None
        act, param = parts
        return Command(
            command_id=f"auto_{uuid.uuid4().hex[:6]}",
            target_subsystem=act,
            action=act,
            parameters={"value": param},
            issued_by="fdir",
            timestamp=sim_time,
        )
