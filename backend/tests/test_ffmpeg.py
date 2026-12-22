"""Unit tests for ffmpeg/ffprobe media processing wrappers."""

from __future__ import annotations

from pathlib import Path

import pytest

from dubpack.exceptions import ExternalCommandError
from dubpack.pipeline.ffmpeg import (
    build_composite_backing_wav,
    capture_frame_jpg,
    capture_icon_png,
    detect_max_volume_db,
    ensure_ffmpeg_installed,
    extract_audio_wav,
    probe_media,
    slice_and_peak_normalize_wav,
    snap_clip_silence,
    transcode_backing_audio,
    transcode_backing_ogg,
    transcode_ogv_720p,
    trim_video,
)


def test_ensure_ffmpeg_installed() -> None:
    version = ensure_ffmpeg_installed()
    assert "ffmpeg" in version.lower()


def test_probe_and_trim_video(sample_video_1080p: Path, tmp_path: Path) -> None:
    info = probe_media(sample_video_1080p)
    assert info.width == 1440
    assert info.height == 1080
    assert info.has_audio is True
    assert info.duration == pytest.approx(3.0, abs=0.25)

    trimmed = trim_video(
        sample_video_1080p,
        tmp_path / "trimmed.mp4",
        start_sec=0.5,
        end_sec=2.0,
    )
    trimmed_info = probe_media(trimmed)
    assert trimmed_info.duration == pytest.approx(1.5, abs=0.2)
    assert trimmed_info.has_audio is True


def test_transcode_ogv_720p_strips_audio_and_caps_height(
    sample_video_1080p: Path,
    tmp_path: Path,
) -> None:
    ogv = transcode_ogv_720p(sample_video_1080p, tmp_path / "dub_video.ogv")
    assert ogv.exists()
    info = probe_media(ogv)
    assert info.has_audio is False
    assert info.height == 720
    assert info.width == 960
    assert info.codec_name == "theora"


def test_slice_and_peak_normalize_wav(sample_video_1080p: Path, tmp_path: Path) -> None:
    wav_full = extract_audio_wav(sample_video_1080p, tmp_path / "full.wav")
    before_db = detect_max_volume_db(wav_full, start_sec=0.2, end_sec=1.2)
    assert before_db is not None
    assert before_db < -12.0

    sliced = slice_and_peak_normalize_wav(
        wav_full,
        tmp_path / "clip.wav",
        start_sec=0.2,
        end_sec=1.2,
        target_peak_db=-1.0,
    )
    assert sliced.exists()
    sliced_info = probe_media(sliced)
    assert sliced_info.duration == pytest.approx(1.0, abs=0.05)

    after_db = detect_max_volume_db(sliced)
    assert after_db is not None
    assert after_db == pytest.approx(-1.0, abs=0.6)


def test_snap_clip_silence_tightens_bounds(
    sample_audio_with_silence: Path,
    tmp_path: Path,
) -> None:
    new_start, new_end = snap_clip_silence(
        sample_audio_with_silence,
        start_sec=0.0,
        end_sec=2.4,
        noise_db=-35.0,
        pad_ms=40.0,
    )
    # Leading 0.6s silence should be trimmed down close to ~0.56s, trailing 0.8s down to ~1.64s
    assert 0.45 <= new_start <= 0.65
    assert 1.55 <= new_end <= 1.75


def test_transcode_backing_formats_and_frames(sample_video_1080p: Path, tmp_path: Path) -> None:
    wav = extract_audio_wav(sample_video_1080p, tmp_path / "audio.wav")
    mp3 = transcode_backing_audio(wav, tmp_path / "_backing_track.mp3", fmt="mp3")
    assert mp3.exists() and mp3.stat().st_size > 100

    wav_out = transcode_backing_audio(wav, tmp_path / "_backing_track.wav", fmt="wav")
    assert wav_out.exists() and wav_out.stat().st_size > 100

    ogg = transcode_backing_ogg(wav, tmp_path / "_backing_track.ogg")
    assert ogg.exists() and ogg.stat().st_size > 100

    jpg = capture_frame_jpg(sample_video_1080p, tmp_path / "frame.jpg", timestamp_sec=1.0)
    assert jpg.exists() and jpg.stat().st_size > 100

    icon = capture_icon_png(sample_video_1080p, tmp_path / "_icon.png", timestamp_sec=1.0, size=128)
    icon_info = probe_media(icon)
    assert icon.exists()
    assert icon_info.width == 128
    assert icon_info.height == 128


def test_build_composite_backing_ai_and_ducked_fallback(
    sample_video_1080p: Path,
    tmp_path: Path,
) -> None:
    import subprocess

    orig_wav = extract_audio_wav(sample_video_1080p, tmp_path / "orig.wav")
    # Create a completely silent AI backing stem (simulates AI stripping a sound effect!)
    silent_backing = tmp_path / "silent_backing.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=3.0",
            "-acodec",
            "pcm_s16le",
            str(silent_backing),
        ],
        check=True,
    )

    # AI-composite mode: inside clip [1.0, 2.0] uses silent_backing; outside restores orig_wav SFX!
    ai_comp = build_composite_backing_wav(
        original_audio_path=orig_wav,
        backing_stem_path=silent_backing,
        clip_intervals=[(1.0, 2.0)],
        output_path=tmp_path / "ai_comp.wav",
        crossfade_ms=50.0,
    )
    assert ai_comp.exists()
    gap_db = detect_max_volume_db(ai_comp, start_sec=0.1, end_sec=0.7)
    clip_db = detect_max_volume_db(ai_comp, start_sec=1.2, end_sec=1.8)
    tail_db = detect_max_volume_db(ai_comp, start_sec=2.3, end_sec=2.8)
    assert gap_db is not None and gap_db > -30.0
    assert tail_db is not None and tail_db > -30.0
    assert clip_db is None or clip_db < -60.0

    # Ducked fallback mode (backing_stem_path=None): mutes clip span, keeps original SFX outside!
    ducked = build_composite_backing_wav(
        original_audio_path=orig_wav,
        backing_stem_path=None,
        clip_intervals=[(1.0, 2.0)],
        output_path=tmp_path / "ducked.wav",
        crossfade_ms=50.0,
    )
    assert ducked.exists()
    ducked_gap_db = detect_max_volume_db(ducked, start_sec=0.1, end_sec=0.7)
    ducked_clip_db = detect_max_volume_db(ducked, start_sec=1.2, end_sec=1.8)
    assert ducked_gap_db is not None and ducked_gap_db > -30.0
    assert ducked_clip_db is None or ducked_clip_db < -60.0


def test_probe_invalid_file_raises_external_command_error(tmp_path: Path) -> None:
    bad_file = tmp_path / "not_a_video.mp4"
    bad_file.write_text("corrupt data", encoding="utf-8")
    with pytest.raises(ExternalCommandError) as exc_info:
        probe_media(bad_file)
    assert exc_info.value.tool == "ffprobe"
    assert exc_info.value.returncode != 0
