"""MCP tools for AI agent interaction with the satellite simulation."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

BASE_URL = "http://localhost:8000/api"


async def _get(path: str) -> Any:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{BASE_URL}{path}")
        r.raise_for_status()
        return r.json()


async def _post(path: str, body: dict) -> Any:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{BASE_URL}{path}", json=body)
        r.raise_for_status()
        return r.json()


async def _delete(path: str) -> Any:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.delete(f"{BASE_URL}{path}")
        r.raise_for_status()
        return r.json()


# ── Tool implementations ─────────────────────────────────────────────────────

async def get_satellite_status() -> str:
    """获取卫星整体状态：工作模式、子系统健康、活跃故障数量。"""
    data = await _get("/status")
    return json.dumps(data, ensure_ascii=False, indent=2)


async def get_telemetry(packet_id: str) -> str:
    """
    获取指定遥测包的当前值。
    packet_id示例: 0x0821(电源), 0x090D(姿控快包), 0x0823(热控), 0x09F5(GNSS), 0x3030(综合健康)
    """
    data = await _get(f"/telemetry/{packet_id}")
    return json.dumps(data, ensure_ascii=False, indent=2)


async def get_telemetry_history(packet_id: str, last_n: int = 30) -> str:
    """
    获取指定遥测包的历史序列，用于趋势分析。
    last_n: 最近N帧（默认30帧，约5分钟数据）
    """
    data = await _get(f"/telemetry/{packet_id}/history?last_n={last_n}")
    # Summarize to avoid huge response
    if isinstance(data, list) and len(data) > 0:
        summary = {
            "packet_id": packet_id,
            "count": len(data),
            "time_range": [data[0]["sim_time"], data[-1]["sim_time"]],
            "fields_available": list(data[0]["fields"].keys())[:20],
            "sample": data[-1]["fields"] if data else {},
        }
        return json.dumps(summary, ensure_ascii=False, indent=2)
    return json.dumps(data, ensure_ascii=False)


async def get_subsystem_health(subsystem: str) -> str:
    """
    获取子系统详细健康报告。
    subsystem: power, adcs, thermal, ttc, gnss, payload
    """
    state = await _get("/status")
    telemetry = await _get("/telemetry")
    faults = await _get("/faults/active")

    subsystem_faults = [f for f in faults if f.get("subsystem") == subsystem]
    status = (telemetry.get("subsystem_status") or {}).get(subsystem, "unknown")

    report = {
        "subsystem": subsystem,
        "status": status,
        "active_faults": subsystem_faults,
        "satellite_mode": state.get("mode"),
        "sim_time": state.get("sim_time"),
    }

    # Add key telemetry for the subsystem
    SUBSYSTEM_PACKETS = {
        "power": ["0x0821", "0x3030"],
        "adcs": ["0x090D", "0x090E"],
        "thermal": ["0x0823"],
        "ttc": ["0x08A5"],
        "gnss": ["0x09F5"],
        "payload": ["0x0A6F", "0x0A73"],
    }
    packets = SUBSYSTEM_PACKETS.get(subsystem, [])
    tl = telemetry.get("telemetry", {})
    for pid in packets:
        frame = tl.get(pid)
        if frame:
            report[f"telemetry_{pid}"] = {
                k: v for k, v in list((frame.get("fields") or {}).items())[:15]
            }

    return json.dumps(report, ensure_ascii=False, indent=2)


async def send_command(action: str, target_subsystem: str = "satellite",
                       parameters: dict | None = None) -> str:
    """
    发送遥控指令。
    常用action:
      switch_mode (value: normal/safe/emergency)
      set_speed (value: 1-100, 仿真速度倍数)
      pause / resume
    """
    body = {
        "target_subsystem": target_subsystem,
        "action": action,
        "parameters": parameters or {},
        "issued_by": "mcp_agent",
    }
    data = await _post("/commands", body)
    return json.dumps(data, ensure_ascii=False)


async def inject_fault(fault_type: str) -> str:
    """
    向卫星注入故障。
    常用故障类型:
      solar_array_1_failure, solar_array_2_failure, battery_cell_short,
      reaction_wheel_x_failure, star_tracker_a_blind, gyro_drift,
      ttc_primary_loss, gnss_loss_of_lock, heater_failure, watchdog_timeout,
      can_bus_error, software_exception
    """
    data = await _post("/faults/inject", {"fault_type": fault_type})
    return json.dumps(data, ensure_ascii=False)


async def remove_fault(fault_id: str) -> str:
    """移除指定故障（fault_id从get_satellite_status或get_fault_log获取）。"""
    data = await _post("/faults/remove", {"fault_id": fault_id})
    return json.dumps(data, ensure_ascii=False)


async def get_fault_catalog() -> str:
    """查看所有可注入的故障类型库，包含描述和预期FDIR响应。"""
    data = await _get("/faults/catalog")
    summary = [
        {
            "id": f["id"],
            "name": f["name"],
            "subsystem": f["subsystem"],
            "severity": f["severity"],
            "description": f["description"],
            "fdir_response": f.get("fdir_response", ""),
        }
        for f in data
    ]
    return json.dumps(summary, ensure_ascii=False, indent=2)


async def get_fault_log(limit: int = 20) -> str:
    """获取故障历史记录（最近N条）。"""
    data = await _get(f"/faults/history?limit={limit}")
    return json.dumps(data, ensure_ascii=False, indent=2)


async def set_simulation_speed(speed: float) -> str:
    """设置仿真加速倍数（1-100）。"""
    data = await _post("/simulation/control", {"action": "set_speed", "value": speed})
    return json.dumps(data, ensure_ascii=False)


async def pause_simulation(pause: bool = True) -> str:
    """暂停或恢复仿真。pause=True暂停，pause=False继续。"""
    action = "pause" if pause else "resume"
    data = await _post("/simulation/control", {"action": action, "value": 0})
    return json.dumps(data, ensure_ascii=False)


async def get_orbit_info() -> str:
    """获取当前轨道信息和卫星位置。"""
    data = await _get("/telemetry/0x09F5")
    adcs = await _get("/telemetry/0x090D")
    orbit = {
        "gnss": data.get("fields", {}),
        "orbit_elements": {
            k: v for k, v in (adcs.get("fields") or {}).items()
            if "轨道" in k or "轨" in k or "半长轴" in k or "偏心率" in k or "倾角" in k
        },
        "sim_time": data.get("sim_time"),
    }
    return json.dumps(orbit, ensure_ascii=False, indent=2)
