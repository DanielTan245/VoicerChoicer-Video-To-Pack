"""Shared pytest fixtures generating synthetic short audio/video media via ffmpeg."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dubpack.config import AppSettings
from dubpack.main import create_app
from dubpack.store import ProjectStore


@pytest.fixture()
def sample_video_1080p(tmp_path: Path) -> Path:
    """Create a 3.0s 1440x1080 MP4 video with a quiet 440Hz sine tone (no committed binaries)."""
    out = tmp_path / "sample_1080p.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1440x1080:rate=24:duration=3.0",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=44100:duration=3.0",
        "-af",
        "volume=-6dB",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        str(out),
    ]
    subprocess.run(cmd, check=True)
    return out


@pytest.fixture()
def sample_audio_with_silence(tmp_path: Path) -> Path:
    """Create a 2.4s WAV with 0.6s silence, 1.0s tone, and 0.8s trailing silence."""
    out = tmp_path / "padded_speech.wav"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono:d=0.6",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=520:sample_rate=44100:duration=1.0",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono:d=0.8",
        "-filter_complex",
        "[0:a][1:a][2:a]concat=n=3:v=0:a=1[out]",
        "-map",
        "[out]",
        "-acodec",
        "pcm_s16le",
        str(out),
    ]
    subprocess.run(cmd, check=True)
    return out


@pytest.fixture()
def test_settings(tmp_path: Path) -> AppSettings:
    return AppSettings(tmp_dir=tmp_path / "tmp_workspace")


@pytest.fixture()
def project_store(test_settings: AppSettings) -> ProjectStore:
    return ProjectStore(test_settings)


@pytest.fixture()
def api_client(test_settings: AppSettings) -> Iterator[TestClient]:
    app = create_app(test_settings)
    with TestClient(app) as client:
        yield client
