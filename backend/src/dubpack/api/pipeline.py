"""Step 2 pipeline execution, SSE live progress stream, and targeted per-clip fixes."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from dubpack.api.deps import get_jobs, get_settings, get_store
from dubpack.config import AppSettings, load_runtime_preferences
from dubpack.jobs import JobManager
from dubpack.models import (
    ProcessProjectRequest,
    Project,
    RetranscribeClipRequest,
    RetranscribeClipResponse,
    SnapSilenceRequest,
    SnapSilenceResponse,
)
from dubpack.pipeline.exporter import resolve_clip_audio_source, slice_clip_audio
from dubpack.pipeline.ffmpeg import capture_frame_jpg, snap_clip_silence
from dubpack.pipeline.runner import run_processing_pipeline
from dubpack.pipeline.transcribe import retranscribe_single_clip
from dubpack.store import ProjectStore

router = APIRouter(prefix="/api/projects/{project_id}", tags=["pipeline"])


@router.post("/process", response_model=Project)
def start_processing(
    project_id: str,
    payload: ProcessProjectRequest,
    store: ProjectStore = Depends(get_store),
    settings: AppSettings = Depends(get_settings),
    jobs: JobManager = Depends(get_jobs),
) -> Project:
    """Start Step 2 AI processing in the background and stream updates over SSE."""
    project = store.load(project_id)
    if jobs.is_running(project.id):
        raise HTTPException(
            status_code=409, detail="Processing is already running for this project."
        )

    project.processing = payload.processing
    if payload.trim is not None:
        project.trim = payload.trim
    project.status = "processing"
    project.error_message = None
    store.save(project)

    jobs.submit(
        project.id,
        lambda emit: run_processing_pipeline(
            project_id=project.id,
            store=store,
            settings=settings,
            emit=emit,
            processing_override=payload.processing,
            trim_override=payload.trim,
        ),
    )
    return project


@router.get("/events")
async def stream_progress_events(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    jobs: JobManager = Depends(get_jobs),
) -> StreamingResponse:
    """Stream real-time Server-Sent Events (SSE) for a project's AI processing job."""
    store.load(project_id)

    async def _event_generator():
        async for event in jobs.subscribe(project_id):
            yield f"data: {event.model_dump_json()}\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/clips/{clip_id}/retranscribe", response_model=RetranscribeClipResponse)
def retranscribe_clip(
    project_id: str,
    clip_id: str,
    payload: RetranscribeClipRequest,
    store: ProjectStore = Depends(get_store),
    settings: AppSettings = Depends(get_settings),
) -> RetranscribeClipResponse:
    """Re-run WhisperX on a single clip slice to refresh/fix its caption."""
    project = store.load(project_id)
    clip = next((c for c in project.clips if c.id == clip_id), None)
    if clip is None:
        raise HTTPException(status_code=404, detail=f"Clip '{clip_id}' not found.")

    prefs = load_runtime_preferences(settings)
    whisper_model = payload.whisper_model or (
        project.processing.whisper_model
        if project.processing.whisper_model != "auto"
        else prefs.whisper_model
    )
    language = payload.language or project.processing.language

    with tempfile.TemporaryDirectory(prefix="dubpack_clip_") as tmp_dir_str:
        clip_wav = Path(tmp_dir_str) / f"{clip.id}.wav"
        slice_clip_audio(project, clip, store, clip_wav)
        new_caption = retranscribe_single_clip(
            clip_wav,
            preferred_device=prefs.device,
            whisper_model=whisper_model,
            language=language,
            settings=settings,
        )

    clip.caption = new_caption or clip.caption
    store.save(project)
    return RetranscribeClipResponse(clip=clip, caption=clip.caption)


@router.post("/clips/{clip_id}/snap-silence", response_model=SnapSilenceResponse)
def snap_clip_to_speech(
    project_id: str,
    clip_id: str,
    payload: SnapSilenceRequest,
    store: ProjectStore = Depends(get_store),
) -> SnapSilenceResponse:
    """Auto-tighten leading and trailing silence on a selected clip."""
    project = store.load(project_id)
    clip = next((c for c in project.clips if c.id == clip_id), None)
    if clip is None:
        raise HTTPException(status_code=404, detail=f"Clip '{clip_id}' not found.")

    source_path, is_standalone = resolve_clip_audio_source(project, clip, store)
    old_start, old_end = clip.start_sec, clip.end_sec

    if is_standalone:
        new_rel_start, new_rel_end = snap_clip_silence(
            audio_path=source_path,
            start_sec=0.0,
            end_sec=clip.duration,
            noise_db=payload.noise_db,
            pad_ms=payload.pad_ms,
        )
        new_start = round(old_start + new_rel_start, 3)
        new_end = round(old_start + new_rel_end, 3)
    else:
        new_start, new_end = snap_clip_silence(
            audio_path=source_path,
            start_sec=old_start,
            end_sec=old_end,
            noise_db=payload.noise_db,
            pad_ms=payload.pad_ms,
        )

    clip.start_sec = new_start
    clip.end_sec = new_end

    # Refresh midpoint frame if trimmed video exists
    trimmed = store.trimmed_video_path(project.id)
    if trimmed.exists():
        thumb_name = f"{clip.id}.jpg"
        capture_frame_jpg(
            trimmed,
            store.frames_dir(project.id) / thumb_name,
            timestamp_sec=clip.start_sec + clip.duration / 2.0,
        )
        clip.thumbnail_filename = thumb_name

    store.save(project)
    return SnapSilenceResponse(
        clip=clip,
        trimmed_start_ms=round((new_start - old_start) * 1000.0, 1),
        trimmed_end_ms=round((old_end - new_end) * 1000.0, 1),
    )
