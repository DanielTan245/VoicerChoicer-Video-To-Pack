"""Shared FastAPI dependencies for settings, project store, and job manager."""

from __future__ import annotations

from fastapi import Request

from dubpack.config import AppSettings
from dubpack.jobs import JobManager
from dubpack.store import ProjectStore


def get_settings(request: Request) -> AppSettings:
    return request.app.state.settings


def get_store(request: Request) -> ProjectStore:
    return request.app.state.store


def get_jobs(request: Request) -> JobManager:
    return request.app.state.jobs
