"""FFmpeg and FFprobe subprocess wrappers with descriptive stderr error capture."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from dubpack.exceptions import DependencyMissingError, ExternalCommandError
from dubpack.models import MediaInfo

_MAX_VOLUME_RE = re.compile(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB")
_SILENCE_START_RE = re.compile(r"silence_start:\s*(\d+(?:\.\d+)?)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*(\d+(?:\.\d+)?)")


def _run_subprocess(cmd: list[str], tool_name: str) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise DependencyMissingError(
            f"Required binary '{tool_name}' was not found on PATH. "
            f"Please install ffmpeg (includes ffprobe) and restart the server."
        ) from exc

    if proc.returncode != 0:
        raise ExternalCommandError(
            tool=tool_name,
            returncode=proc.returncode,
            stderr=proc.stderr,
            command=cmd,
        )
    return proc


def check_ffmpeg_installed() -> tuple[bool, str | None]:
    """Return (installed, version_line) without raising."""
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        return False, None
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return False, None
        first_line = proc.stdout.splitlines()[0].strip() if proc.stdout else "ffmpeg"
        return True, first_line
    except Exception:
        return False, None


def ensure_ffmpeg_installed() -> str:
    """Validate that ffmpeg and ffprobe exist on PATH; raise DependencyMissingError otherwise."""
    installed, version = check_ffmpeg_installed()
    if not installed or version is None:
        raise DependencyMissingError(
            "ffmpeg and ffprobe must be installed and available on PATH. "
            "Install ffmpeg (e.g., `sudo apt install ffmpeg`, `brew install ffmpeg`, "
            "or `winget install Gyan.FFmpeg`) before starting the backend."
        )
    return version


def probe_media(media_path: Path) -> MediaInfo:
    """Inspect media file duration, video resolution, fps, and audio stream presence."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(media_path),
    ]
    proc = _run_subprocess(cmd, "ffprobe")
    data = json.loads(proc.stdout or "{}")

    streams = data.get("streams", [])
    fmt = data.get("format", {})

    duration = float(fmt.get("duration") or 0.0)
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    codec_name: str | None = None
    has_audio = False

    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and width is None:
            width = int(stream["width"]) if stream.get("width") else None
            height = int(stream["height"]) if stream.get("height") else None
            codec_name = stream.get("codec_name")
            rate_str = stream.get("avg_frame_rate") or stream.get("r_frame_rate")
            if rate_str and "/" in rate_str:
                num, den = rate_str.split("/", maxsplit=1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
            if duration <= 0.0 and stream.get("duration"):
                duration = float(stream["duration"])
        elif codec_type == "audio":
            has_audio = True
            if duration <= 0.0 and stream.get("duration"):
                duration = float(stream["duration"])

    return MediaInfo(
        duration=round(duration, 4),
        width=width,
        height=height,
        fps=fps,
        has_audio=has_audio,
        codec_name=codec_name,
    )


def trim_video(
    input_path: Path,
    output_path: Path,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> Path:
    """Trim source video accurately to [start_sec, end_sec] into a browser-friendly MP4."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-i",
        str(input_path),
    ]
    if end_sec is not None:
        duration = max(0.05, end_sec - max(0.0, start_sec))
        cmd.extend(["-t", f"{duration:.3f}"])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def transcode_preview_mp4(input_path: Path, output_path: Path) -> Path:
    """Convert an OGV or other video into a browser-scrubbable MP4 preview."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    info = probe_media(input_path)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
    ]
    if info.has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.append("-an")
    cmd.extend(["-movflags", "+faststart", str(output_path)])
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def extract_audio_wav(
    input_path: Path,
    output_path: Path,
    sample_rate: int = 44100,
    channels: int = 2,
) -> Path:
    """Extract uncompressed PCM 16-bit WAV audio from a video or audio file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(sample_rate),
        "-ac",
        str(channels),
        str(output_path),
    ]
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def transcode_ogv_720p(input_path: Path, output_path: Path, quality: int = 7) -> Path:
    """Transcode trimmed video to Godot Ogg Theora (libtheora), audio stripped, <=720p."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Cap height at 720p without upscaling smaller videos; ensure even width/height for Theora
    scale_filter = (
        "scale='if(gt(ih,720),trunc(oh*a/2)*2,trunc(iw/2)*2)':'if(gt(ih,720),720,trunc(ih/2)*2)'"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-an",
        "-vf",
        scale_filter,
        "-c:v",
        "libtheora",
        "-q:v",
        str(quality),
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def transcode_backing_ogg(input_path: Path, output_path: Path, quality: int = 5) -> Path:
    """Encode backing stem to Ogg Vorbis (_backing_track.ogg)."""
    return transcode_backing_audio(input_path, output_path, fmt="ogg", quality=quality)


def transcode_backing_audio(
    input_path: Path,
    output_path: Path,
    fmt: str = "mp3",
    quality: int = 5,
) -> Path:
    """Encode composite backing track to MP3 (default), WAV, or OGG for Choicer Voicer v0.5+."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vn",
    ]
    if fmt == "wav":
        cmd.extend(["-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2"])
    elif fmt == "ogg":
        cmd.extend(["-c:a", "libvorbis", "-q:a", str(quality)])
    else:
        cmd.extend(["-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "2"])
    cmd.append(str(output_path))
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def _merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Sort and merge overlapping or nearly touching [start, end] spans."""
    cleaned = sorted((max(0.0, s), e) for s, e in intervals if e > s)
    if not cleaned:
        return []
    merged: list[list[float]] = [[cleaned[0][0], cleaned[0][1]]]
    for start, end in cleaned[1:]:
        if start <= merged[-1][1] + 0.01:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(item[0], item[1]) for item in merged]


def _build_mask_expression(intervals: list[tuple[float, float]], crossfade_sec: float) -> str:
    """Build an FFmpeg frame-evaluated mask M(t) in [0, 1]: 1 inside clips, 0 outside."""
    ramp = max(0.005, crossfade_sec)
    terms: list[str] = []
    for start, end in intervals:
        s_lo = max(0.0, start - ramp)
        e_hi = end + ramp
        if s_lo <= 0.0 and start <= 0.0:
            lead = "1"
        else:
            lead_ramp = max(0.005, start - s_lo)
            lead = f"clip((t-{s_lo:.4f})/{lead_ramp:.4f},0,1)"
        trail = f"clip(({e_hi:.4f}-t)/{ramp:.4f},0,1)"
        terms.append(f"({lead}*{trail})")
    return f"min(1,{'+'.join(terms)})"


def build_composite_backing_wav(
    original_audio_path: Path | None,
    backing_stem_path: Path | None,
    clip_intervals: list[tuple[float, float]],
    output_path: Path,
    crossfade_ms: float = 50.0,
) -> Path:
    """Build a complete scene backing track WAV with non-clip SFX restored or dialogue muted.

    - When both ``original_audio_path`` and AI ``backing_stem_path`` exist: plays the AI
      instrumental stem during clip spans and smoothly crossfades (50 ms) back to the full
      original audio in all non-clip gaps so background sound effects are preserved.
    - When only ``original_audio_path`` exists (vocal separation OFF / Manual Mode): smoothly
      mutes clip spans while keeping 100% of original music and SFX outside spoken lines.
    - When only ``backing_stem_path`` exists (e.g., imported pack): copies it directly.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    has_orig = original_audio_path is not None and original_audio_path.exists()
    has_back = backing_stem_path is not None and backing_stem_path.exists()

    if not has_orig and not has_back:
        raise ExternalCommandError(
            tool="ffmpeg",
            returncode=1,
            stderr=(
                "Cannot build composite backing track: neither original nor backing audio exists."
            ),
        )

    if not has_orig and has_back:
        assert backing_stem_path is not None
        extract_audio_wav(backing_stem_path, output_path, sample_rate=44100, channels=2)
        return output_path

    assert original_audio_path is not None
    merged = _merge_intervals(clip_intervals)
    if not merged:
        extract_audio_wav(original_audio_path, output_path, sample_rate=44100, channels=2)
        return output_path

    mask_expr = _build_mask_expression(merged, crossfade_sec=crossfade_ms / 1000.0)
    script_path = output_path.parent / f".{output_path.stem}_filter.txt"

    try:
        if has_back:
            assert backing_stem_path is not None
            filter_graph = (
                f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"asetnsamples=n=256:p=0,"
                f"volume='1-({mask_expr})':eval=frame[orig_env];\n"
                f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"asetnsamples=n=256:p=0,"
                f"volume='{mask_expr}':eval=frame[back_env];\n"
                f"[orig_env][back_env]amix=inputs=2:duration=first:normalize=0[out]\n"
            )
            script_path.write_text(filter_graph, encoding="utf-8")
            cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(original_audio_path),
                "-i",
                str(backing_stem_path),
                "-filter_complex_script",
                str(script_path),
                "-map",
                "[out]",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(output_path),
            ]
        else:
            filter_graph = (
                f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"asetnsamples=n=256:p=0,"
                f"volume='1-({mask_expr})':eval=frame[out]\n"
            )
            script_path.write_text(filter_graph, encoding="utf-8")
            cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(original_audio_path),
                "-filter_complex_script",
                str(script_path),
                "-map",
                "[out]",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(output_path),
            ]
        _run_subprocess(cmd, "ffmpeg")
        return output_path
    finally:
        script_path.unlink(missing_ok=True)


def detect_max_volume_db(
    audio_path: Path,
    start_sec: float | None = None,
    end_sec: float | None = None,
    channels: int | None = None,
) -> float | None:
    """Measure peak volume in dBFS for an audio file or slice using ffmpeg volumedetect."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats"]
    if start_sec is not None:
        cmd.extend(["-ss", f"{max(0.0, start_sec):.4f}"])
    cmd.extend(["-i", str(audio_path)])
    if end_sec is not None and start_sec is not None:
        duration = max(0.02, end_sec - max(0.0, start_sec))
        cmd.extend(["-t", f"{duration:.4f}"])
    if channels is not None:
        cmd.extend(["-ac", str(channels)])
    cmd.extend(["-af", "volumedetect", "-f", "null", "-"])
    proc = _run_subprocess(cmd, "ffmpeg")
    match = _MAX_VOLUME_RE.search(proc.stderr)
    if not match:
        return None
    return float(match.group(1))


