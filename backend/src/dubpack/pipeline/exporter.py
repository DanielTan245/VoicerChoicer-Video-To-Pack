"""Choicer Voicer v0.5+ Dub Pack exporter, audit validator, and OGV/backing cache."""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from dubpack.exceptions import PackValidationError
from dubpack.models import (
    AuditIssue,
    AuditReport,
    ClipSegment,
    PackInfo,
    Project,
    utc_now_iso,
)
from dubpack.pipeline.ffmpeg import (
    build_composite_backing_wav,
    capture_frame_jpg,
    capture_icon_png,
    slice_and_peak_normalize_wav,
    transcode_backing_audio,
    transcode_ogv_720p,
)
from dubpack.store import ProjectStore

HARD_MAX_CLIP_DURATION_SEC = 60.0
SOFT_MAX_CLIP_DURATION_SEC = 6.0


@dataclass(slots=True)
class ExportResult:
    export_path: Path
    pack_folder_name: str
    clip_count: int
    reused_ogv_cache: bool
    reused_backing_cache: bool


def sanitize_godot_string(text: str) -> str:
    """Sanitize a string for Godot ConfigFile double-quoted values."""
    cleaned = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()
    # Choicer Voicer packs avoid straight double quotes inside ConfigFile string values
    cleaned = cleaned.replace('"', "'")
    return cleaned


def sanitize_slug(text: str, fallback: str = "Line", max_len: int = 36) -> str:
    """Create a filesystem-safe Pascal/Underscore slug for clip filenames or pack folders."""
    alnum = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    if not alnum:
        return fallback
    return alnum[:max_len].rstrip("_") or fallback


def format_godot_timestamp(seconds: float) -> str:
    """Format timestamp in seconds cleanly (e.g., 0.55, 12.345, 0.0)."""
    rounded = round(max(0.0, seconds), 3)
    text = f"{rounded:.3f}".rstrip("0").rstrip(".")
    return text if "." in text else f"{text}.0" if text == "0" else text


def build_clip_basename(index: int, total_clips: int, caption: str, used_names: set[str]) -> str:
    """Generate zero-padded, unique numbered filename stem (e.g., 01_Nice_Of_The_Princess)."""
    width = max(2, len(str(max(1, total_clips))))
    prefix = f"{index:0{width}d}"
    slug = sanitize_slug(caption, fallback=f"Line_{prefix}", max_len=32)
    candidate = f"{prefix}_{slug}"
    suffix = 2
    while candidate in used_names:
        candidate = f"{prefix}_{slug}_{suffix}"
        suffix += 1
    used_names.add(candidate)
    return candidate


def render_clip_ini(
    *,
    caption: str,
    start_sec: float,
    character_name: str | None,
    image_filename: str | None = None,
    dub_only: bool = False,
) -> str:
    """Render per-clip Godot ConfigFile .ini conforming to The Choicer Voicer v0.5+."""
    safe_caption = sanitize_godot_string(caption)
    ts_str = format_godot_timestamp(start_sec)
    lines = ["[data]", "", f'caption="{safe_caption}"']
    if image_filename:
        lines.append(f'image="{sanitize_godot_string(image_filename)}"')
    lines.append(f"dub_timestamps=[{ts_str}]")
    if character_name:
        safe_char = sanitize_godot_string(character_name)
        lines.append(f'dub_characters=["{safe_char}"]')
    else:
        lines.append("dub_characters=[]")
    lines.append(f"dub_only={'true' if dub_only else 'false'}")
    return "\n".join(lines) + "\n"


def render_pack_info_ini(pack_info: PackInfo, icon_filename: str | None = None) -> str:
    """Render pack-level _pack_info.ini in Godot ConfigFile format."""
    authors_serialized = ", ".join(
        f'"{sanitize_godot_string(author)}"' for author in pack_info.authors if author.strip()
    )
    lines = [
        "[pack]",
        "",
        f'name="{sanitize_godot_string(pack_info.name)}"',
        f'subtitle="{sanitize_godot_string(pack_info.subtitle)}"',
        f"authors=[{authors_serialized}]",
        f'description="{sanitize_godot_string(pack_info.description)}"',
    ]
    if icon_filename:
        lines.append(f'icon="{sanitize_godot_string(icon_filename)}"')
    return "\n".join(lines) + "\n"


