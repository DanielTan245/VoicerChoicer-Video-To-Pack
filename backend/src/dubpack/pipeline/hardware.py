"""Hardware and optional ML dependency detection."""

from __future__ import annotations

import importlib.util
from typing import Literal

from dubpack.models import HardwareCapabilities
from dubpack.pipeline.ffmpeg import check_ffmpeg_installed


def detect_hardware(
    preferred_device: Literal["auto", "cuda", "cpu"] = "auto",
) -> HardwareCapabilities:
    """Inspect ffmpeg, CUDA availability, and optional ML packages."""
    ffmpeg_ok, ffmpeg_ver = check_ffmpeg_installed()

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
        cuda_available=cuda_available,
        cuda_device_name=cuda_name,
        resolved_device=resolved,
        audio_separator_installed=audio_sep_installed,
        whisperx_installed=whisperx_installed,
        recommended_whisper_model=recommended_model,
    )