def slice_and_peak_normalize_wav(
    audio_path: Path,
    output_path: Path,
    start_sec: float,
    end_sec: float,
    target_peak_db: float = -1.0,
    sample_rate: int = 44100,
    fade_ms: float = 10.0,
) -> Path:
    """Slice [start_sec, end_sec] into PCM WAV, peak-normalize, and apply subtle edge fades."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.02, end_sec - start_sec)

    max_db = detect_max_volume_db(
        audio_path,
        start_sec=start_sec,
        end_sec=end_sec,
        channels=1,
    )
    gain_db = 0.0
    if max_db is not None and max_db > -80.0:
        gain_db = target_peak_db - max_db
        # Cap boost to +30 dB so near-silent clips don't amplify noise floor excessively
        gain_db = max(-30.0, min(30.0, gain_db))

    filters: list[str] = []
    if abs(gain_db) > 0.05:
        filters.append(f"volume={gain_db:.2f}dB")
    if fade_ms > 0.0 and duration >= 0.05:
        fade_sec = min(fade_ms / 1000.0, duration / 4.0)
        fade_out_start = max(0.0, duration - fade_sec)
        filters.append(f"afade=t=in:st=0:d={fade_sec:.4f}")
        filters.append(f"afade=t=out:st={fade_out_start:.4f}:d={fade_sec:.4f}")

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start_sec):.4f}",
        "-i",
        str(audio_path),
        "-t",
        f"{duration:.4f}",
        "-vn",
    ]
    if filters:
        cmd.extend(["-af", ",".join(filters)])
    cmd.extend(
        [
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            str(output_path),
        ]
    )
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def snap_clip_silence(
    audio_path: Path,
    start_sec: float,
    end_sec: float,
    noise_db: float = -35.0,
    pad_ms: float = 40.0,
    min_silence_sec: float = 0.05,
) -> tuple[float, float]:
    """Detect leading and trailing silence in [start_sec, end_sec] and return tightened bounds."""
    duration = max(0.05, end_sec - start_sec)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-ss",
        f"{max(0.0, start_sec):.4f}",
        "-i",
        str(audio_path),
        "-t",
        f"{duration:.4f}",
        "-af",
        f"silencedetect=noise={noise_db:.1f}dB:d={min_silence_sec:.3f}",
        "-f",
        "null",
        "-",
    ]
    proc = _run_subprocess(cmd, "ffmpeg")

    starts = [float(m.group(1)) for m in _SILENCE_START_RE.finditer(proc.stderr)]
    ends = [float(m.group(1)) for m in _SILENCE_END_RE.finditer(proc.stderr)]

    pad_sec = pad_ms / 1000.0
    lead_trim = 0.0
    trail_trim = 0.0

    # Leading silence begins right at ~0.0s and ends before clip finishes
    if starts and ends and starts[0] <= 0.05 and ends[0] < duration - 0.05:
        lead_trim = max(0.0, ends[0] - pad_sec)

    # Trailing silence starts before end and never ends before duration (or ends right at duration)
    if starts:
        last_start = starts[-1]
        has_matching_end = len(ends) >= len(starts) and ends[-1] < duration - 0.05
        if not has_matching_end and last_start > lead_trim + 0.05:
            trail_trim = max(0.0, (duration - last_start) - pad_sec)

    new_start = round(start_sec + lead_trim, 3)
    new_end = round(end_sec - trail_trim, 3)

    if new_end - new_start < 0.08:
        return round(start_sec, 3), round(end_sec, 3)
    return new_start, new_end


def capture_frame_jpg(
    video_path: Path,
    output_path: Path,
    timestamp_sec: float,
    max_width: int = 640,
) -> Path:
    """Capture a single video frame as JPEG at timestamp_sec for per-clip visual cues."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        f"scale='min({max_width},iw)':-2",
        "-q:v",
        "3",
        str(output_path),
    ]
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def capture_icon_png(
    video_path: Path,
    output_path: Path,
    timestamp_sec: float,
    size: int = 256,
) -> Path:
    """Capture a square center-cropped PNG thumbnail for _icon.png."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    crop_filter = f"scale='if(gt(iw,ih),-1,{size})':'if(gt(iw,ih),{size},-1)',crop={size}:{size}"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        crop_filter,
        str(output_path),
    ]
    _run_subprocess(cmd, "ffmpeg")
    return output_path


def compose_timeline_wav(
    clips: list[tuple[Path, float]],
    total_duration: float,
    output_path: Path,
    sample_rate: int = 44100,
) -> Path:
    """Place multiple imported clip WAVs onto a silent timeline so WaveSurfer displays them."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    safe_duration = max(0.5, total_duration)

    if not clips:
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={sample_rate}:cl=mono",
            "-t",
            f"{safe_duration:.3f}",
            "-acodec",
            "pcm_s16le",
            str(output_path),
        ]
        _run_subprocess(cmd, "ffmpeg")
        return output_path

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-t",
        f"{safe_duration:.3f}",
        "-i",
        f"anullsrc=r={sample_rate}:cl=mono",
    ]
    filter_parts: list[str] = []
    mix_labels = ["[0:a]"]
    for idx, (clip_path, start_sec) in enumerate(clips, start=1):
        cmd.extend(["-i", str(clip_path)])
        delay_ms = max(0, int(round(start_sec * 1000)))
        filter_parts.append(
            f"[{idx}:a]adelay={delay_ms}|{delay_ms},aformat=channel_layouts=mono[c{idx}]"
        )
        mix_labels.append(f"[c{idx}]")

    mix_expr = f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[out]"
    filter_parts.append(mix_expr)

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[out]",
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            str(output_path),
        ]
    )
    _run_subprocess(cmd, "ffmpeg")
    return output_path
