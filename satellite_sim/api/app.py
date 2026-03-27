"""FastAPI application factory."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from satellite_sim.api.routes import router
from satellite_sim.api.ws import ws_router


def create_app(manager=None) -> FastAPI:
    app = FastAPI(title="卫星仿真系统", version="1.0.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Attach manager to app state
    if manager:
        app.state.manager = manager

    app.include_router(router, prefix="/api")
    app.include_router(ws_router)

    # Serve dashboard static files
    dashboard_dir = Path(__file__).parent.parent / "dashboard"
    static_dir = dashboard_dir / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/dashboard")
    @app.get("/")
    async def serve_dashboard():
        index = dashboard_dir / "index.html"
        return FileResponse(str(index))

    return app
