"""FastAPI application entrypoint with startup ffmpeg check and structured error handling."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from dubpack.api import export, pipeline, projects, youtube
from dubpack.api import settings as settings_api
from dubpack.config import AppSettings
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
from dubpack.store import ProjectStore


def create_app(app_settings: AppSettings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = app_settings or AppSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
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

    return app


app = create_app()
