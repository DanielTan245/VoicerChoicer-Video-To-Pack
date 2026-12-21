"""Hardware and optional ML dependency detection (in-process or managed ml_venv)."""

from __future__ import annotations

import importlib.util
from typing import Literal

from dubpack.config import AppSettings
from dubpack.models import HardwareCapabilities
from dubpack.pipeline.ffmpeg import check_ffmpeg_installed
from dubpack.pipeline.ml_installer import (
    find_uv_binary,
    get_ml_venv_python,
    run_ml_worker,
)


def detect_hardware(
    preferred_device: Literal["auto", "cuda", "cpu"] = "auto",
    settings: AppSettings | None = None,
) -> HardwareCapabilities:
    """Inspect ffmpeg, uv, CUDA availability, and optional ML packages."""
    ffmpeg_ok, ffmpeg_ver = check_ffmpeg_installed()
    uv_ok = find_uv_binary() is not None

    cuda_available = False
    cuda_name: str | None = None
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch  # type: ignore[import-not-found]

            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                cuda_name = str(torch.cuda.get_device_name(0))
        except Exception:
            cuda_available = False

    audio_sep_installed = importlib.util.find_spec("audio_separator") is not None
    whisperx_installed = importlib.util.find_spec("whisperx") is not None
    ml_managed_venv = False

    # If not installed in-process, check managed one-click ml_venv
    if (
        settings is not None
        and (not audio_sep_installed or not whisperx_installed)
        and get_ml_venv_python(settings) is not None
    ):
        try:
            probe = run_ml_worker(settings, "probe", timeout=20)
            if probe.get("audio_separator_installed"):
                audio_sep_installed = True
                ml_managed_venv = True
            if probe.get("whisperx_installed"):
                whisperx_installed = True
                ml_managed_venv = True
            if probe.get("cuda_available"):
                cuda_available = True
                cuda_name = str(probe.get("cuda_device_name") or "") or cuda_name
        except Exception:
            pass

    if preferred_device == "cuda" and cuda_available:
        resolved: Literal["cuda", "cpu"] = "cuda"
    elif preferred_device == "cpu":
        resolved = "cpu"
    else:
        resolved = "cuda" if cuda_available else "cpu"

    recommended_model = "large-v3" if resolved == "cuda" else "small"

    return HardwareCapabilities(
        ffmpeg_installed=ffmpeg_ok,
        ffmpeg_version=ffmpeg_ver,
        uv_installed=uv_ok,
        cuda_available=cuda_available,
        cuda_device_name=cuda_name,
        resolved_device=resolved,
        audio_separator_installed=audio_sep_installed,
        whisperx_installed=whisperx_installed,
        ml_managed_venv=ml_managed_venv,
        recommended_whisper_model=recommended_model,
    )
