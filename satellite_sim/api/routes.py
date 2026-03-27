"""REST API routes."""
from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from satellite_sim.core.state_store import get_state_store
from satellite_sim.core.types import Command, SatelliteMode

router = APIRouter()


def _safe_json(obj: Any) -> Any:
    """Recursively convert numpy/special types to JSON-safe Python types."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {k: _safe_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_safe_json(v) for v in obj]
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, str):
        return obj
    # numpy types
    try:
        import numpy as np
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            v = float(obj)
            return None if (math.isnan(v) or math.isinf(v)) else v
        if isinstance(obj, np.bool_):
            return bool(obj)
        if isinstance(obj, np.ndarray):
            return [_safe_json(x) for x in obj.tolist()]
    except ImportError:
        pass
    # Fallback: try str
    try:
        return str(obj)
    except Exception:
        return None


def json_response(data: Any) -> JSONResponse:
    """Return a JSONResponse with safe serialization."""
    return JSONResponse(content=json.loads(json.dumps(_safe_json(data), ensure_ascii=False)))


# ─── Request models ────────────────────────────────────────────────────────────

class FaultInjectRequest(BaseModel):
    fault_type: str

class FaultRemoveRequest(BaseModel):
    fault_id: str

class CommandRequest(BaseModel):
    target_subsystem: str
    action: str
    parameters: dict[str, Any] = {}
    issued_by: str = "operator"

class SimControlRequest(BaseModel):
    action: str            # "pause" | "resume" | "set_speed"
    value: float = 10.0    # used for set_speed


# ─── Telemetry ──────────────────────────────────────────────────────────────────

@router.get("/status")
async def get_status(request: Request):
    store = get_state_store()
    state = store.get_current()
    if state is None:
        return {"status": "initializing"}
    return {
        "sim_time": state.sim_time.isoformat(),
        "mode": state.mode.value,
        "elapsed_s": state.elapsed_s,
        "active_faults": len(state.active_faults),
        "subsystem_status": {k: v.value for k, v in state.subsystem_status.items()},
    }

@router.get("/telemetry")
async def get_all_telemetry(request: Request):
    store = get_state_store()
    return json_response(store.snapshot())

@router.get("/telemetry/{packet_id}")
async def get_packet_telemetry(packet_id: str, request: Request):
    store = get_state_store()
    state = store.get_current()
    if state is None:
        raise HTTPException(404, "Simulation not started")
    packet_id_decoded = packet_id.upper()
    if not packet_id_decoded.startswith("0X"):
        packet_id_decoded = "0x" + packet_id
    frame = state.telemetry.get(packet_id_decoded)
    if frame is None:
        # Try case-insensitive match
        for k in state.telemetry:
            if k.lower() == packet_id_decoded.lower():
                frame = state.telemetry[k]
                break
    if frame is None:
        raise HTTPException(404, f"Packet {packet_id} not found")
    return json_response(frame.to_dict())

@router.get("/telemetry/{packet_id}/history")
async def get_packet_history(packet_id: str, last_n: int = 60, request: Request = None):
    store = get_state_store()
    frames = store.get_history(packet_id, last_n)
    return json_response([f.to_dict() for f in frames])

@router.get("/telemetry/{packet_id}/field/{field_name}")
async def get_field_series(packet_id: str, field_name: str, last_n: int = 60):
    store = get_state_store()
    series = store.get_field_series(packet_id, field_name, last_n)
    return json_response([{"time": t.isoformat(), "value": v} for t, v in series])


# ─── Faults ────────────────────────────────────────────────────────────────────

@router.get("/faults/catalog")
async def get_fault_catalog(request: Request):
    manager = request.app.state.manager
    return manager.fault_catalog.list_all()

@router.get("/faults/active")
async def get_active_faults(request: Request):
    manager = request.app.state.manager
    return [f.to_dict() for f in manager.fault_injector.get_active()]

@router.get("/faults/history")
async def get_fault_history(limit: int = 50, request: Request = None):
    manager = request.app.state.manager
    return await manager.fault_log.get_fault_history(limit)

@router.post("/faults/inject")
async def inject_fault(body: FaultInjectRequest, request: Request):
    manager = request.app.state.manager
    definition = manager.fault_catalog.get(body.fault_type)
    if definition is None:
        raise HTTPException(404, f"Fault type '{body.fault_type}' not in catalog")
    manager.queue_fault_injection(body.fault_type)
    return {"status": "queued", "fault_type": body.fault_type}

@router.post("/faults/remove")
async def remove_fault(body: FaultRemoveRequest, request: Request):
    manager = request.app.state.manager
    manager.queue_fault_removal(body.fault_id)
    return {"status": "queued", "fault_id": body.fault_id}

@router.delete("/faults/all")
async def remove_all_faults(request: Request):
    manager = request.app.state.manager
    sim_time = manager.clock.now()
    count = manager.fault_injector.remove_all(sim_time)
    return {"status": "ok", "removed": count}


# ─── Commands ──────────────────────────────────────────────────────────────────

@router.post("/commands")
async def send_command(body: CommandRequest, request: Request):
    manager = request.app.state.manager
    cmd = Command(
        command_id=str(uuid.uuid4()),
        target_subsystem=body.target_subsystem,
        action=body.action,
        parameters=body.parameters,
        issued_by=body.issued_by,
        timestamp=datetime.now(timezone.utc),
    )
    manager.queue_command(cmd)
    return {"status": "queued", "command_id": cmd.command_id}

@router.get("/commands/history")
async def get_command_history(limit: int = 50, request: Request = None):
    manager = request.app.state.manager
    return await manager.fault_log.get_command_history(limit)


# ─── Simulation control ────────────────────────────────────────────────────────

@router.post("/simulation/control")
async def control_simulation(body: SimControlRequest, request: Request):
    manager = request.app.state.manager
    if body.action == "pause":
        manager.clock.pause()
        return {"status": "paused"}
    elif body.action == "resume":
        manager.clock.resume()
        return {"status": "resumed"}
    elif body.action == "set_speed":
        manager.clock.set_speed(body.value)
        return {"status": "ok", "speed": body.value}
    raise HTTPException(400, f"Unknown action: {body.action}")

@router.get("/simulation/info")
async def get_sim_info(request: Request):
    manager = request.app.state.manager
    return {
        "speed_factor": manager.clock.speed_factor,
        "is_paused": manager.clock.is_paused,
        "elapsed_sim_s": manager.clock.elapsed_sim_seconds(),
        "sim_time": manager.clock.now().isoformat(),
        "loaded_packets": manager.csv_loader.loaded_packets(),
    }


# ──────────────────────────────────────────────
# AIOps 评测框架监控端点
# ──────────────────────────────────────────────

@router.get("/aiops/problems")
async def list_aiops_problems():
    """列出所有 AIOps 评测问题定义"""
    from satellite_sim.aiops.problem_pool import ProblemPool
    pool = ProblemPool()
    return {"problems": pool.to_dict(), "total": len(pool.list_all())}


@router.get("/aiops/problems/{problem_id}")
async def get_aiops_problem(problem_id: str):
    """获取单个 AIOps 评测问题详情"""
    from satellite_sim.aiops.problem_pool import ProblemPool
    from fastapi import HTTPException
    pool = ProblemPool()
    try:
        p = pool.get(problem_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "id": p.id,
        "name": p.name,
        "task_level": int(p.task_level),
        "task_label": p.task_level.label(),
        "fault_id": p.fault_id,
        "description": p.description,
        "max_steps": p.max_steps,
        "timeout_s": p.timeout_s,
        "inject_delay_s": p.inject_delay_s,
        "solution_type": p.solution.type,
    }


@router.get("/aiops/sessions")
async def list_aiops_sessions():
    """列出历史评测会话结果"""
    from satellite_sim.aiops.orchestrator import _SESSION_HISTORY
    return {"sessions": _SESSION_HISTORY, "total": len(_SESSION_HISTORY)}