def compute_ogv_cache_key(project: Project, store: ProjectStore) -> str | None:
    """Compute stable cache key for dub_video.ogv based on trimmed video file identity."""
    trimmed = store.trimmed_video_path(project.id)
    if not trimmed.exists():
        return None
    stat = trimmed.stat()
    payload = (
        f"ogv-v1:{project.trim.start_sec}:{project.trim.end_sec}:{stat.st_size}:{stat.st_mtime_ns}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def compute_composite_backing_key(project: Project, store: ProjectStore) -> str | None:
    """Compute cache key for the composited backing track WAV (stems + clip intervals)."""
    backing = store.backing_stem_path(project.id)
    original = store.original_audio_path(project.id)
    has_backing = backing.exists()
    has_orig = original.exists() and project.source.kind != "imported_pack"
    if not has_backing and not has_orig:
        return None

    parts: list[str] = [f"comp-v2:{project.source.kind}:{project.processing.separator_model}"]
    if has_backing:
        st = backing.stat()
        parts.append(f"b:{st.st_size}:{st.st_mtime_ns}")
    if has_orig:
        st = original.stat()
        parts.append(f"o:{st.st_size}:{st.st_mtime_ns}")
    spans = sorted((round(c.start_sec, 3), round(c.end_sec, 3)) for c in project.clips)
    parts.append(f"clips:{spans}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]


def compute_backing_cache_key(project: Project, store: ProjectStore) -> str | None:
    """Compute stable cache key for encoded _backing_track.{mp3|wav|ogg}."""
    comp_key = compute_composite_backing_key(project, store)
    if comp_key is None:
        return None
    fmt = project.pack_info.backing_format
    payload = f"backing-v2:{fmt}:{comp_key}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def ensure_composite_backing_wav(project: Project, store: ProjectStore) -> tuple[Path | None, bool]:
    """Build or reuse the composited backing WAV (AI stem + restored non-clip SFX, or ducked)."""
    comp_path = store.cached_composite_backing_wav_path(project.id)
    comp_key = compute_composite_backing_key(project, store)
    if comp_key is None:
        return None, False

    if comp_path.exists() and project.export_cache.composite_backing_key == comp_key:
        return comp_path, True

    backing_wav = store.backing_stem_path(project.id)
    original_wav = store.original_audio_path(project.id)
    use_orig = (
        original_wav if (original_wav.exists() and project.source.kind != "imported_pack") else None
    )
    use_back = backing_wav if backing_wav.exists() else None
    intervals = [(c.start_sec, c.end_sec) for c in project.clips]

    build_composite_backing_wav(
        original_audio_path=use_orig,
        backing_stem_path=use_back,
        clip_intervals=intervals,
        output_path=comp_path,
        crossfade_ms=50.0,
    )
    project.export_cache.composite_backing_key = comp_key
    store.save(project)
    return comp_path, False


def resolve_clip_audio_source(
    project: Project,
    clip: ClipSegment,
    store: ProjectStore,
) -> tuple[Path, bool]:
    """Return (source_audio_path, is_standalone_imported_clip)."""
    if clip.audio_source == "imported_clip" and clip.imported_wav_filename:
        imported = store.imported_clips_dir(project.id) / clip.imported_wav_filename
        if imported.exists():
            return imported, True

    vocals = store.vocals_stem_path(project.id)
    original = store.original_audio_path(project.id)

    if clip.audio_source == "original" and original.exists():
        return original, False
    if vocals.exists():
        return vocals, False
    if original.exists():
        return original, False

    if clip.imported_wav_filename:
        imported = store.imported_clips_dir(project.id) / clip.imported_wav_filename
        if imported.exists():
            return imported, True

    raise PackValidationError(
        f"No audio source available to slice clip '{clip.id}'. Run AI processing first."
    )


def slice_clip_audio(
    project: Project,
    clip: ClipSegment,
    store: ProjectStore,
    output_path: Path,
) -> Path:
    """Slice and peak-normalize a single clip's WAV from its configured audio source."""
    source_path, is_standalone = resolve_clip_audio_source(project, clip, store)
    if is_standalone:
        # Standalone imported clips start at 0.0 internally; trim to clip duration
        return slice_and_peak_normalize_wav(
            audio_path=source_path,
            output_path=output_path,
            start_sec=0.0,
            end_sec=clip.duration,
        )
    return slice_and_peak_normalize_wav(
        audio_path=source_path,
        output_path=output_path,
        start_sec=clip.start_sec,
        end_sec=clip.end_sec,
    )


def audit_project(project: Project, store: ProjectStore) -> AuditReport:
    """Validate project against Choicer Voicer v0.5+ hard limits and soft recommendations."""
    issues: list[AuditIssue] = []
    trimmed = store.trimmed_video_path(project.id)
    cached_ogv = store.cached_ogv_path(project.id)

    if not trimmed.exists() and not cached_ogv.exists():
        issues.append(
            AuditIssue(
                severity="error",
                code="missing_video",
                message="Trimmed scene video is missing. Complete Step 1 & Step 2 first.",
            )
        )

    if not project.clips:
        issues.append(
            AuditIssue(
                severity="error",
                code="no_clips",
                message=(
                    "Pack has no voice clips. Add or transcribe at least one line before exporting."
                ),
            )
        )

    sorted_clips = sorted(project.clips, key=lambda c: (c.start_sec, c.end_sec))
    char_map = {char.id: char.name for char in project.characters}

    for idx, clip in enumerate(sorted_clips, start=1):
        dur = clip.duration
        if dur <= 0.0:
            issues.append(
                AuditIssue(
                    severity="error",
                    code="invalid_duration",
                    message=f"Clip #{idx} has non-positive duration ({dur:.2f}s).",
                    clip_id=clip.id,
                    clip_index=idx,
                )
            )
        elif dur > HARD_MAX_CLIP_DURATION_SEC:
            issues.append(
                AuditIssue(
                    severity="error",
                    code="exceeds_hard_limit",
                    message=(
                        f"Clip #{idx} is {dur:.1f}s long, exceeding the 60s hard engine limit. "
                        "Split it in Step 3 before exporting."
                    ),
                    clip_id=clip.id,
                    clip_index=idx,
                )
            )
        elif dur > SOFT_MAX_CLIP_DURATION_SEC:
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="exceeds_soft_limit",
                    message=(
                        f"Clip #{idx} is {dur:.1f}s (recommended under 6s for comfortable dubbing)."
                    ),
                    clip_id=clip.id,
                    clip_index=idx,
                )
            )

        if not clip.caption.strip():
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="empty_caption",
                    message=f"Clip #{idx} has an empty caption.",
                    clip_id=clip.id,
                    clip_index=idx,
                )
            )

        if not clip.character_id or clip.character_id not in char_map:
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="unassigned_character",
                    message=f"Clip #{idx} has no character role assigned.",
                    clip_id=clip.id,
                    clip_index=idx,
                )
            )

        if idx > 1:
            prev = sorted_clips[idx - 2]
            if clip.start_sec < prev.end_sec - 0.02:
                issues.append(
                    AuditIssue(
                        severity="warning",
                        code="overlapping_clips",
                        message=(
                            f"Clip #{idx} ({clip.start_sec:.2f}s) overlaps with "
                            f"Clip #{idx - 1} (ends {prev.end_sec:.2f}s)."
                        ),
                        clip_id=clip.id,
                        clip_index=idx,
                    )
                )

    ogv_key = compute_ogv_cache_key(project, store)
    ogv_cached = cached_ogv.exists() and (
        (ogv_key is not None and project.export_cache.ogv_cache_key == ogv_key)
        or (
            project.source.kind == "imported_pack"
            and project.export_cache.ogv_cache_key == "imported"
        )
    )

    backing_fmt = project.pack_info.backing_format
    backing_key = compute_backing_cache_key(project, store)
    cached_backing = store.cached_backing_path(project.id, backing_fmt)
    backing_cached = cached_backing.exists() and (
        (
            backing_key is not None
            and project.export_cache.backing_cache_key == backing_key
            and project.export_cache.backing_cache_format == backing_fmt
        )
        or (
            project.source.kind == "imported_pack"
            and project.export_cache.backing_cache_key == "imported"
            and project.export_cache.backing_cache_format == backing_fmt
        )
    )

    error_count = sum(1 for item in issues if item.severity == "error")
    warning_count = sum(1 for item in issues if item.severity == "warning")

    return AuditReport(
        can_export=error_count == 0,
        clip_count=len(sorted_clips),
        total_duration=round(project.scene_duration or 0.0, 3),
        error_count=error_count,
        warning_count=warning_count,
        ogv_cached=ogv_cached,
        backing_cached=backing_cached,
        issues=issues,
    )


