"""Import existing Choicer Voicer v0.5+ dub packs (ZIP or folder) back into editable projects."""

from __future__ import annotations

import ast
import shutil
import tempfile
import zipfile
from pathlib import Path

from dubpack.exceptions import PackImportError
from dubpack.models import (
    CHARACTER_PALETTE,
    Character,
    ClipSegment,
    ExportCacheState,
    MediaSource,
    PackInfo,
    ProcessingConfig,
    Project,
)
from dubpack.pipeline.ffmpeg import (
    capture_frame_jpg,
    compose_timeline_wav,
    extract_audio_wav,
    probe_media,
    transcode_preview_mp4,
)
from dubpack.store import ProjectStore

_AUDIO_EXTS = (".wav", ".mp3", ".ogg")


def parse_godot_config(text: str) -> dict[str, dict[str, object]]:
    """Parse Godot ConfigFile (.ini/.txt) syntax safely without stdlib configparser quirks."""
    sections: dict[str, dict[str, object]] = {}
    current_section = "default"
    sections[current_section] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip()
            sections.setdefault(current_section, {})
            continue
        if "=" not in line:
            continue
        key, raw_val = line.split("=", maxsplit=1)
        key = key.strip()
        val_str = raw_val.strip()

        parsed_val: object = val_str
        if val_str == "true":
            parsed_val = True
        elif val_str == "false":
            parsed_val = False
        else:
            try:
                parsed_val = ast.literal_eval(val_str)
            except Exception:
                parsed_val = val_str.strip('"')
        sections[current_section][key] = parsed_val
    return sections


def _find_pack_root(base_dir: Path) -> Path:
    """Locate the directory containing dub_video.ogv (either base_dir or a single nested child)."""
    if (base_dir / "dub_video.ogv").exists():
        return base_dir
    for candidate in sorted(base_dir.rglob("dub_video.ogv")):
        if "__MACOSX" not in candidate.parts:
            return candidate.parent
    raise PackImportError("Could not find 'dub_video.ogv' inside the provided pack.")


