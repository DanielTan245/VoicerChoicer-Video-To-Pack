"""FastAPI application entrypoint with startup ffmpeg check, SPA serving, and error handlers."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from dubpack.api import export, pipeline, projects, youtube
from dubpack.api import settings as settings_api
from dubpack.config import AppSettings, get_bundled_bin_dir, get_static_frontend_dir
from dubpack.exceptions import (
    DependencyMissingError,
    DubPackError,
    ExternalCommandError,
    PackImportError,
    PackValidationError,
    ProjectNotFoundError,
)
from dubpack.jobs import JobManager
from dubpack.pipeline.ffmpeg import ensure_ffmpeg_installed
from dubpack.pipeline.ml_installer import MlInstallerManager
from dubpack.store import ProjectStore


def _prepend_bundled_bin_to_path() -> None:
    bin_dir = get_bundled_bin_dir()
    if bin_dir is None:
        return
    current_path = os.environ.get("PATH", "")
    bin_str = str(bin_dir)
    if bin_str not in current_path.split(os.pathsep):
        os.environ["PATH"] = f"{bin_str}{os.pathsep}{current_path}"


def create_app(
    app_settings: AppSettings | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = app_settings or AppSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _prepend_bundled_bin_to_path()
        ffmpeg_version = ensure_ffmpeg_installed()
        app.state.ffmpeg_version = ffmpeg_version
        yield

    app = FastAPI(
        title="Choicer Voicer Dub-Pack Generator API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.store = ProjectStore(resolved_settings)
    app.state.jobs = JobManager()
    app.state.ml_installer = MlInstallerManager()
    app.state.ffmpeg_version = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Reused-Ogv-Cache", "X-Reused-Backing-Cache", "Content-Disposition"],
    )

    @app.exception_handler(ProjectNotFoundError)
    async def handle_not_found(_request: Request, exc: ProjectNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(PackValidationError)
    async def handle_validation(_request: Request, exc: PackValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(PackImportError)
    async def handle_import(_request: Request, exc: PackImportError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(DependencyMissingError)
    async def handle_dependency(_request: Request, exc: DependencyMissingError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(ExternalCommandError)
    async def handle_external_cmd(_request: Request, exc: ExternalCommandError) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": str(exc), "tool": exc.tool, "stderr": exc.stderr[-1500:]},
        )

    @app.exception_handler(DubPackError)
    async def handle_generic(_request: Request, exc: DubPackError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @app.get("/api/health", tags=["health"])
    def health() -> dict[str, str | None]:
        return {"status": "ok", "ffmpeg": app.state.ffmpeg_version}

    app.include_router(settings_api.router)
    app.include_router(projects.router)
    app.include_router(youtube.router)
    app.include_router(pipeline.router)
    app.include_router(export.router)

    # Serve compiled React SPA when bundled or built locally
    resolved_static = static_dir if static_dir is not None else get_static_frontend_dir()
    if resolved_static is not None and (resolved_static / "index.html").is_file():
        assets_dir = resolved_static / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        index_html = resolved_static / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API route not found.")
            candidate = (resolved_static / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and str(candidate).startswith(str(resolved_static.resolve()))
            ):
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app


app = create_app()
