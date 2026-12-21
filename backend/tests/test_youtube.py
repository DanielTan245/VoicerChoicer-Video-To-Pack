"""Unit tests for yt-dlp command generation and error wrapping."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dubpack.exceptions import ExternalCommandError
from dubpack.pipeline.youtube import (
    build_download_command,
    build_metadata_command,
    fetch_youtube_metadata,
)


def test_build_metadata_command() -> None:
    cmd = build_metadata_command("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "--dump-single-json" in cmd
    assert "--no-playlist" in cmd
    assert cmd[-1] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_build_download_command_with_sections(tmp_path: Path) -> None:
    template = tmp_path / "raw_source.%(ext)s"
    cmd = build_download_command(
        url="https://youtu.be/abc123",
        output_template=template,
        start_sec=12.5,
        end_sec=48.25,
        max_height=720,
    )
    assert "--download-sections" in cmd
    idx = cmd.index("--download-sections")
    assert cmd[idx + 1] == "*12.500-48.250"
    assert "--force-keyframes-at-cuts" in cmd
    assert any("height<=720" in part for part in cmd)


def test_build_download_command_without_sections(tmp_path: Path) -> None:
    cmd = build_download_command(
        url="https://youtu.be/abc123",
        output_template=tmp_path / "raw_source.%(ext)s",
    )
    assert "--download-sections" not in cmd


def test_fetch_youtube_metadata_error_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=["yt-dlp"],
            returncode=1,
            stdout="",
            stderr="ERROR: Video unavailable",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ExternalCommandError) as exc_info:
        fetch_youtube_metadata("https://youtu.be/invalid")
    assert exc_info.value.tool == "yt-dlp"
    assert "Video unavailable" in str(exc_info.value)
