"""Agent-Satellite Interface (ASI)
对应 AIOpsLab 中的 Agent Cloud Interface (ACI)
封装所有 Agent 可调用的卫星操作，并记录轨迹
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from satellite_sim.aiops.types import AgentAction

# 子系统 → 数据包 ID 映射
SUBSYSTEM_PACKETS: dict[str, list[str]] = {
    "power": ["0x0821", "0x0826"],
    "star_mgmt": ["0x0822"],
    "thermal": ["0x0823"],
    "integrated": ["0x0826"],
    "ttc": ["0x08A3", "0x08A4", "0x08A5", "0x08A6"],
    "adcs": ["0x090D", "0x090E", "0x090F"],
    "extended_board": ["0x0980"],
    "gnss": ["0x09F5"],
    "health": ["0x3030"],
}

_API_DOCS = """
# Agent-Satellite Interface (ASI) API 文档

你可以调用以下方法与卫星仿真系统交互：

## 查询方法（不修改卫星状态）

### get_satellite_status()
返回卫星整体状态：当前模式、子系统健康状态、活跃故障数量等。
参数：无
返回：dict，包含 mode、subsystem_status、active_faults_count、sim_time 等字段

### get_telemetry(packet_id: str)
获取指定数据包的实时遥测数据。
参数：
  - packet_id: 数据包ID，可选值：
    "0x0821"(电源), "0x0822"(星务), "0x0823"(热控),
    "0x0826"(综合), "0x08A3"(主测控), "0x08A4"(主测控存储),
    "0x08A5"(备测控), "0x08A6"(备测控存储),
    "0x090D"(姿控快速), "0x090E"(姿控慢速), "0x090F"(姿控原始),
    "0x0980"(扩展板), "0x09F5"(GNSS), "0x0A6F"(AIS),
    "0x0A73"(VDES), "0x3030"(健康)
返回：dict，包含 packet_id、subsystem、fields（遥测字段键值对）

### get_telemetry_history(packet_id: str, n: int = 20)
获取指定数据包最近 n 帧的历史遥测数据（用于趋势分析）。
参数：
  - packet_id: 数据包ID（同上）
  - n: 历史帧数，默认20，最大100
返回：dict，包含时间序列数据

### get_health_alerts()
获取当前所有健康告警（阈值越限告警）。
参数：无
返回：dict，包含 alerts 列表，每条包含 subsystem、field、value、threshold、severity

### get_active_faults()
获取当前所有活跃故障。
参数：无
返回：dict，包含 faults 列表，每条包含 fault_id、fault_type、subsystem、severity

### get_fault_log(limit: int = 20)
获取历史故障日志。
参数：
  - limit: 返回条数，默认20
返回：dict，包含历史故障事件列表

### get_subsystem_health(subsystem: str)
获取指定子系统的健康状态和关键遥测数据。
参数：
  - subsystem: power | adcs | thermal | ttc | gnss | star_mgmt | extended_board
返回：dict，包含该子系统的健康状态和关键参数

## 操作方法（仅 Mitigation 任务可用）

### send_command(action: str, params: dict = {})
向卫星发送遥控指令。
参数：
  - action: 指令类型
    - "switch_mode": 切换卫星工作模式，params={"value": "normal"|"safe"|"emergency"|"detumbling"}
    - "set_speed": 设置仿真速度，params={"value": 1~100}
    - "pause": 暂停仿真，params={}
    - "resume": 恢复仿真，params={}
返回：dict，包含 result 字段说明执行结果

## 提交答案

### submit_solution(solution: Any)
提交你的最终答案，触发评估。每个问题只能提交一次。
参数：
  - solution:
    - Detection 任务：true 或 false（布尔值）
    - Localization 任务：子系统名称列表，按可能性排序，如 ["power", "adcs", "thermal"]
    - RCA 任务：dict，如 {"fault_type": "solar_array_1_failure", "severity": "critical"}
    - Mitigation 任务：字符串说明，如 "已切换到安全模式"（评估以卫星实际状态为准）
