"""Round-trip tests for importing exported Choicer Voicer v0.5+ packs (folder & ZIP)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from dubpack.models import Character, ClipSegment, PackInfo, Project
from dubpack.pipeline.exporter import export_pack_to_folder, export_pack_to_zip
from dubpack.pipeline.ffmpeg import extract_audio_wav, trim_video
from dubpack.pipeline.importer import import_pack_from_folder, import_pack_from_zip
from dubpack.store import ProjectStore


def test_round_trip_export_and_import_zip_and_folder(
    project_store: ProjectStore,
    sample_video_1080p: Path,
    tmp_path: Path,
) -> None:
    char_a = Character(name="Hero", color="#38bdf8")
    char_b = Character(name="Villain", color="#f472b6")
    source_proj = Project(
        status="ready",
        scene_duration=3.0,
        has_trimmed_video=True,
        has_original_audio=True,
        has_vocals_stem=True,
        has_backing_stem=True,
        characters=[char_a, char_b],
        clips=[
            ClipSegment(
                start_sec=0.25,
                end_sec=1.25,
                caption="Stop right there!",
                character_id=char_a.id,
            ),
            ClipSegment(
                start_sec=1.5,
                end_sec=2.5,
                caption="Never!",
                character_id=char_b.id,
                dub_only=True,
            ),
        ],
        pack_info=PackInfo(
            name="Bridge Showdown",
            subtitle="Act II",
            authors=["Tester"],
            description="Round trip test",
        ),
    )
    project_store.create(source_proj)
    trim_video(sample_video_1080p, project_store.trimmed_video_path(source_proj.id), 0.0, 3.0)
    wav = extract_audio_wav(
        project_store.trimmed_video_path(source_proj.id),
        project_store.original_audio_path(source_proj.id),
    )
    shutil.copy2(wav, project_store.vocals_stem_path(source_proj.id))
    shutil.copy2(wav, project_store.backing_stem_path(source_proj.id))

    zip_path = tmp_path / "Bridge_Showdown.zip"
    export_pack_to_zip(source_proj, project_store, zip_path)

    # Import back from ZIP
    imported = import_pack_from_zip(zip_path, project_store)
    assert imported.source.kind == "imported_pack"
    assert imported.pack_info.name == "Bridge Showdown"
    assert imported.pack_info.subtitle == "Act II"
    assert imported.pack_info.authors == ["Tester"]
    assert imported.has_trimmed_video is True
    assert imported.has_vocals_stem is True
    assert imported.has_backing_stem is True
    assert len(imported.characters) == 2
    assert {c.name for c in imported.characters} == {"Hero", "Villain"}
    assert len(imported.clips) == 2
    assert imported.clips[0].caption == "Stop right there!"
    assert imported.clips[0].start_sec == pytest.approx(0.25, abs=0.01)
    assert imported.clips[0].duration == pytest.approx(1.0, abs=0.06)
    assert imported.clips[1].caption == "Never!"
    assert imported.clips[1].dub_only is True

    # Edit caption and re-export to folder — should reuse cached imported OGV & backing!
    imported.clips[0].caption = "Halt right there!"
    project_store.save(imported)
    re_export = export_pack_to_folder(imported, project_store, tmp_path / "reexported")
    assert re_export.reused_ogv_cache is True
    assert re_export.reused_backing_cache is True

    # Also test direct folder import
    re_imported = import_pack_from_folder(re_export.export_path, project_store)
    assert re_imported.clips[0].caption == "Halt right there!"
