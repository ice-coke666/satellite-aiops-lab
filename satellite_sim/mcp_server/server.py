"""MCP Server entry point using stdio transport."""
from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp import types as mcp_types
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False

from satellite_sim.mcp_server.tools import (
    get_satellite_status, get_telemetry, get_telemetry_history,
    get_subsystem_health, send_command, inject_fault, remove_fault,
    get_fault_catalog, get_fault_log, set_simulation_speed,
    pause_simulation, get_orbit_info,
)

TOOL_DEFINITIONS = [
    {
        "name": "get_satellite_status",
        "description": "获取卫星整体状态：工作模式、子系统健康状况、活跃故障数量",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_telemetry",
        "description": "获取指定遥测包的当前值。packet_id: 0x0821(电源), 0x090D(姿控), 0x0823(热控), 0x09F5(GNSS), 0x3030(综合健康)",
        "inputSchema": {
            "type": "object",
            "properties": {"packet_id": {"type": "string", "description": "遥测包ID"}},
            "required": ["packet_id"],
        },
    },
    {
        "name": "get_telemetry_history",
        "description": "获取遥测历史序列用于趋势分析",
        "inputSchema": {
            "type": "object",
            "properties": {
                "packet_id": {"type": "string"},
                "last_n": {"type": "integer", "default": 30, "description": "最近N帧"},
            },
            "required": ["packet_id"],
        },
    },
    {
        "name": "get_subsystem_health",
        "description": "获取子系统详细健康报告。subsystem: power, adcs, thermal, ttc, gnss, payload",
        "inputSchema": {
            "type": "object",
            "properties": {"subsystem": {"type": "string"}},
            "required": ["subsystem"],
        },
    },
    {
        "name": "send_command",
        "description": "发送遥控指令。action: switch_mode/set_speed/pause/resume。parameters: {value: 'normal'/'safe'}",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string"},
                "target_subsystem": {"type": "string", "default": "satellite"},
                "parameters": {"type": "object"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "inject_fault",
        "description": "注入故障以测试卫星响应。fault_type: solar_array_1_failure, reaction_wheel_x_failure, gyro_drift, ttc_primary_loss等",
        "inputSchema": {
            "type": "object",
            "properties": {"fault_type": {"type": "string"}},
            "required": ["fault_type"],
        },
    },
    {
        "name": "remove_fault",
        "description": "移除已注入的故障",
        "inputSchema": {
            "type": "object",
            "properties": {"fault_id": {"type": "string"}},
            "required": ["fault_id"],
        },
    },
    {
        "name": "get_fault_catalog",
        "description": "查看所有可注入的故障类型库，包含描述和FDIR响应",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_fault_log",
        "description": "获取故障历史记录",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "default": 20}},
            "required": [],
        },
    },
    {
        "name": "set_simulation_speed",
        "description": "设置仿真加速倍数（1-100）",
        "inputSchema": {
            "type": "object",
            "properties": {"speed": {"type": "number"}},
            "required": ["speed"],
        },
    },
    {
        "name": "pause_simulation",
        "description": "暂停或恢复仿真。pause=true暂停，pause=false继续",
        "inputSchema": {
            "type": "object",
            "properties": {"pause": {"type": "boolean", "default": True}},
            "required": [],
        },
    },
    {
        "name": "get_orbit_info",
        "description": "获取当前轨道参数和卫星ECEF位置速度",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
]

TOOL_HANDLERS = {
    "get_satellite_status": lambda args: get_satellite_status(),
    "get_telemetry": lambda args: get_telemetry(args["packet_id"]),
    "get_telemetry_history": lambda args: get_telemetry_history(
        args["packet_id"], args.get("last_n", 30)
    ),
    "get_subsystem_health": lambda args: get_subsystem_health(args["subsystem"]),
    "send_command": lambda args: send_command(
        args["action"],
        args.get("target_subsystem", "satellite"),
        args.get("parameters"),
    ),
    "inject_fault": lambda args: inject_fault(args["fault_type"]),
    "remove_fault": lambda args: remove_fault(args["fault_id"]),
    "get_fault_catalog": lambda args: get_fault_catalog(),
    "get_fault_log": lambda args: get_fault_log(args.get("limit", 20)),
    "set_simulation_speed": lambda args: set_simulation_speed(args["speed"]),
    "pause_simulation": lambda args: pause_simulation(args.get("pause", True)),
    "get_orbit_info": lambda args: get_orbit_info(),
}


async def run_mcp_server():
    if not MCP_AVAILABLE:
        print("ERROR: mcp package not installed. Run: pip install mcp", file=sys.stderr)
        sys.exit(1)

    server = Server("satellite-sim")

    @server.list_tools()
    async def list_tools():
        return [
            mcp_types.Tool(
                name=t["name"],
                description=t["description"],
                inputSchema=t["inputSchema"],
            )
            for t in TOOL_DEFINITIONS
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[mcp_types.TextContent]:
        handler = TOOL_HANDLERS.get(name)
        if not handler:
            return [mcp_types.TextContent(type="text", text=f"Unknown tool: {name}")]
        try:
            result = await handler(arguments)
            return [mcp_types.TextContent(type="text", text=result)]
        except Exception as e:
            return [mcp_types.TextContent(type="text", text=f"Error: {e}")]

    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(run_mcp_server())
