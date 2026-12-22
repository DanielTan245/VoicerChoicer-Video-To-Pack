"""Project CRUD, video upload, editor persistence, media streaming, and pack import endpoints."""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from dubpack.api.deps import get_store
from dubpack.models import (
    CHARACTER_PALETTE,
    Character,
    CreateProjectRequest,
    ImportFolderRequest,
    MediaSource,
    PackInfo,
    Project,
    ProjectSummary,
    TrimRange,
    UpdateEditorStateRequest,
    UpdatePackInfoRequest,
    UpdateTrimRequest,
)
from dubpack.pipeline.exporter import ensure_composite_backing_wav, slice_clip_audio
from dubpack.pipeline.ffmpeg import (
    capture_frame_jpg,
    capture_icon_png,
    extract_audio_wav,
    probe_media,
    trim_video,
)
from dubpack.pipeline.importer import import_pack_from_folder, import_pack_from_zip
from dubpack.store import ProjectStore

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=list[ProjectSummary])
def list_projects(store: ProjectStore = Depends(get_store)) -> list[ProjectSummary]:
    return store.list_summaries()


@router.post("", response_model=Project)
def create_project(
    payload: CreateProjectRequest | None = None,
    store: ProjectStore = Depends(get_store),
) -> Project:
    name = (
        payload.name.strip()
        if payload and payload.name and payload.name.strip()
        else "Untitled Dub Pack"
    )
    project = Project(pack_info=PackInfo(name=name))
    return store.create(project)


