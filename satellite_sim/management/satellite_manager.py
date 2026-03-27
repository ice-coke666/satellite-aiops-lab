"""Main satellite manager: simulation loop orchestrator."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import numpy as np

from satellite_sim.core.clock import SimulationClock
from satellite_sim.core.event_bus import get_event_bus
from satellite_sim.core.state_store import get_state_store
from satellite_sim.core.types import (
    Command, FaultEvent, FaultSeverity, SatelliteMode, SatelliteState,
    SubsystemStatus, TelemetryFrame,
)
from satellite_sim.data.csv_loader import CSVLoader
from satellite_sim.data.replay_engine import ReplayEngine
from satellite_sim.fault.fault_catalog import FaultCatalog
from satellite_sim.fault.fault_injector import FaultInjector
from satellite_sim.fault.fault_log import FaultLog
from satellite_sim.management.autonomous_rules import AutonomousRules
from satellite_sim.management.health_monitor import HealthMonitor
from satellite_sim.management.mode_manager import ModeManager
from satellite_sim.physics.attitude_model import AttitudeModel
from satellite_sim.physics.power_model import PowerModel
from satellite_sim.physics.thermal_model import ThermalModel


class SatelliteManager:
    """Top-level orchestrator: drives the simulation tick loop."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.clock = SimulationClock()
        self.event_bus = get_event_bus()
        self.state_store = get_state_store()

        sim_cfg = config.get("simulation", {})
        self.tick_interval = sim_cfg.get("tick_interval_s", 0.1)
        speed = sim_cfg.get("speed_factor", 10.0)

        data_cfg = config.get("data", {})
        self.csv_loader = CSVLoader(data_cfg["path"], data_cfg["packets"])
        self.replay_engine: ReplayEngine | None = None

        phys_cfg = config.get("physics", {})
        self.power_model = PowerModel(phys_cfg)
        self.thermal_model = ThermalModel(phys_cfg)
        self.attitude_model = AttitudeModel()

        catalog_path = config.get("catalog_path", "config/fault_catalog.yaml")
        self.fault_catalog = FaultCatalog(catalog_path)
        self.fault_injector = FaultInjector(self.fault_catalog)
        self.fault_log = FaultLog()

        self.health_monitor = HealthMonitor()
        self.mode_manager = ModeManager()
        self.auto_rules = AutonomousRules()

        self._speed = speed
        self._running = False
        self._command_queue: asyncio.Queue[Command] = asyncio.Queue()
        self._pending_faults: list[tuple[str, datetime]] = []
        self._pending_removals: list[str] = []

    async def initialize(self) -> datetime:
        """Load data, set up simulation time."""
        await self.fault_log.init()
        frames = self.csv_loader.load_all()
        loop = self.config.get("simulation", {}).get("loop", True)
        self.replay_engine = ReplayEngine(frames, loop=loop)
        time_range = self.csv_loader.get_time_range()
        if time_range is None:
            raise RuntimeError("No CSV data loaded")
        start_time = time_range[0].to_pydatetime()
        self.clock.start(start_time, self._speed)
        print(f"[SatelliteManager] Simulation starts at {start_time}")
        return start_time

    async def run(self) -> None:
        """Main simulation loop."""
        self._running = True
        prev_sim_time = self.clock.now()
        while self._running:
            loop_start = time.monotonic()

            sim_time = self.clock.now()
            dt_s = max(0.01, (sim_time - prev_sim_time).total_seconds())
            elapsed_s = self.clock.elapsed_sim_seconds()
            prev_sim_time = sim_time

            # Process queued commands and fault requests
            await self._process_queued()

            # Get replay telemetry for all packets
            all_frames = self.replay_engine.get_all_frames(sim_time)

            # Apply physics augmentation
            all_frames = self._apply_physics(all_frames, elapsed_s, dt_s)

            # Apply fault injections
            for pid, frame in all_frames.items():
                self.fault_injector.apply_to_frame(frame, dt_s)

            # Build satellite state
            active_faults = self.fault_injector.get_active()
            alerts = self.health_monitor.check(
                SatelliteState(sim_time, self.mode_manager.mode, {}, all_frames, active_faults, elapsed_s)
            )

            # Extract key metrics for mode evaluation
            bus_v = self._get_field(all_frames, "0x0826", "ZTMD214-母线电压")
            if bus_v is None:
                bus_v = self._get_field(all_frames, "0x3030", "母线电压")
            ang_rate = self._get_angular_rate(all_frames)

            new_mode = self.mode_manager.evaluate(alerts, len(active_faults), bus_v, ang_rate)
            subsystem_status = self.health_monitor.assess_subsystem_status(
                SatelliteState(sim_time, new_mode, {}, all_frames, active_faults, elapsed_s)
            )

            state = SatelliteState(
                sim_time=sim_time,
                mode=new_mode,
                subsystem_status=subsystem_status,
                telemetry=all_frames,
                active_faults=active_faults,
                elapsed_s=elapsed_s,
            )

            await self.state_store.update(state)

            # Evaluate autonomous rules
            auto_cmds = self.auto_rules.evaluate(alerts, active_faults, new_mode, sim_time)
            for cmd in auto_cmds:
                await self.fault_log.log_command(cmd, "auto_executed")

            # Publish events
            self.event_bus.publish("telemetry.updated", state)
            self.event_bus.publish("sim.tick", sim_time)
            for alert in alerts:
                self.event_bus.publish("health.alert", alert)
                await self.fault_log.log_alert(alert)

            await self.event_bus.dispatch_all()

            # Sleep to maintain tick rate
            elapsed_real = time.monotonic() - loop_start
            sleep_time = max(0.0, self.tick_interval - elapsed_real)
            await asyncio.sleep(sleep_time)

    def stop(self) -> None:
        self._running = False

    async def _process_queued(self) -> None:
        """Process pending fault injections and command queue."""
        sim_time = self.clock.now()

        for fault_type in list(self._pending_faults):
            event = self.fault_injector.inject(fault_type[0], sim_time)
            if event:
                self.event_bus.publish("fault.injected", event)
                await self.fault_log.log_fault(event)
                print(f"[Manager] Fault injected: {fault_type[0]}")
        self._pending_faults.clear()

        for fid in list(self._pending_removals):
            removed = self.fault_injector.remove(fid, sim_time)
            if removed:
                self.event_bus.publish("fault.resolved", fid)
                print(f"[Manager] Fault removed: {fid}")
        self._pending_removals.clear()

        while not self._command_queue.empty():
            try:
                cmd = self._command_queue.get_nowait()
                result = self._execute_command(cmd)
                await self.fault_log.log_command(cmd, result)
                self.event_bus.publish("command.executed", (cmd, result))
            except asyncio.QueueEmpty:
                break

    def _execute_command(self, cmd: Command) -> str:
        action = cmd.action
        params = cmd.parameters
        if action == "switch_mode":
            mode_str = params.get("value", "safe")
            mode_map = {m.value: m for m in SatelliteMode}
            new_mode = mode_map.get(mode_str, SatelliteMode.SAFE)
            self.mode_manager.force_mode(new_mode)
            return f"Mode switched to {new_mode.value}"
        elif action == "set_speed":
            speed = float(params.get("value", 10))
            self.clock.set_speed(speed)
            return f"Speed set to {speed}x"
        elif action == "pause":
            self.clock.pause()
            return "Simulation paused"
        elif action == "resume":
            self.clock.resume()
            return "Simulation resumed"
        elif action == "inject_fault":
            fault_type = params.get("fault_type", "")
            self._pending_faults.append((fault_type, self.clock.now()))
            return f"Fault {fault_type} queued for injection"
        elif action == "remove_fault":
            fault_id = params.get("fault_id", "")
            self._pending_removals.append(fault_id)
            return f"Fault {fault_id} queued for removal"
        return f"Unknown command: {action}"

    def queue_command(self, cmd: Command) -> None:
        self._command_queue.put_nowait(cmd)

    def queue_fault_injection(self, fault_type: str) -> None:
        self._pending_faults.append((fault_type, self.clock.now()))

    def queue_fault_removal(self, fault_id: str) -> None:
        self._pending_removals.append(fault_id)

    def _apply_physics(
        self, frames: dict[str, TelemetryFrame], elapsed_s: float, dt_s: float
    ) -> dict[str, TelemetryFrame]:
        # Power physics
        solar_current = 0.0
        bus_current = 1.8
        if "0x0826" in frames:
            f = frames["0x0826"].fields
            solar_current = (
                (f.get("ZTMD216-太阳电池阵1电流") or 0) +
                (f.get("ZTMD217-太阳电池阵2电流") or 0)
            )
            bus_current = abs(f.get("ZTMD215-母线电流") or 1.8)

        phys_power = self.power_model.update(elapsed_s, solar_current, bus_current, dt_s)
        if "0x0826" in frames:
            frames["0x0826"].fields.update(phys_power)
            frames["0x0826"].source = "hybrid"

        # Thermal physics
        phys_thermal = self.thermal_model.update(elapsed_s, dt_s)
        if "0x0823" in frames:
            frames["0x0823"].fields.update(phys_thermal)
            frames["0x0823"].source = "hybrid"

        # Attitude physics
        omega = None
        wheel_speeds = None
        if "0x090D" in frames:
            f = frames["0x090D"].fields
            ox = f.get("ZTMK018-角速度X")
            oy = f.get("ZTMK019-角速度Y")
            oz = f.get("ZTMK020-角速度Z")
            if all(v is not None for v in [ox, oy, oz]):
                omega = np.array([ox, oy, oz], dtype=float)
            wx = f.get("ZTMK032-X轮转速")
            wy = f.get("ZTMK033-Y轮转速")
            wz = f.get("ZTMK034-Z轮转速")
            ws = f.get("ZTMK035-S轮转速")
            if all(v is not None for v in [wx, wy, wz, ws]):
                wheel_speeds = np.array([wx, wy, wz, ws], dtype=float)

        phys_attitude = self.attitude_model.update(dt_s, omega, wheel_speeds)
        if "0x090D" in frames:
            frames["0x090D"].fields.update(phys_attitude)
            frames["0x090D"].source = "hybrid"

        return frames

    def _get_field(self, frames: dict, packet_id: str, field: str) -> float | None:
        frame = frames.get(packet_id)
        if frame is None:
            return None
        v = frame.fields.get(field)
        if isinstance(v, (int, float)):
            return float(v)
        return None

    def _get_angular_rate(self, frames: dict) -> float | None:
        """Return magnitude of angular velocity in deg/s."""
        frame = frames.get("0x090D")
        if frame is None:
            return None
        ox = frame.fields.get("ZTMK018-角速度X")
        oy = frame.fields.get("ZTMK019-角速度Y")
        oz = frame.fields.get("ZTMK020-角速度Z")
        if all(isinstance(v, (int, float)) for v in [ox, oy, oz]):
            import math
            return math.degrees(math.sqrt(ox**2 + oy**2 + oz**2))
        return None