def _ensure_cached_ogv(project: Project, store: ProjectStore) -> tuple[Path, bool]:
    cached_ogv = store.cached_ogv_path(project.id)
    ogv_key = compute_ogv_cache_key(project, store)

    if cached_ogv.exists() and (
        (ogv_key is not None and project.export_cache.ogv_cache_key == ogv_key)
        or (
            project.source.kind == "imported_pack"
            and project.export_cache.ogv_cache_key == "imported"
        )
    ):
        return cached_ogv, True

    trimmed = store.trimmed_video_path(project.id)
    if not trimmed.exists():
        raise PackValidationError("Trimmed scene video is missing; cannot build dub_video.ogv.")

    transcode_ogv_720p(trimmed, cached_ogv)
    project.export_cache.ogv_cache_key = ogv_key or "generated"
    return cached_ogv, False


def _ensure_cached_backing(project: Project, store: ProjectStore) -> tuple[Path | None, bool]:
    fmt = project.pack_info.backing_format
    cached_backing = store.cached_backing_path(project.id, fmt)
    backing_key = compute_backing_cache_key(project, store)

    if cached_backing.exists() and (
        (
            backing_key is not None
            and project.export_cache.backing_cache_key == backing_key
            and project.export_cache.backing_cache_format == fmt
        )
        or (
            project.source.kind == "imported_pack"
            and project.export_cache.backing_cache_key == "imported"
            and project.export_cache.backing_cache_format == fmt
        )
    ):
        return cached_backing, True

    comp_wav, _ = ensure_composite_backing_wav(project, store)
    if comp_wav is None or not comp_wav.exists():
        return None, False

    transcode_backing_audio(comp_wav, cached_backing, fmt=fmt)
    project.export_cache.backing_cache_key = backing_key or "generated"
    project.export_cache.backing_cache_format = fmt
    return cached_backing, False


