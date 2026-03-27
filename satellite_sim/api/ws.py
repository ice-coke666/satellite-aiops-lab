"""WebSocket real-time telemetry push."""
from __future__ import annotations

import asyncio
import json
from typing import Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from satellite_sim.core.event_bus import get_event_bus
from satellite_sim.core.state_store import get_state_store
from satellite_sim.core.types import FaultEvent, HealthAlert, SatelliteState

ws_router = APIRouter()

# Connected WebSocket clients
_clients: Set[WebSocket] = set()


async def broadcast(message: dict) -> None:
    disconnected = set()
    data = json.dumps(message, ensure_ascii=False, default=str)
    for ws in _clients.copy():
        try:
            await ws.send_text(data)
        except Exception:
            disconnected.add(ws)
    _clients.difference_update(disconnected)


def _on_telemetry_updated(state: SatelliteState) -> None:
    """Called by event bus on each tick. Schedules broadcast."""
    msg = {
        "type": "telemetry",
        "sim_time": state.sim_time.isoformat(),
        "mode": state.mode.value,
        "elapsed_s": state.elapsed_s,
        "subsystem_status": {k: v.value for k, v in state.subsystem_status.items()},
        "active_fault_count": len(state.active_faults),
        "active_faults": [f.to_dict() for f in state.active_faults],
        # Key metrics for dashboard charts
        "metrics": _extract_metrics(state),
    }
    asyncio.ensure_future(broadcast(msg))


def _on_fault_injected(event: FaultEvent) -> None:
    msg = {
        "type": "fault_injected",
        "fault": event.to_dict(),
    }
    asyncio.ensure_future(broadcast(msg))


def _on_health_alert(alert: HealthAlert) -> None:
    msg = {
        "type": "health_alert",
        "alert": alert.to_dict(),
    }
    asyncio.ensure_future(broadcast(msg))


def _extract_metrics(state: SatelliteState) -> dict:
    """Extract key numeric metrics for real-time charts."""
    metrics = {}
    extractors = [
        # Power
        ("power_bus_voltage", "0x0826", "ZTMD214-母线电压"),
        ("power_bus_current", "0x0826", "ZTMD215-母线电流"),
        ("power_solar_1", "0x0821", "ZTMS001-太阳电池阵1电流"),
        ("power_solar_2", "0x0821", "ZTMS002-太阳电池阵2电流"),
        ("power_battery_v", "0x3030", "蓄电池电压"),
        ("power_battery_i", "0x3030", "蓄电池电流"),
        ("power_soc", "0x0826", "_physics_soc"),
        ("power_in_eclipse", "0x0826", "_physics_in_eclipse"),
        # Attitude
        ("adcs_att_x", "0x090D", "_physics_attitude_x"),
        ("adcs_att_y", "0x090D", "_physics_attitude_y"),
        ("adcs_att_z", "0x090D", "_physics_attitude_z"),
        ("adcs_omega_x", "0x090D", "ZTMK018-角速度X"),
        ("adcs_omega_y", "0x090D", "ZTMK019-角速度Y"),
        ("adcs_omega_z", "0x090D", "ZTMK020-角速度Z"),
        ("adcs_wheel_x", "0x090D", "ZTMK032-X轮转速"),
        ("adcs_wheel_y", "0x090D", "ZTMK033-Y轮转速"),
        ("adcs_wheel_z", "0x090D", "ZTMK034-Z轮转速"),
        ("adcs_wheel_s", "0x090D", "ZTMK035-S轮转速"),
        # Thermal
        ("thermal_battery1", "0x0823", "ZTMS211-蓄电池测温1"),
        ("thermal_battery2", "0x0823", "ZTMS212-蓄电池测温2"),
        ("thermal_solar_panel_x", "0x0823", "ZTMS213-+X展开式帆板温度"),
        ("thermal_star_tracker", "0x0823", "ZTMS215-星敏A机箱耳片温度"),
        # GNSS
        ("gnss_x", "0x09F5", "ZTMG009-卫星位置X方向"),
        ("gnss_y", "0x09F5", "ZTMG010-卫星位置Y方向"),
        ("gnss_z", "0x09F5", "ZTMG011-卫星位置Z方向"),
        ("gnss_sats", "0x09F5", "ZTMG003-L1卫星数"),
    ]

    for key, pid, field in extractors:
        frame = state.telemetry.get(pid)
        if frame:
            v = frame.fields.get(field)
            if isinstance(v, (int, float)):
                metrics[key] = round(float(v), 4)

    return metrics


def register_event_handlers() -> None:
    """Register WebSocket broadcast handlers with event bus."""
    bus = get_event_bus()
    bus.subscribe("telemetry.updated", _on_telemetry_updated)
    bus.subscribe("fault.injected", _on_fault_injected)
    bus.subscribe("health.alert", _on_health_alert)


@ws_router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    _clients.add(websocket)
    try:
        # Send current state immediately on connect
        store = get_state_store()
        state = store.get_current()
        if state:
            await websocket.send_text(json.dumps({
                "type": "init",
                "data": state.to_dict(),
            }, ensure_ascii=False, default=str))

        # Keep connection alive
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await websocket.send_text('{"type":"ping"}')
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        _clients.discard(websocket)