@router.post("/import-pack-zip", response_model=Project)
async def import_pack_zip(
    file: UploadFile = File(...),
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Import an exported Choicer Voicer v0.5+ pack ZIP back into an editable workspace."""
    with tempfile.TemporaryDirectory(prefix="dubpack_upload_zip_") as tmp_dir_str:
        zip_path = Path(tmp_dir_str) / (file.filename or "pack.zip")
        with zip_path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        return import_pack_from_zip(zip_path, store)


@router.post("/import-pack-folder", response_model=Project)
def import_pack_folder(
    payload: ImportFolderRequest,
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Import an existing local Choicer Voicer v0.5+ pack folder (e.g. from packs_voice)."""
    folder = Path(payload.folder_path).expanduser().resolve()
    return import_pack_from_folder(folder, store)


@router.get("/{project_id}", response_model=Project)
def get_project(project_id: str, store: ProjectStore = Depends(get_store)) -> Project:
    return store.load(project_id)


@router.delete("/{project_id}")
def delete_project(project_id: str, store: ProjectStore = Depends(get_store)) -> dict[str, str]:
    store.delete(project_id)
    return {"status": "deleted", "project_id": project_id}


@router.post("/{project_id}/upload", response_model=Project)
async def upload_local_video(
    project_id: str,
    file: UploadFile = File(...),
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Upload a local video file to the project workspace and probe its metadata."""
    project = store.load(project_id)
    proj_dir = store.project_dir(project.id)
    for existing in proj_dir.glob("raw_source.*"):
        existing.unlink(missing_ok=True)

    original_name = file.filename or "video.mp4"
    ext = Path(original_name).suffix.lower() or ".mp4"
    dest_path = proj_dir / f"raw_source{ext}"
    with dest_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    media_info = probe_media(dest_path)
    project.source = MediaSource(
        kind="local",
        original_filename=original_name,
        media_info=media_info,
    )
    project.trim = TrimRange(
        start_sec=0.0, end_sec=media_info.duration if media_info.duration > 0 else None
    )
    if project.pack_info.name == "Untitled Dub Pack":
        stem_title = Path(original_name).stem.replace("_", " ").replace("-", " ").strip()
        if stem_title:
            project.pack_info.name = stem_title[:100]

    project.status = "ingested"
    project.error_message = None
    project.export_cache.ogv_cache_key = None
    project.export_cache.backing_cache_key = None
    project.export_cache.composite_backing_key = None
    store.save(project)
    return project


@router.put("/{project_id}/trim", response_model=Project)
def update_trim(
    project_id: str,
    payload: UpdateTrimRequest,
    store: ProjectStore = Depends(get_store),
) -> Project:
    project = store.load(project_id)
    project.trim = TrimRange(start_sec=payload.start_sec, end_sec=payload.end_sec)
    project.export_cache.ogv_cache_key = None
    return store.save(project)


@router.post("/{project_id}/prepare-manual", response_model=Project)
def prepare_manual_workspace(
    project_id: str,
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Trim video and extract WAV audio without running ML, ready for manual Step 3 editing."""
    project = store.load(project_id)
    raw_video = store.raw_video_path(project.id)
    trimmed_video = store.trimmed_video_path(project.id)

    if raw_video is None or not raw_video.exists():
        raise HTTPException(status_code=400, detail="No uploaded or downloaded video found.")

    trim_video(
        input_path=raw_video,
        output_path=trimmed_video,
        start_sec=project.trim.start_sec,
        end_sec=project.trim.end_sec,
    )
    scene_info = probe_media(trimmed_video)
    extract_audio_wav(trimmed_video, store.original_audio_path(project.id))

    project.scene_duration = scene_info.duration
    project.has_trimmed_video = True
    project.has_original_audio = True
    project.has_vocals_stem = False
    project.has_backing_stem = False
    project.processing.separate_vocals = False
    project.export_cache.ogv_cache_key = None
    project.export_cache.backing_cache_key = None
    project.export_cache.composite_backing_key = None
    if not project.characters:
        project.characters = [Character(name="Speaker 1", color=CHARACTER_PALETTE[0])]
    project.status = "ready"
    project.error_message = None
    return store.save(project)


@router.put("/{project_id}/editor", response_model=Project)
def update_editor_state(
    project_id: str,
    payload: UpdateEditorStateRequest,
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Persist edited characters and clips from Step 3, refreshing thumbnails for modified clips."""
    project = store.load(project_id)
    old_by_id = {clip.id: clip for clip in project.clips}
    trimmed_video = store.trimmed_video_path(project.id)
    frames_dir = store.frames_dir(project.id)

    sorted_clips = sorted(payload.clips, key=lambda c: (c.start_sec, c.end_sec))
    for clip in sorted_clips:
        if clip.raw_start_sec is None:
            clip.raw_start_sec = clip.start_sec
        if clip.raw_end_sec is None:
            clip.raw_end_sec = clip.end_sec
        prev = old_by_id.get(clip.id)
        bounds_changed = (
            prev is None
            or abs(prev.start_sec - clip.start_sec) > 0.05
            or abs(prev.end_sec - clip.end_sec) > 0.05
        )
        thumb_name = f"{clip.id}.jpg"
        thumb_path = frames_dir / thumb_name
        if trimmed_video.exists() and (bounds_changed or not thumb_path.exists()):
            midpoint = clip.start_sec + (clip.duration / 2.0)
            capture_frame_jpg(trimmed_video, thumb_path, timestamp_sec=midpoint)
            clip.thumbnail_filename = thumb_name
        elif thumb_path.exists():
            clip.thumbnail_filename = thumb_name

    project.characters = payload.characters
    project.clips = sorted_clips
    if payload.clip_buffer_ms is not None:
        project.processing.clip_buffer_ms = payload.clip_buffer_ms
    return store.save(project)


@router.put("/{project_id}/pack-info", response_model=Project)
def update_pack_info(
    project_id: str,
    payload: UpdatePackInfoRequest,
    store: ProjectStore = Depends(get_store),
) -> Project:
    project = store.load(project_id)
    project.pack_info.name = payload.name
    project.pack_info.subtitle = payload.subtitle
    project.pack_info.authors = payload.authors
    project.pack_info.description = payload.description
    if payload.backing_format is not None:
        project.pack_info.backing_format = payload.backing_format
    if payload.icon_timestamp_sec is not None:
        project.pack_info.icon_timestamp_sec = payload.icon_timestamp_sec
        project.pack_info.has_custom_icon = False
    return store.save(project)


@router.post("/{project_id}/icon", response_model=Project)
async def upload_custom_icon(
    project_id: str,
    file: UploadFile = File(...),
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Upload a custom _icon.png image for the pack."""
    project = store.load(project_id)
    dest = store.custom_icon_path(project.id)
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    project.pack_info.has_custom_icon = True
    return store.save(project)


@router.get("/{project_id}/media/{kind}")
def get_project_media(
    project_id: str,
    kind: Literal[
        "raw_video",
        "trimmed_video",
        "original_audio",
        "vocals",
        "backing",
        "composite_backing",
        "icon",
    ],
    ts: float | None = None,
    store: ProjectStore = Depends(get_store),
) -> FileResponse:
    """Serve project video, audio stems, composite backing track, or pack icon."""
    project = store.load(project_id)

    if kind == "raw_video":
        path = store.raw_video_path(project.id)
        if path is None or not path.exists():
            raise HTTPException(status_code=404, detail="Raw video not found.")
        return FileResponse(path)

    if kind == "trimmed_video":
        path = store.trimmed_video_path(project.id)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Trimmed video not found.")
        return FileResponse(path, media_type="video/mp4")

    if kind == "original_audio":
        path = store.original_audio_path(project.id)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Original audio not found.")
        return FileResponse(path, media_type="audio/wav")

    if kind == "vocals":
        path = store.vocals_stem_path(project.id)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Vocals stem not found.")
        return FileResponse(path, media_type="audio/wav")

    if kind == "backing":
        path = store.backing_stem_path(project.id)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Backing stem not found.")
        return FileResponse(path, media_type="audio/wav")

    if kind == "composite_backing":
        comp_path, _ = ensure_composite_backing_wav(project, store)
        if comp_path is None or not comp_path.exists():
            raise HTTPException(status_code=404, detail="Composite backing audio not available.")
        return FileResponse(comp_path, media_type="audio/wav")

    # kind == "icon"
    custom_icon = store.custom_icon_path(project.id)
    if project.pack_info.has_custom_icon and custom_icon.exists() and ts is None:
        return FileResponse(custom_icon, media_type="image/png")

    trimmed = store.trimmed_video_path(project.id)
    if not trimmed.exists():
        raise HTTPException(status_code=404, detail="No icon or video frame available.")
    icon_ts = (
        ts
        if ts is not None
        else (
            project.pack_info.icon_timestamp_sec
            if project.pack_info.icon_timestamp_sec is not None
            else min(1.0, (project.scene_duration or 1.0) / 2.0)
        )
    )
    preview_icon = store.cache_dir(project.id) / f"icon_{icon_ts:.2f}.png"
    if not preview_icon.exists():
        capture_icon_png(trimmed, preview_icon, timestamp_sec=icon_ts)
    return FileResponse(preview_icon, media_type="image/png")


@router.get("/{project_id}/frames/{filename}")
def get_clip_frame(
    project_id: str,
    filename: str,
    store: ProjectStore = Depends(get_store),
) -> FileResponse:
    """Serve a clip midpoint thumbnail JPEG."""
    store.load(project_id)
    safe_name = Path(filename).name
    frame_path = store.frames_dir(project_id) / safe_name
    if not frame_path.exists():
        raise HTTPException(status_code=404, detail="Frame thumbnail not found.")
    return FileResponse(frame_path, media_type="image/jpeg")


@router.get("/{project_id}/clips/{clip_id}/audio")
def get_clip_preview_audio(
    project_id: str,
    clip_id: str,
    store: ProjectStore = Depends(get_store),
) -> FileResponse:
    """Return the exact peak-normalized WAV slice for Step 4 DubPreviewPlayer."""
    project = store.load(project_id)
    clip = next((c for c in project.clips if c.id == clip_id), None)
    if clip is None:
        raise HTTPException(status_code=404, detail=f"Clip '{clip_id}' not found.")

    cache_token = hashlib.sha1(
        f"{clip.id}:{clip.start_sec:.3f}:{clip.end_sec:.3f}:{clip.audio_source}".encode()
    ).hexdigest()[:12]
    preview_wav = store.preview_clips_dir(project.id) / f"{clip.id}_{cache_token}.wav"
    if not preview_wav.exists():
        slice_clip_audio(project, clip, store, preview_wav)
    return FileResponse(preview_wav, media_type="audio/wav")
