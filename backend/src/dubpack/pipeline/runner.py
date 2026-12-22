"""Orchestrates Step 2: Pre-trim -> Audio extraction -> Vocal separation -> WhisperX -> Frames."""

from __future__ import annotations

from collections.abc import Callable

from dubpack.config import AppSettings, load_runtime_preferences
from dubpack.exceptions import DubPackError
from dubpack.models import (
    CHARACTER_PALETTE,
    Character,
    ClipSegment,
    JobProgressEvent,
    ProcessingConfig,
    Project,
    TrimRange,
)
from dubpack.pipeline.buffer import apply_clip_buffer
from dubpack.pipeline.ffmpeg import (
    capture_frame_jpg,
    extract_audio_wav,
    probe_media,
    trim_video,
)
from dubpack.pipeline.separator import separate_vocals_and_backing
from dubpack.pipeline.transcribe import transcribe_and_diarize
from dubpack.store import ProjectStore


def run_processing_pipeline(
    project_id: str,
    store: ProjectStore,
    settings: AppSettings,
    emit: Callable[[JobProgressEvent], None],
    processing_override: ProcessingConfig | None = None,
    trim_override: TrimRange | None = None,
) -> Project:
    """Execute the full trim-first media + ML pipeline for a project."""
    project = store.load(project_id)
    if processing_override is not None:
        project.processing = processing_override
    if trim_override is not None:
        project.trim = trim_override

    project.status = "processing"
    project.error_message = None
    store.save(project)

    prefs = load_runtime_preferences(settings)
    raw_video = store.raw_video_path(project.id)
    trimmed_video = store.trimmed_video_path(project.id)

    try:
        # 1. Always trim to user-selected start/end BEFORE heavy ML or OGV work
        if raw_video is not None and raw_video.exists():
            emit(
                JobProgressEvent(
                    project_id=project.id,
                    stage="trimming",
                    progress=0.10,
                    message="Trimming video to selected scene range...",
                )
            )
            trim_video(
                input_path=raw_video,
                output_path=trimmed_video,
                start_sec=project.trim.start_sec,
                end_sec=project.trim.end_sec,
            )
            # Invalidate cached OGV since trimmed scene changed
            project.export_cache.ogv_cache_key = None
        elif not trimmed_video.exists():
            raise DubPackError(
                "No source video found for this project. Upload or fetch a video first."
            )

        scene_info = probe_media(trimmed_video)
        project.scene_duration = scene_info.duration
        project.has_trimmed_video = True
        store.save(project)

        # 2. Extract PCM WAV from trimmed scene
        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="extracting_audio",
                progress=0.22,
                message="Extracting lossless WAV audio from trimmed scene...",
            )
        )
        original_audio = store.original_audio_path(project.id)
        extract_audio_wav(trimmed_video, original_audio)
        project.has_original_audio = True
        store.save(project)

        # 3. Optional vocal / backing separation
        transcription_audio = original_audio
        default_clip_source: str = "original"
        if project.processing.separate_vocals:
            emit(
                JobProgressEvent(
                    project_id=project.id,
                    stage="separating_vocals",
                    progress=0.40,
                    message=(
                        "Separating vocals and backing track "
                        f"({project.processing.separator_model})..."
                    ),
                )
            )
            vocals_path, backing_path = separate_vocals_and_backing(
                input_audio_path=original_audio,
                vocals_output_path=store.vocals_stem_path(project.id),
                backing_output_path=store.backing_stem_path(project.id),
                model_filename=project.processing.separator_model or prefs.separator_model,
                model_cache_dir=settings.models_cache_dir,
                settings=settings,
            )
            project.has_vocals_stem = vocals_path.exists()
            project.has_backing_stem = backing_path.exists()
            project.export_cache.backing_cache_key = None
            project.export_cache.composite_backing_key = None
            transcription_audio = vocals_path
            default_clip_source = "vocals"
            store.save(project)
        else:
            # Remove stale stems if user disabled separation
            store.vocals_stem_path(project.id).unlink(missing_ok=True)
            store.backing_stem_path(project.id).unlink(missing_ok=True)
            for fmt in ("mp3", "wav", "ogg"):
                store.cached_backing_path(project.id, fmt).unlink(missing_ok=True)
            store.cached_composite_backing_wav_path(project.id).unlink(missing_ok=True)
            project.has_vocals_stem = False
            project.has_backing_stem = False
            project.export_cache.backing_cache_key = None
            project.export_cache.composite_backing_key = None
            store.save(project)

        # 4. WhisperX transcription + forced alignment + optional pyannote diarization
        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="transcribing",
                progress=0.62,
                message="Transcribing dialogue with WhisperX...",
            )
        )
        whisper_model = (
            project.processing.whisper_model
            if project.processing.whisper_model and project.processing.whisper_model != "auto"
            else prefs.whisper_model
        )
        result = transcribe_and_diarize(
            transcription_audio,
            preferred_device=prefs.device,
            whisper_model=whisper_model,
            language=project.processing.language,
            enable_diarization=project.processing.enable_diarization,
            hf_token=prefs.hf_token,
            min_speakers=project.processing.min_speakers,
            max_speakers=project.processing.max_speakers,
            settings=settings,
        )

        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="aligning_diarizing",
                progress=0.80,
                message=(
                    f"Aligned {len(result.segments)} line(s) "
                    + (
                        "with speaker diarization."
                        if result.diarization_used
                        else "(single speaker fallback)."
                    )
                ),
            )
        )

        # Build Characters & ClipSegments (keep WhisperX segments as-is without auto-splitting)
        speaker_to_char: dict[str, Character] = {}
        raw_clips: list[ClipSegment] = []
        frames_dir = store.frames_dir(project.id)

        if not result.diarization_used:
            default_char = Character(name="Speaker 1", color=CHARACTER_PALETTE[0])
            speaker_to_char["SPEAKER_00"] = default_char

        for seg in result.segments:
            speaker_key = seg.speaker or "SPEAKER_00"
            if speaker_key not in speaker_to_char:
                idx = len(speaker_to_char)
                label = f"Speaker {idx + 1}"
                color = CHARACTER_PALETTE[idx % len(CHARACTER_PALETTE)]
                speaker_to_char[speaker_key] = Character(name=label, color=color)

            char = speaker_to_char[speaker_key]
            end_clamped = (
                min(seg.end_sec, project.scene_duration)
                if project.scene_duration and project.scene_duration > 0
                else seg.end_sec
            )
            if end_clamped <= seg.start_sec:
                continue

            raw_clips.append(
                ClipSegment(
                    start_sec=seg.start_sec,
                    end_sec=round(end_clamped, 3),
                    raw_start_sec=seg.start_sec,
                    raw_end_sec=round(end_clamped, 3),
                    caption=seg.text,
                    character_id=char.id,
                    audio_source="vocals" if default_clip_source == "vocals" else "original",
                )
            )

        # Apply optional symmetric clip edge buffer (±clip_buffer_ms, midpoint-clamped)
        clips = apply_clip_buffer(
            raw_clips,
            buffer_ms=project.processing.clip_buffer_ms,
            scene_duration=project.scene_duration,
        )

        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="extracting_frames",
                progress=0.90,
                message="Capturing preview frames for each detected line...",
            )
        )

        for clip in clips:
            thumb_name = f"{clip.id}.jpg"
            midpoint = clip.start_sec + (clip.duration / 2.0)
            capture_frame_jpg(trimmed_video, frames_dir / thumb_name, timestamp_sec=midpoint)
            clip.thumbnail_filename = thumb_name

        project.diarization_used = result.diarization_used
        project.characters = list(speaker_to_char.values())
        project.clips = clips
        project.status = "ready"
        project.error_message = None
        store.save(project)

        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="completed",
                progress=1.0,
                message=(
                    f"Scene ready! Found {len(clips)} clip(s) across "
                    f"{len(project.characters)} speaker(s)."
                ),
            )
        )
        return project

    except Exception as exc:
        project.status = "error"
        project.error_message = str(exc)
        store.save(project)
        emit(
            JobProgressEvent(
                project_id=project.id,
                stage="error",
                progress=1.0,
                message="Processing failed",
                detail=str(exc),
            )
        )
        raise
