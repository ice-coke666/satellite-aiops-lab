"""Simplified power model for dynamic simulation."""
from __future__ import annotations
import math


class PowerModel:
    """
    Hybrid power model that augments replay data with physics dynamics.
    Computes solar current, battery SOC, and bus voltage.
    """

    def __init__(self, config: dict) -> None:
        self.orbit_period_s: float = config.get("orbit_period_s", 5700)
        self.eclipse_fraction: float = config.get("eclipse_fraction", 0.35)
        self.battery_capacity_ah: float = config.get("battery_capacity_ah", 10.0)
        self.bus_nominal_v: float = config.get("bus_nominal_v", 29.7)
        self.bus_min_v: float = config.get("bus_min_v", 26.0)
        self._soc: float = 0.85      # State of charge 0-1
        self._prev_time_s: float | None = None

    def is_eclipse(self, elapsed_s: float) -> bool:
        """Returns True if satellite is in eclipse based on orbital position."""
        phase = (elapsed_s % self.orbit_period_s) / self.orbit_period_s
        eclipse_start = 1.0 - self.eclipse_fraction
        return phase >= eclipse_start

    def update(
        self,
        elapsed_s: float,
        replay_solar_current: float,
        replay_bus_current: float,
        dt_s: float,
        fault_factors: dict[str, float] | None = None,
    ) -> dict[str, float]:
        """
        Compute physics-augmented power telemetry.
        Returns dict of computed values.
        """
        fault_factors = fault_factors or {}
        in_eclipse = self.is_eclipse(elapsed_s)

        # Solar current: replay baseline × eclipse × fault factor
        solar_scale = 0.0 if in_eclipse else 1.0
        solar_current = replay_solar_current * solar_scale
        for key, factor in fault_factors.items():
            if "solar" in key.lower():
                solar_current *= factor

        # Battery dynamics
        load_current = max(replay_bus_current, 0.5)   # min 0.5A load
        charge_current = solar_current - load_current
        dsoc = (charge_current * dt_s) / (self.battery_capacity_ah * 3600)
        self._soc = max(0.05, min(1.0, self._soc + dsoc))

        # Bus voltage: 26V at 0% SOC → 31V at 100% SOC
        bus_voltage = self.bus_min_v + self._soc * (31.0 - self.bus_min_v)
        battery_current = -charge_current  # negative = charging

        return {
            "_physics_solar_current_total": solar_current,
            "_physics_bus_voltage": bus_voltage,
            "_physics_battery_current": battery_current,
            "_physics_soc": self._soc,
            "_physics_in_eclipse": float(in_eclipse),
        }
