"""Persistent fault event log using SQLite."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from satellite_sim.core.types import FaultEvent, Command, HealthAlert


class FaultLog:
    def __init__(self, db_path: str = "satellite_sim.db") -> None:
        self._db_path = db_path
        self._initialized = False

    async def init(self) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS fault_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fault_id TEXT NOT NULL,
                    fault_type TEXT NOT NULL,
                    subsystem TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    injected_at TEXT NOT NULL,
                    resolved_at TEXT,
                    description TEXT
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS command_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    command_id TEXT NOT NULL,
                    target_subsystem TEXT NOT NULL,
                    action TEXT NOT NULL,
                    parameters TEXT,
                    issued_by TEXT,
                    timestamp TEXT NOT NULL,
                    result TEXT
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS health_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subsystem TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    value TEXT,
                    alert_type TEXT,
                    severity TEXT,
                    sim_time TEXT NOT NULL,
                    message TEXT
                )
            """)
            await db.commit()
        self._initialized = True

    async def log_fault(self, event: FaultEvent) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "INSERT INTO fault_events VALUES (NULL,?,?,?,?,?,?,?)",
                (event.fault_id, event.fault_type, event.subsystem,
                 event.severity.name, event.injected_at.isoformat(),
                 event.resolved_at.isoformat() if event.resolved_at else None,
                 event.description)
            )
            await db.commit()

    async def log_command(self, cmd: Command, result: str = "") -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "INSERT INTO command_log VALUES (NULL,?,?,?,?,?,?,?)",
                (cmd.command_id, cmd.target_subsystem, cmd.action,
                 json.dumps(cmd.parameters), cmd.issued_by,
                 cmd.timestamp.isoformat(), result)
            )
            await db.commit()

    async def log_alert(self, alert: HealthAlert) -> None:
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "INSERT INTO health_alerts VALUES (NULL,?,?,?,?,?,?,?)",
                (alert.subsystem, alert.field_name, str(alert.value),
                 alert.alert_type, alert.severity.name,
                 alert.sim_time.isoformat(), alert.message)
            )
            await db.commit()

    async def get_fault_history(self, limit: int = 50) -> list[dict]:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM fault_events ORDER BY id DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_command_history(self, limit: int = 50) -> list[dict]:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM command_log ORDER BY id DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]

    async def get_alert_history(self, limit: int = 50) -> list[dict]:
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM health_alerts ORDER BY id DESC LIMIT ?", (limit,)
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]