返回：dict，包含 accepted: true 和提交的答案
"""


class SatelliteInterface:
    """Agent-Satellite Interface：封装所有 Agent 可调用操作，记录执行轨迹"""

    def __init__(self, base_url: str = "http://localhost:8000") -> None:
        self._base_url = base_url.rstrip("/")
        self._trajectory: list[AgentAction] = []
        self._step = 0
        self._submitted = False
        self._submitted_solution: Any = None
        self._client = httpx.AsyncClient(timeout=30.0, trust_env=False)

    # ──────────────────────────────────────────────
    # 查询方法
    # ──────────────────────────────────────────────

    async def get_satellite_status(self) -> dict:
        return await self._call("get_satellite_status", {}, self._get, "/api/status")

    async def get_telemetry(self, packet_id: str) -> dict:
        return await self._call(
            "get_telemetry", {"packet_id": packet_id},
            self._get, f"/api/telemetry/{packet_id}"
        )

    async def get_telemetry_history(self, packet_id: str, n: int = 20) -> dict:
        n = min(n, 100)
        return await self._call(
            "get_telemetry_history", {"packet_id": packet_id, "n": n},
            self._get, f"/api/telemetry/{packet_id}/history?limit={n}"
        )

    async def get_health_alerts(self) -> dict:
        status = await self._get("/api/status")
        alerts = status.get("health_alerts", [])
        result = {"alerts": alerts, "count": len(alerts)}
        self._record("get_health_alerts", {}, result)
        return result

    async def get_active_faults(self) -> dict:
        return await self._call("get_active_faults", {}, self._get, "/api/faults/active")

    async def get_fault_log(self, limit: int = 20) -> dict:
        return await self._call(
            "get_fault_log", {"limit": limit},
            self._get, f"/api/faults/history?limit={limit}"
        )

    async def get_subsystem_health(self, subsystem: str) -> dict:
        packets = SUBSYSTEM_PACKETS.get(subsystem, [])
        result: dict = {"subsystem": subsystem, "packets": {}}
        for pid in packets[:2]:  # 最多查2个包，避免结果过大
            try:
                data = await self._get(f"/api/telemetry/{pid}")
                result["packets"][pid] = data
            except Exception as e:
                result["packets"][pid] = {"error": str(e)}
        status = await self._get("/api/status")
        result["health"] = status.get("subsystem_status", {}).get(subsystem, "unknown")
        self._record("get_subsystem_health", {"subsystem": subsystem}, result)
        return result

    # ──────────────────────────────────────────────
    # 操作方法
    # ──────────────────────────────────────────────

    async def send_command(self, action: str, params: dict | None = None) -> dict:
        if params is None:
            params = {}
        payload = {
            "target_subsystem": "satellite",
            "action": action,
            "parameters": params,
            "issued_by": "aiops_agent",
        }
        return await self._call(
            "send_command", {"action": action, "params": params},
            self._post, "/api/commands", payload
        )

    # ──────────────────────────────────────────────
    # 提交答案
    # ──────────────────────────────────────────────

    async def submit_solution(self, solution: Any) -> dict:
        if self._submitted:
            return {"error": "Already submitted. Each problem allows only one submission."}
        self._submitted = True
        self._submitted_solution = solution
        result = {"accepted": True, "solution": solution, "step": self._step}
        self._record("submit_solution", {"solution": solution}, result)
        return result

    # ──────────────────────────────────────────────
    # 内部工具
    # ──────────────────────────────────────────────

    async def _get(self, path: str) -> dict:
        resp = await self._client.get(f"{self._base_url}{path}")
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, payload: dict) -> dict:
        resp = await self._client.post(
            f"{self._base_url}{path}",
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        resp.raise_for_status()
        return resp.json()

    async def _call(self, method: str, params: dict, fn, *args) -> dict:
        t0 = time.monotonic()
        try:
            result = await fn(*args)
        except Exception as e:
            result = {"error": str(e)}
        dur = (time.monotonic() - t0) * 1000
        self._record(method, params, result, dur)
        return result

    def _record(self, method: str, params: dict, result: Any, duration_ms: float = 0.0) -> None:
        self._step += 1
        self._trajectory.append(AgentAction(
            step=self._step,
            method=method,
            params=params,
            result=result,
            timestamp=datetime.now(timezone.utc),
            duration_ms=duration_ms,
        ))

    def get_trajectory(self) -> list[AgentAction]:
        return list(self._trajectory)

    def is_submitted(self) -> bool:
        return self._submitted

    def get_submitted_solution(self) -> Any:
        return self._submitted_solution

    def reset(self) -> None:
        self._trajectory.clear()
        self._step = 0
        self._submitted = False
        self._submitted_solution = None

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def get_api_docs() -> str:
        return _API_DOCS

    async def dispatch(self, method: str, params: dict) -> dict:
        """根据方法名分发调用，供 Orchestrator 使用"""
        dispatch_map = {
            "get_satellite_status": lambda p: self.get_satellite_status(),
            "get_telemetry": lambda p: self.get_telemetry(p.get("packet_id", "0x0826")),
            "get_telemetry_history": lambda p: self.get_telemetry_history(
                p.get("packet_id", "0x0826"), p.get("n", 20)
            ),
            "get_health_alerts": lambda p: self.get_health_alerts(),
            "get_active_faults": lambda p: self.get_active_faults(),
            "get_fault_log": lambda p: self.get_fault_log(p.get("limit", 20)),
            "get_subsystem_health": lambda p: self.get_subsystem_health(p.get("subsystem", "power")),
            "send_command": lambda p: self.send_command(p.get("action", ""), p.get("params", {})),
            "submit_solution": lambda p: self.submit_solution(p.get("solution")),
        }
        fn = dispatch_map.get(method)
        if fn is None:
            err = {"error": f"Unknown method '{method}'. Available: {list(dispatch_map)}"}
            self._record(method, params, err)
            return err
        return await fn(params)