def build_pack_directory(
    project: Project,
    store: ProjectStore,
    output_pack_dir: Path,
) -> ExportResult:
    """Assemble a complete Choicer Voicer v0.5+ dub pack inside output_pack_dir."""
    report = audit_project(project, store)
    if not report.can_export:
        errors = "; ".join(issue.message for issue in report.issues if issue.severity == "error")
        raise PackValidationError(f"Pack failed validation: {errors}")

    output_pack_dir.mkdir(parents=True, exist_ok=True)

    # 1. Video (dub_video.ogv) with caching
    cached_ogv, reused_ogv = _ensure_cached_ogv(project, store)
    shutil.copy2(cached_ogv, output_pack_dir / "dub_video.ogv")

    # 2. Backing track (_backing_track.{mp3|wav|ogg}) with caching (AI composite or ducked fallback)
    cached_backing, reused_backing = _ensure_cached_backing(project, store)
    if cached_backing is not None and cached_backing.exists():
        shutil.copy2(cached_backing, output_pack_dir / cached_backing.name)

    # 3. Pack icon (_icon.png)
    icon_filename: str | None = None
    custom_icon = store.custom_icon_path(project.id)
    trimmed_video = store.trimmed_video_path(project.id)
    if project.pack_info.has_custom_icon and custom_icon.exists():
        shutil.copy2(custom_icon, output_pack_dir / "_icon.png")
        icon_filename = "_icon.png"
    elif trimmed_video.exists():
        icon_ts = (
            project.pack_info.icon_timestamp_sec
            if project.pack_info.icon_timestamp_sec is not None
            else min(1.0, (project.scene_duration or 1.0) / 2.0)
        )
        capture_icon_png(trimmed_video, output_pack_dir / "_icon.png", timestamp_sec=icon_ts)
        icon_filename = "_icon.png"

    # 4. Pack metadata (_pack_info.ini)
    pack_ini_text = render_pack_info_ini(project.pack_info, icon_filename=icon_filename)
    (output_pack_dir / "_pack_info.ini").write_text(pack_ini_text, encoding="utf-8")

    # 5. Numbered voice clips (.wav, .ini, midpoint .jpg)
    sorted_clips = sorted(project.clips, key=lambda c: (c.start_sec, c.end_sec))
    char_map = {char.id: char.name for char in project.characters}
    used_names: set[str] = set()

    for idx, clip in enumerate(sorted_clips, start=1):
        basename = build_clip_basename(idx, len(sorted_clips), clip.caption, used_names)
        wav_path = output_pack_dir / f"{basename}.wav"
        slice_clip_audio(project, clip, store, wav_path)

        jpg_name: str | None = None
        if trimmed_video.exists():
            jpg_name = f"{basename}.jpg"
            midpoint = clip.start_sec + (clip.duration / 2.0)
            capture_frame_jpg(trimmed_video, output_pack_dir / jpg_name, timestamp_sec=midpoint)

        character_name = char_map.get(clip.character_id) if clip.character_id else None
        ini_text = render_clip_ini(
            caption=clip.caption,
            start_sec=clip.start_sec,
            character_name=character_name,
            image_filename=jpg_name,
            dub_only=clip.dub_only,
        )
        (output_pack_dir / f"{basename}.ini").write_text(ini_text, encoding="utf-8")

    project.export_cache.last_exported_at = utc_now_iso()
    store.save(project)

    return ExportResult(
        export_path=output_pack_dir,
        pack_folder_name=output_pack_dir.name,
        clip_count=len(sorted_clips),
        reused_ogv_cache=reused_ogv,
        reused_backing_cache=reused_backing,
    )