def import_pack_from_folder(pack_folder: Path, store: ProjectStore) -> Project:
    """Import an extracted Choicer Voicer v0.5+ pack directory into a new editable workspace."""
    if not pack_folder.exists() or not pack_folder.is_dir():
        raise PackImportError(f"Pack folder does not exist: {pack_folder}")

    pack_root = _find_pack_root(pack_folder)
    ogv_path = pack_root / "dub_video.ogv"
    video_info = probe_media(ogv_path)

    # Parse _pack_info.ini if present
    pack_name = pack_root.name.replace("_", " ").strip() or "Imported Dub Pack"
    subtitle = ""
    authors: list[str] = []
    description = ""

    pack_info_path = pack_root / "_pack_info.ini"
    if pack_info_path.exists():
        parsed = parse_godot_config(pack_info_path.read_text(encoding="utf-8", errors="replace"))
        sec = parsed.get("pack") or parsed.get("default") or {}
        if isinstance(sec.get("name"), str) and str(sec["name"]).strip():
            pack_name = str(sec["name"]).strip()
        elif isinstance(sec.get("title"), str) and str(sec["title"]).strip():
            pack_name = str(sec["title"]).strip()
        if isinstance(sec.get("subtitle"), str):
            subtitle = str(sec["subtitle"])
        raw_authors = sec.get("authors")
        if isinstance(raw_authors, list):
            authors = [str(a).strip() for a in raw_authors if str(a).strip()]
        elif isinstance(raw_authors, str) and raw_authors.strip():
            authors = [raw_authors.strip()]
        if isinstance(sec.get("description"), str):
            description = str(sec["description"])

    author_txt = pack_root / "_author.txt"
    if not authors and author_txt.exists():
        author_text = author_txt.read_text(encoding="utf-8", errors="replace").strip()
        if author_text:
            authors = [author_text]

    project = Project(
        status="ready",
        source=MediaSource(
            kind="imported_pack",
            original_filename=pack_root.name,
            media_info=video_info,
        ),
        processing=ProcessingConfig(separate_vocals=False),
        scene_duration=video_info.duration,
        pack_info=PackInfo(
            name=pack_name,
            subtitle=subtitle,
            authors=authors,
            description=description,
        ),
    )
    store.create(project)

    # Cache the original dub_video.ogv directly for instant re-export
    cached_ogv = store.cached_ogv_path(project.id)
    shutil.copy2(ogv_path, cached_ogv)
    project.export_cache = ExportCacheState(ogv_cache_key="imported")

    # Transcode a browser-scrubbable MP4 preview copy
    trimmed_mp4 = store.trimmed_video_path(project.id)
    transcode_preview_mp4(ogv_path, trimmed_mp4)
    project.has_trimmed_video = True

    # Import custom icon if present
    for icon_candidate in ("_icon.png", "_icon.jpg", "_icon.webp"):
        src_icon = pack_root / icon_candidate
        if src_icon.exists():
            shutil.copy2(src_icon, store.custom_icon_path(project.id))
            project.pack_info.has_custom_icon = True
            break

    # Import backing track if present (preserve format in cache for instant re-export)
    for fmt in ("mp3", "ogg", "wav"):
        backing_src = pack_root / f"_backing_track.{fmt}"
        if backing_src.exists():
            extract_audio_wav(backing_src, store.backing_stem_path(project.id))
            project.has_backing_stem = True
            project.processing.separate_vocals = True
            project.pack_info.backing_format = fmt  # type: ignore[assignment]
            shutil.copy2(backing_src, store.cached_backing_path(project.id, fmt))
            project.export_cache.backing_cache_key = "imported"
            project.export_cache.backing_cache_format = fmt  # type: ignore[assignment]
            break

    # Discover clip audio files (ignoring underscore-prefixed pack assets and dub_video)
    audio_files = sorted(
        p
        for p in pack_root.iterdir()
        if p.is_file()
        and p.suffix.lower() in _AUDIO_EXTS
        and not p.name.startswith("_")
        and p.stem.lower() != "dub_video"
    )

    characters_by_name: dict[str, Character] = {}
    clips: list[ClipSegment] = []
    timeline_entries: list[tuple[Path, float]] = []
    imported_dir = store.imported_clips_dir(project.id)
    frames_dir = store.frames_dir(project.id)

    for audio_file in audio_files:
        stem = audio_file.stem
        meta_path = pack_root / f"{stem}.ini"
        if not meta_path.exists():
            meta_path = pack_root / f"{stem}.txt"

        caption = stem
        start_sec = 0.0
        char_name: str | None = None
        dub_only = False

        if meta_path.exists():
            parsed_meta = parse_godot_config(
                meta_path.read_text(encoding="utf-8", errors="replace")
            )
            data = parsed_meta.get("data") or parsed_meta.get("default") or {}
            if isinstance(data.get("caption"), str):
                caption = str(data["caption"])
            raw_ts = data.get("dub_timestamps")
            if isinstance(raw_ts, list) and raw_ts:
                try:
                    start_sec = max(0.0, float(raw_ts[0]))
                except (TypeError, ValueError):
                    start_sec = 0.0
            raw_chars = data.get("dub_characters")
            if isinstance(raw_chars, list) and raw_chars:
                char_name = str(raw_chars[0]).strip() or None
            if isinstance(data.get("dub_only"), bool):
                dub_only = bool(data["dub_only"])

        clip_info = probe_media(audio_file)
        clip_duration = max(0.05, clip_info.duration)
        end_sec = round(start_sec + clip_duration, 3)

        # Copy/convert clip audio into imported_clips/ as WAV
        dest_wav = imported_dir / f"{stem}.wav"
        if audio_file.suffix.lower() == ".wav":
            shutil.copy2(audio_file, dest_wav)
        else:
            extract_audio_wav(audio_file, dest_wav, channels=1)

        char_id: str | None = None
        if char_name:
            if char_name not in characters_by_name:
                color = CHARACTER_PALETTE[len(characters_by_name) % len(CHARACTER_PALETTE)]
                characters_by_name[char_name] = Character(name=char_name, color=color)
            char_id = characters_by_name[char_name].id

        clip = ClipSegment(
            start_sec=round(start_sec, 3),
            end_sec=end_sec,
            raw_start_sec=round(start_sec, 3),
            raw_end_sec=end_sec,
            caption=caption,
            character_id=char_id,
            dub_only=dub_only,
            audio_source="imported_clip",
            imported_wav_filename=dest_wav.name,
        )

        # Capture or copy frame thumbnail
        thumb_name = f"{clip.id}.jpg"
        existing_jpg = pack_root / f"{stem}.jpg"
        if existing_jpg.exists():
            shutil.copy2(existing_jpg, frames_dir / thumb_name)
        else:
            midpoint = clip.start_sec + (clip.duration / 2.0)
            capture_frame_jpg(trimmed_mp4, frames_dir / thumb_name, timestamp_sec=midpoint)
        clip.thumbnail_filename = thumb_name

        clips.append(clip)
        timeline_entries.append((dest_wav, clip.start_sec))

    clips.sort(key=lambda c: (c.start_sec, c.end_sec))
    total_duration = max(
        video_info.duration,
        max((c.end_sec for c in clips), default=0.0),
    )
    project.scene_duration = round(total_duration, 3)

    # Compose a composite vocals.wav for WaveSurfer visualization & playback
    compose_timeline_wav(timeline_entries, total_duration, store.vocals_stem_path(project.id))
    project.has_vocals_stem = True

    # Also expose backing (or composite vocals) as original audio fallback
    if project.has_backing_stem:
        shutil.copy2(store.vocals_stem_path(project.id), store.original_audio_path(project.id))
    else:
        shutil.copy2(store.vocals_stem_path(project.id), store.original_audio_path(project.id))
    project.has_original_audio = True

    project.characters = list(characters_by_name.values())
    project.clips = clips
    store.save(project)
    return project


def import_pack_from_zip(zip_path: Path, store: ProjectStore) -> Project:
    """Extract an exported Choicer Voicer pack ZIP safely and import it as a Project."""
    if not zipfile.is_zipfile(zip_path):
        raise PackImportError("Uploaded file is not a valid ZIP archive.")

    with tempfile.TemporaryDirectory(prefix="dubpack_import_") as tmp_dir_str:
        extract_dir = Path(tmp_dir_str)
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                # Protect against zip-slip path traversal
                member_path = (extract_dir / member.filename).resolve()
                if not str(member_path).startswith(str(extract_dir.resolve())):
                    raise PackImportError("ZIP archive contains an unsafe path.")
            zf.extractall(extract_dir)
        return import_pack_from_folder(extract_dir, store)
