"""Unit tests for Choicer Voicer v0.5+ exporter, .ini schema, validation, and caching."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from dubpack.exceptions import PackValidationError
from dubpack.models import Character, ClipSegment, PackInfo, Project
from dubpack.pipeline.exporter import (
    audit_project,
    build_clip_basename,
    export_pack_to_folder,
    export_pack_to_zip,
    render_clip_ini,
    render_pack_info_ini,
)
from dubpack.pipeline.ffmpeg import extract_audio_wav, probe_media, trim_video
from dubpack.store import ProjectStore


def _make_ready_project(store: ProjectStore, sample_video: Path) -> Project:
    char_a = Character(name="Captain", color="#38bdf8")
    char_b = Character(name="Parrot", color="#f472b6")
    project = Project(
        status="ready",
        scene_duration=3.0,
        has_trimmed_video=True,
        has_original_audio=True,
        has_vocals_stem=True,
        has_backing_stem=True,
        characters=[char_a, char_b],
        clips=[
            ClipSegment(
                start_sec=0.2,
                end_sec=1.3,
                caption='Ahoy "matey"!',
                character_id=char_a.id,
                audio_source="vocals",
            ),
            ClipSegment(
                start_sec=1.5,
                end_sec=2.6,
                caption="Squawk! Pieces of eight!",
                character_id=char_b.id,
                dub_only=True,
                audio_source="original",
            ),
        ],
        pack_info=PackInfo(
            name="Pirate Scene",
            subtitle="Classic ship deck",
            authors=["Daniel", "Crew"],
            description="Test dub pack",
        ),
    )
    store.create(project)
    trim_video(sample_video, store.trimmed_video_path(project.id), start_sec=0.0, end_sec=3.0)
    orig_wav = extract_audio_wav(
        store.trimmed_video_path(project.id),
        store.original_audio_path(project.id),
    )
    shutil.copy2(orig_wav, store.vocals_stem_path(project.id))
    shutil.copy2(orig_wav, store.backing_stem_path(project.id))
    return project


def test_render_clip_ini_and_pack_info_schema() -> None:
    clip_ini = render_clip_ini(
        caption='Hello "world"\nnext line',
        start_sec=12.3,
        character_name="Mario",
        image_filename="01_Hello_world.jpg",
        dub_only=True,
    )
    assert "[data]" in clip_ini
    assert "caption=\"Hello 'world' next line\"" in clip_ini
    assert 'image="01_Hello_world.jpg"' in clip_ini
    assert "dub_timestamps=[12.3]" in clip_ini
    assert 'dub_characters=["Mario"]' in clip_ini
    assert "dub_only=true" in clip_ini

    pack_ini = render_pack_info_ini(
        PackInfo(name="My Pack", subtitle="Sub", authors=["Alice", "Bob"], description="Desc"),
        icon_filename="_icon.png",
    )
    assert "[pack]" in pack_ini
    assert 'name="My Pack"' in pack_ini
    assert 'authors=["Alice", "Bob"]' in pack_ini
    assert 'icon="_icon.png"' in pack_ini


def test_clip_basename_zero_padding_and_uniqueness() -> None:
    used: set[str] = set()
    first = build_clip_basename(1, 12, "Wait!", used)
    second = build_clip_basename(2, 12, "Wait!", used)
    assert first == "01_Wait"
    assert second == "02_Wait"


def test_audit_blocks_over_60s_and_warns_over_6s(
    project_store: ProjectStore,
    sample_video_1080p: Path,
) -> None:
    project = _make_ready_project(project_store, sample_video_1080p)
    project.clips.append(
        ClipSegment(
            start_sec=0.0,
            end_sec=7.5,
            caption="Longish line",
            character_id=project.characters[0].id,
        )
    )
    report = audit_project(project, project_store)
    assert report.can_export is True
    assert any(issue.code == "exceeds_soft_limit" for issue in report.issues)

    project.clips.append(
        ClipSegment(
            start_sec=0.0, end_sec=65.0, caption="Too long", character_id=project.characters[0].id
        )
    )
    blocked = audit_project(project, project_store)
    assert blocked.can_export is False
    assert any(issue.code == "exceeds_hard_limit" for issue in blocked.issues)

    with pytest.raises(PackValidationError):
        export_pack_to_folder(project, project_store, project_store.root / "out")


def test_export_folder_zip_and_cache_reuse(
    project_store: ProjectStore,
    sample_video_1080p: Path,
    tmp_path: Path,
) -> None:
    project = _make_ready_project(project_store, sample_video_1080p)

    # First export generates OGV and backing MP3 caches
    first = export_pack_to_folder(project, project_store, tmp_path / "packs_voice")
    assert first.reused_ogv_cache is False
    assert first.reused_backing_cache is False
    assert first.clip_count == 2

    pack_dir = first.export_path
    assert (pack_dir / "dub_video.ogv").exists()
    assert (pack_dir / "_backing_track.mp3").exists()
    assert (pack_dir / "_pack_info.ini").exists()
    assert (pack_dir / "_icon.png").exists()

    ogv_info = probe_media(pack_dir / "dub_video.ogv")
    assert ogv_info.has_audio is False
    assert ogv_info.height == 720

    wavs = sorted(pack_dir.glob("0*.wav"))
    inis = sorted(pack_dir.glob("0*.ini"))
    jpgs = sorted(pack_dir.glob("0*.jpg"))
    assert len(wavs) == 2
    assert len(inis) == 2
    assert len(jpgs) == 2

    # Second export (e.g. after editing a caption) reuses cached OGV and backing MP3!
    reloaded = project_store.load(project.id)
    reloaded.clips[0].caption = "Updated caption!"
    project_store.save(reloaded)

    zip_path = tmp_path / "Pirate_Scene.zip"
    second = export_pack_to_zip(reloaded, project_store, zip_path)
    assert second.reused_ogv_cache is True
    assert second.reused_backing_cache is True
    assert zip_path.exists()

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        assert "Pirate_Scene/dub_video.ogv" in names
        assert "Pirate_Scene/_backing_track.mp3" in names
        assert "Pirate_Scene/_pack_info.ini" in names
        assert any(name.endswith("Updated_caption.ini") for name in names)

    # Shifting clip boundaries invalidates composite backing cache while still reusing OGV
    shifted = project_store.load(project.id)
    shifted.clips[0].end_sec = 1.35
    project_store.save(shifted)
    third = export_pack_to_folder(shifted, project_store, tmp_path / "packs_voice_2")
    assert third.reused_ogv_cache is True
    assert third.reused_backing_cache is False


def test_export_backing_format_options_and_ducked_fallback(
    project_store: ProjectStore,
    sample_video_1080p: Path,
    tmp_path: Path,
) -> None:
    # Build a project WITHOUT AI vocal separation (has_backing_stem=False)
    char = Character(name="Hero", color="#38bdf8")
    project = Project(
        status="ready",
        scene_duration=3.0,
        has_trimmed_video=True,
        has_original_audio=True,
        has_vocals_stem=False,
        has_backing_stem=False,
        characters=[char],
        clips=[
            ClipSegment(
                start_sec=1.0,
                end_sec=2.0,
                caption="Middle line!",
                character_id=char.id,
                audio_source="original",
            ),
        ],
        pack_info=PackInfo(name="Manual Fallback", backing_format="wav"),
    )
    project_store.create(project)
    trim_video(sample_video_1080p, project_store.trimmed_video_path(project.id), 0.0, 3.0)
    extract_audio_wav(
        project_store.trimmed_video_path(project.id),
        project_store.original_audio_path(project.id),
    )

    res_wav = export_pack_to_folder(project, project_store, tmp_path / "out_wav")
    backing_wav = res_wav.export_path / "_backing_track.wav"
    assert backing_wav.exists()
    assert not (res_wav.export_path / "_backing_track.mp3").exists()

    # Non-clip span [0.1, 0.7] keeps original audio; clip span [1.2, 1.8] is ducked/silent
    from dubpack.pipeline.ffmpeg import detect_max_volume_db

    outside_db = detect_max_volume_db(backing_wav, start_sec=0.1, end_sec=0.7)
    inside_db = detect_max_volume_db(backing_wav, start_sec=1.2, end_sec=1.8)
    assert outside_db is not None and outside_db > -30.0
    assert inside_db is None or inside_db < -60.0

    # Switching backing_format to OGG produces _backing_track.ogg and reuses OGV cache
    reloaded = project_store.load(project.id)
    reloaded.pack_info.backing_format = "ogg"
    project_store.save(reloaded)
    res_ogg = export_pack_to_folder(reloaded, project_store, tmp_path / "out_ogg")
    assert res_ogg.reused_ogv_cache is True
    assert (res_ogg.export_path / "_backing_track.ogg").exists()
    assert not (res_ogg.export_path / "_backing_track.wav").exists()
