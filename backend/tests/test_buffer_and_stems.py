"""Unit tests for clip edge buffering and audio-separator stem classification/mixing."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dubpack.models import ClipSegment
from dubpack.pipeline.buffer import apply_clip_buffer
from dubpack.pipeline.ffmpeg import probe_media
from dubpack.pipeline.separator import classify_separator_outputs, mix_stems_wav


def test_apply_clip_buffer_symmetric_and_non_compounding() -> None:
    clips = [
        ClipSegment(id="c1", start_sec=1.0, end_sec=2.0, caption="First"),
        ClipSegment(id="c2", start_sec=4.0, end_sec=5.0, caption="Second"),
    ]

    # Initial 150ms buffer expands symmetrically and anchors raw bounds
    padded_150 = apply_clip_buffer(clips, buffer_ms=150, scene_duration=10.0)
    assert padded_150[0].start_sec == pytest.approx(0.85)
    assert padded_150[0].end_sec == pytest.approx(2.15)
    assert padded_150[0].raw_start_sec == pytest.approx(1.0)
    assert padded_150[0].raw_end_sec == pytest.approx(2.0)
    assert padded_150[1].start_sec == pytest.approx(3.85)
    assert padded_150[1].end_sec == pytest.approx(5.15)

    # Re-applying 250ms re-computes from raw bounds (does NOT compound to 400ms!)
    padded_250 = apply_clip_buffer(padded_150, buffer_ms=250, scene_duration=10.0)
    assert padded_250[0].start_sec == pytest.approx(0.75)
    assert padded_250[0].end_sec == pytest.approx(2.25)

    # Resetting to 0ms restores exact original bounds
    reset = apply_clip_buffer(padded_250, buffer_ms=0, scene_duration=10.0)
    assert reset[0].start_sec == pytest.approx(1.0)
    assert reset[0].end_sec == pytest.approx(2.0)
    assert reset[1].start_sec == pytest.approx(4.0)
    assert reset[1].end_sec == pytest.approx(5.0)


def test_apply_clip_buffer_midpoint_clamping_and_scene_bounds() -> None:
    clips = [
        ClipSegment(id="c1", start_sec=0.05, end_sec=1.0, caption="Tight start"),
        ClipSegment(id="c2", start_sec=1.1, end_sec=2.95, caption="Close neighbor"),
    ]
    # Gap between 1.0 and 1.1 is 100ms; midpoint is 1.05.
    # A 200ms buffer must clamp c1.start at 0.0, c1.end & c2.start at 1.05, and c2.end at 3.0.
    padded = apply_clip_buffer(clips, buffer_ms=200, scene_duration=3.0)
    assert padded[0].start_sec == pytest.approx(0.0)
    assert padded[0].end_sec == pytest.approx(1.05)
    assert padded[1].start_sec == pytest.approx(1.05)
    assert padded[1].end_sec == pytest.approx(3.0)
    assert padded[0].end_sec <= padded[1].start_sec


def test_classify_separator_outputs_no_vocals_and_four_stem(tmp_path: Path) -> None:
    # 2-stem Demucs naming: "(No_Vocals)" contains "vocal" substring — must NOT be misclassified!
    no_vocals = tmp_path / "track_(No_Vocals)_htdemucs.wav"
    vocals = tmp_path / "track_(Vocals)_htdemucs.wav"
    v, non_v = classify_separator_outputs([no_vocals, vocals])
    assert v == vocals
    assert non_v == [no_vocals]

    # 2-stem Instrumental + Vocals
    inst = tmp_path / "song_(Instrumental)_melband.wav"
    vox = tmp_path / "song_(Vocals)_melband.wav"
    v2, non_v2 = classify_separator_outputs([inst, vox])
    assert v2 == vox
    assert non_v2 == [inst]

    # 4-stem htdemucs_ft: Vocals + Drums + Bass + Other -> all 3 non-vocal stems returned
    drums = tmp_path / "scene_(Drums)_htdemucs_ft.wav"
    bass = tmp_path / "scene_(Bass)_htdemucs_ft.wav"
    other = tmp_path / "scene_(Other)_htdemucs_ft.wav"
    vox4 = tmp_path / "scene_(Vocals)_htdemucs_ft.wav"
    v4, non_v4 = classify_separator_outputs([drums, bass, other, vox4])
    assert v4 == vox4
    assert set(non_v4) == {drums, bass, other}


def test_mix_stems_wav_combines_multiple_stems(tmp_path: Path) -> None:
    stem_a = tmp_path / "drums.wav"
    stem_b = tmp_path / "other.wav"
    for out, freq in ((stem_a, 220), (stem_b, 660)):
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
                f"sine=frequency={freq}:sample_rate=44100:duration=1.0",
                "-ac",
                "2",
                "-acodec",
                "pcm_s16le",
                str(out),
            ],
            check=True,
        )

    mixed = mix_stems_wav([stem_a, stem_b], tmp_path / "backing.wav")
    assert mixed.exists()
    info = probe_media(mixed)
    assert info.has_audio is True
    assert info.duration == pytest.approx(1.0, abs=0.05)


def test_ensure_torchaudio_compat_restores_removed_attributes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    import types

    from dubpack.pipeline.transcribe import ensure_torchaudio_compat

    fake_ta = types.ModuleType("torchaudio")
    monkeypatch.setitem(sys.modules, "torchaudio", fake_ta)

    assert not hasattr(fake_ta, "AudioMetaData")
    assert not hasattr(fake_ta, "list_audio_backends")

    ensure_torchaudio_compat()

    assert hasattr(fake_ta, "AudioMetaData")
    meta = fake_ta.AudioMetaData(sample_rate=16000, num_frames=32000, num_channels=1)
    assert meta.sample_rate == 16000
    assert fake_ta.list_audio_backends() == ["soundfile"]
    assert fake_ta.get_audio_backend() == "soundfile"
    assert hasattr(fake_ta, "info")
