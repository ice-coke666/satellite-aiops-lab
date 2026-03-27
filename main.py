"""
合德卫星仿真系统主入口

启动:
  python main.py

访问:
  Dashboard: http://localhost:8000/dashboard
  API Docs:  http://localhost:8000/docs

MCP Server (另开终端):
  python -m satellite_sim.mcp_server.server
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn
import yaml

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from satellite_sim.api.app import create_app
from satellite_sim.api.ws import register_event_handlers
from satellite_sim.management.satellite_manager import SatelliteManager


def load_config() -> dict:
    config_path = Path(__file__).parent / "config" / "simulation.yaml"
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    catalog_path = Path(__file__).parent / "config" / "fault_catalog.yaml"
    config["catalog_path"] = str(catalog_path)
    return config


async def run_all(config: dict) -> None:
    # Initialize satellite manager
    manager = SatelliteManager(config)
    start_time = await manager.initialize()

    # Register WebSocket event handlers
    register_event_handlers()

    # Create FastAPI app
    app = create_app(manager)

    # Configure uvicorn
    server_config = config.get("api", {})
    host = server_config.get("host", "0.0.0.0")
    port = server_config.get("port", 8000)

    uv_config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        loop="asyncio",
    )
    server = uvicorn.Server(uv_config)

    print("=" * 60)
    print("  合德卫星仿真系统")
    print("=" * 60)
    print(f"  Dashboard:  http://{host if host != '0.0.0.0' else 'localhost'}:{port}/dashboard")
    print(f"  API Docs:   http://{host if host != '0.0.0.0' else 'localhost'}:{port}/docs")
    print(f"  仿真速度:   {config.get('simulation', {}).get('speed_factor', 10)}x")
    print(f"  起始时间:   {start_time}")
    print()
    print("  MCP Server (另开终端运行):")
    print("    python -m satellite_sim.mcp_server.server")
    print("=" * 60)

    # Run simulation loop and uvicorn concurrently
    await asyncio.gather(
        manager.run(),
        server.serve(),
    )


def main():
    config = load_config()
    try:
        asyncio.run(run_all(config))
    except KeyboardInterrupt:
        print("\n[Shutdown] 仿真系统已停止")


if __name__ == "__main__":
    main()
