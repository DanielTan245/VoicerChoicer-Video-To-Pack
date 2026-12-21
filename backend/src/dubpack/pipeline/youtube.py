"""yt-dlp wrappers for YouTube metadata inspection and scene-range downloads."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from dubpack.exceptions import DependencyMissingError, ExternalCommandError
from dubpack.models import YouTubeMetadata


def _resolve_yt_dlp_cmd() -> list[str]:
    """Resolve yt-dlp CLI binary or fall back to current Python's module invocation."""
    yt_dlp_bin = shutil.which("yt-dlp")
    if yt_dlp_bin:
        return [yt_dlp_bin]
    return [sys.executable, "-m", "yt_dlp"]


def build_metadata_command(url: str) -> list[str]:
    """Construct the yt-dlp command for fast metadata inspection without downloading media."""
    return [
        *_resolve_yt_dlp_cmd(),
        "--dump-single-json",
        "--no-playlist",
        "--no-warnings",
        url,
    ]


def build_download_command(
    url: str,
    output_template: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_height: int = 720,
) -> list[str]:
    """Construct yt-dlp download command capped at max_height and optionally range-trimmed."""
    fmt = (
        f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo[height<={max_height}]+bestaudio/"
        f"best[height<={max_height}]/best"
    )
    cmd = [
        *_resolve_yt_dlp_cmd(),
        "--no-playlist",
        "--merge-output-format",
        "mp4",
        "-f",
        fmt,
        "-o",
        str(output_template),
    ]
    if start_sec is not None and end_sec is not None and end_sec > start_sec:
        cmd.extend(
            [
                "--download-sections",
                f"*{start_sec:.3f}-{end_sec:.3f}",
                "--force-keyframes-at-cuts",
            ]
        )
    cmd.append(url)
    return cmd


def _run_yt_dlp(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise DependencyMissingError(
            "yt-dlp is not installed. Run `pip install yt-dlp` inside the backend environment."
        ) from exc
    if proc.returncode != 0:
        raise ExternalCommandError(
            tool="yt-dlp",
            returncode=proc.returncode,
            stderr=proc.stderr,
            command=cmd,
        )
    return proc


def fetch_youtube_metadata(url: str) -> YouTubeMetadata:
    """Fetch YouTube title, video_id, duration, and thumbnail without downloading video."""
    cmd = build_metadata_command(url)
    proc = _run_yt_dlp(cmd)
    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ExternalCommandError(
            tool="yt-dlp",
            returncode=1,
            stderr=f"Failed to parse yt-dlp metadata JSON: {exc}",
            command=cmd,
        ) from exc

    return YouTubeMetadata(
        url=url,
        video_id=info.get("id"),
        title=info.get("title") or "YouTube Scene",
        duration=float(info["duration"]) if info.get("duration") is not None else None,
        uploader=info.get("uploader") or info.get("channel"),
        thumbnail=info.get("thumbnail"),
    )


def download_youtube_scene(
    url: str,
    dest_dir: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    max_height: int = 720,
) -> Path:
    """Download a YouTube video (or just the requested [start_sec, end_sec] range) to dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Remove any previous raw_source files before downloading
    for existing in dest_dir.glob("raw_source.*"):
        existing.unlink(missing_ok=True)

    output_template = dest_dir / "raw_source.%(ext)s"
    cmd = build_download_command(
        url=url,
        output_template=output_template,
        start_sec=start_sec,
        end_sec=end_sec,
        max_height=max_height,
    )
    _run_yt_dlp(cmd)

    candidates = [p for p in dest_dir.glob("raw_source.*") if not p.name.endswith(".part")]
    if not candidates:
        raise ExternalCommandError(
            tool="yt-dlp",
            returncode=1,
            stderr="yt-dlp completed without producing an output video file.",
            command=cmd,
        )
    return candidates[0]