def export_pack_to_folder(
    project: Project,
    store: ProjectStore,
    target_dir: Path,
    folder_name: str | None = None,
    overwrite: bool = True,
) -> ExportResult:
    """Export a complete pack folder directly into target_dir (e.g., packs_voice/)."""
    pack_slug = sanitize_slug(folder_name or project.pack_info.name, fallback="DubPack", max_len=60)
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_dir = target_dir / pack_slug

    if dest_dir.exists():
        if not overwrite:
            raise PackValidationError(
                f"Destination folder '{dest_dir}' already exists and overwrite is disabled."
            )
        shutil.rmtree(dest_dir)

    result = build_pack_directory(project, store, dest_dir)
    project.export_cache.last_export_path = str(dest_dir)
    store.save(project)
    return result


def export_pack_to_zip(
    project: Project, store: ProjectStore, zip_output_path: Path
) -> ExportResult:
    """Build pack folder and bundle it as a ZIP archive containing <PackSlug>/..."""
    pack_slug = sanitize_slug(project.pack_info.name, fallback="DubPack", max_len=60)
    zip_output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="dubpack_zip_") as tmp_dir_str:
        stage_dir = Path(tmp_dir_str) / pack_slug
        result = build_pack_directory(project, store, stage_dir)
        with zipfile.ZipFile(zip_output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(stage_dir.rglob("*")):
                if file_path.is_file():
                    arcname = Path(pack_slug) / file_path.relative_to(stage_dir)
                    zf.write(file_path, arcname=arcname.as_posix())

    return ExportResult(
        export_path=zip_output_path,
        pack_folder_name=pack_slug,
        clip_count=result.clip_count,
        reused_ogv_cache=result.reused_ogv_cache,
        reused_backing_cache=result.reused_backing_cache,
    )
