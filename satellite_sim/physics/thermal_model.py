"""Simplified thermal model."""
from __future__ import annotations
import math


class ThermalModel:
    """Per-zone simplified thermal balance model."""

    # Thermal zones: name -> (mass_g, Cp_J_per_gK, Q_solar_W, Q_radiate_W)
    ZONES = {
        "battery": (500, 0.9, 0.5, 0.3),
        "solar_panel": (200, 0.7, 15.0, 12.0),
        "electronics": (300, 0.85, 2.0, 1.5),
        "star_tracker": (150, 0.8, 0.3, 0.2),
    }

    def __init__(self, config: dict) -> None:
        self.orbit_period_s: float = config.get("orbit_period_s", 5700)
        self.eclipse_fraction: float = config.get("eclipse_fraction", 0.35)
        self._temps: dict[str, float] = {
            "battery": 12.7,
            "solar_panel": 65.0,
            "electronics": 20.0,
            "star_tracker": 15.0,
        }

    def is_eclipse(self, elapsed_s: float) -> bool:
        phase = (elapsed_s % self.orbit_period_s) / self.orbit_period_s
        return phase >= (1.0 - self.eclipse_fraction)

    def update(
        self,
        elapsed_s: float,
        dt_s: float,
        fault_factors: dict[str, float] | None = None,
    ) -> dict[str, float]:
        fault_factors = fault_factors or {}
        in_eclipse = self.is_eclipse(elapsed_s)
        eclipse_scale = 0.0 if in_eclipse else 1.0

        result = {}
        for zone, (mass, Cp, Q_solar, Q_rad) in self.ZONES.items():
            Q_in = Q_solar * eclipse_scale
            Q_out = Q_rad * (1.0 + 0.01 * (self._temps[zone] - 20.0))

            heater_fault = fault_factors.get(f"heater_{zone}", 1.0)
            Q_heater = heater_fault * 0.5

            dT = (Q_in + Q_heater - Q_out) * dt_s / (mass * Cp / 1000.0)
            self._temps[zone] = max(-40.0, min(80.0, self._temps[zone] + dT))
            result[f"_physics_temp_{zone}"] = self._temps[zone]

        return result
