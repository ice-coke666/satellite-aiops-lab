"""Simplified attitude dynamics model."""
from __future__ import annotations
import math
import numpy as np


class AttitudeModel:
    """Simplified attitude propagation using quaternion kinematics."""

    def __init__(self) -> None:
        # Quaternion [q0, q1, q2, q3]
        self._q = np.array([0.0158, 0.1130, 0.8913, -0.4388])
        self._q /= np.linalg.norm(self._q)
        # Angular velocity (rad/s)
        self._omega = np.array([0.006, -0.009, 0.002])
        # Wheel speeds (RPM): X, Y, Z, S
        self._wheel_speeds = np.array([1693.0, -596.5, 0.0, 1353.0])
        # Drift accumulator for faulty gyro
        self._gyro_drift = np.zeros(3)

    def update(
        self,
        dt_s: float,
        replay_omega: np.ndarray | None = None,
        replay_wheel_speeds: np.ndarray | None = None,
        fault_factors: dict | None = None,
    ) -> dict:
        fault_factors = fault_factors or {}

        # Use replay omega if available, else propagate
        if replay_omega is not None:
            omega = np.array(replay_omega, dtype=float)
        else:
            omega = self._omega.copy()

        # Apply gyro drift fault
        drift_rates = fault_factors.get("gyro_drift_rates", np.zeros(3))
        self._gyro_drift += drift_rates * dt_s
        omega_measured = omega + self._gyro_drift

        # Propagate quaternion: dq/dt = 0.5 * Ω(ω) * q
        Omega = np.array([
            [0,        -omega[0], -omega[1], -omega[2]],
            [omega[0],  0,         omega[2], -omega[1]],
            [omega[1], -omega[2],  0,         omega[0]],
            [omega[2],  omega[1], -omega[0],  0       ],
        ])
        dq = 0.5 * Omega @ self._q
        self._q += dq * dt_s
        self._q /= np.linalg.norm(self._q)

        # Wheel speeds
        if replay_wheel_speeds is not None:
            self._wheel_speeds = np.array(replay_wheel_speeds, dtype=float)

        # Apply wheel failure faults
        for i, axis in enumerate(["x", "y", "z", "s"]):
            key = f"wheel_{axis}_factor"
            self._wheel_speeds[i] *= fault_factors.get(key, 1.0)

        # Attitude angles from quaternion (simplified roll/pitch/yaw)
        q0, q1, q2, q3 = self._q
        roll = math.atan2(2*(q0*q1+q2*q3), 1-2*(q1**2+q2**2))
        pitch = math.asin(max(-1.0, min(1.0, 2*(q0*q2-q3*q1))))
        yaw = math.atan2(2*(q0*q3+q1*q2), 1-2*(q2**2+q3**2))

        return {
            "_physics_attitude_x": math.degrees(roll),
            "_physics_attitude_y": math.degrees(pitch),
            "_physics_attitude_z": math.degrees(yaw),
            "_physics_omega_x": float(omega_measured[0]),
            "_physics_omega_y": float(omega_measured[1]),
            "_physics_omega_z": float(omega_measured[2]),
            "_physics_wheel_x": float(self._wheel_speeds[0]),
            "_physics_wheel_y": float(self._wheel_speeds[1]),
            "_physics_wheel_z": float(self._wheel_speeds[2]),
            "_physics_wheel_s": float(self._wheel_speeds[3]),
        }
