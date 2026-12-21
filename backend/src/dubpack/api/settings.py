"""Runtime settings, hardware inspection, and one-click AI installer endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from dubpack.api.deps import get_ml_installer, get_settings
from dubpack.config import (
    AppSettings,
    load_runtime_preferences,
    save_runtime_preferences,
)
from dubpack.models import MlInstallStatus, SettingsResponse, SettingsUpdateRequest
from dubpack.pipeline.hardware import detect_hardware
from dubpack.pipeline.ml_installer import MlInstallerManager

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _mask_token(token: str | None) -> str | None:
    if not token:
        return None
    if len(token) <= 8:
        return "••••"
    return f"{token[:4]}••••{token[-4:]}"


@router.get("", response_model=SettingsResponse)
def read_settings(settings: AppSettings = Depends(get_settings)) -> SettingsResponse:
    prefs = load_runtime_preferences(settings)
    hardware = detect_hardware(prefs.device, settings=settings)
    return SettingsResponse(
        hf_token_configured=bool(prefs.hf_token),
        hf_token_preview=_mask_token(prefs.hf_token),
        default_export_dir=prefs.default_export_dir,
        device=prefs.device,
        whisper_model=prefs.whisper_model,
        separator_model=prefs.separator_model,
        hardware=hardware,
    )


@router.put("", response_model=SettingsResponse)
def update_settings(
    payload: SettingsUpdateRequest,
    settings: AppSettings = Depends(get_settings),
) -> SettingsResponse:
    prefs = load_runtime_preferences(settings)
    if payload.clear_hf_token:
        prefs.hf_token = None
    elif payload.hf_token is not None and payload.hf_token.strip():
        prefs.hf_token = payload.hf_token.strip()

    if payload.default_export_dir is not None:
        prefs.default_export_dir = payload.default_export_dir.strip() or None
    if payload.device is not None:
        prefs.device = payload.device
    if payload.whisper_model is not None:
        prefs.whisper_model = payload.whisper_model.strip() or "auto"
    if payload.separator_model is not None:
        prefs.separator_model = payload.separator_model.strip() or prefs.separator_model

    save_runtime_preferences(settings, prefs)
    return read_settings(settings)


@router.post("/install-ml", response_model=MlInstallStatus)
def start_ml_install(
    settings: AppSettings = Depends(get_settings),
    installer: MlInstallerManager = Depends(get_ml_installer),
) -> MlInstallStatus:
    """Trigger background one-click installation of WhisperX + audio-separator via uv."""
    return installer.start_install(settings)


@router.get("/install-ml/status", response_model=MlInstallStatus)
def get_ml_install_status(
    installer: MlInstallerManager = Depends(get_ml_installer),
) -> MlInstallStatus:
    """Return current progress and log tail of the one-click ML installer."""
    return installer.status()
