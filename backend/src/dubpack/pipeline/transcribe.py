"""WhisperX forced-alignment transcription and optional pyannote speaker diarization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dubpack.exceptions import DependencyMissingError, DubPackError
from dubpack.pipeline.hardware import detect_hardware


@dataclass(slots=True)
class TranscribedSegment:
    """Raw aligned speech segment returned by WhisperX."""

    start_sec: float
    end_sec: float
    text: str
    speaker: str | None = None


@dataclass(slots=True)
class TranscriptionResult:
    """Full scene transcription result including detected language and diarization flag."""

    language: str
    segments: list[TranscribedSegment]
    diarization_used: bool


def _resolve_device_and_model(
    preferred_device: Literal["auto", "cuda", "cpu"],
    whisper_model: str,
) -> tuple[str, str, str, int]:
    caps = detect_hardware(preferred_device)
    device = caps.resolved_device
    compute_type = "float16" if device == "cuda" else "int8"
    batch_size = 16 if device == "cuda" else 4
    model_name = caps.recommended_whisper_model if whisper_model in ("", "auto") else whisper_model
    return device, compute_type, model_name, batch_size


def transcribe_and_diarize(
    audio_path: Path,
    *,
    preferred_device: Literal["auto", "cuda", "cpu"] = "auto",
    whisper_model: str = "auto",
    language: str | None = None,
    enable_diarization: bool = True,
    hf_token: str | None = None,
    min_speakers: int | None = None,
    max_speakers: int | None = None,
) -> TranscriptionResult:
    """Run WhisperX transcription, forced alignment, and optional pyannote speaker diarization."""
    try:
        import whisperx  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DependencyMissingError(
            "WhisperX is not installed. Install ML dependencies via `uv pip install -e '.[ml]'`."
        ) from exc

    device, compute_type, model_name, batch_size = _resolve_device_and_model(
        preferred_device, whisper_model
    )
    lang_arg = None if not language or language.lower() == "auto" else language

    try:
        model = whisperx.load_model(
            model_name,
            device=device,
            compute_type=compute_type,
            language=lang_arg,
        )
        audio = whisperx.load_audio(str(audio_path))
        result = model.transcribe(audio, batch_size=batch_size, language=lang_arg)
        detected_lang = str(result.get("language") or lang_arg or "en")

        # Forced phoneme alignment for tight word/segment boundaries
        try:
            align_model, metadata = whisperx.load_align_model(
                language_code=detected_lang,
                device=device,
            )
            result = whisperx.align(
                result["segments"],
                align_model,
                metadata,
                audio,
                device,
                return_char_alignments=False,
            )
        except Exception:
            # Keep raw Whisper timestamps if alignment model is unavailable for a rare language
            pass

        diarization_used = False
        if enable_diarization and hf_token:
            try:
                diarize_cls = getattr(whisperx, "DiarizationPipeline", None)
                if diarize_cls is None:
                    from whisperx.diarize import DiarizationPipeline as diarize_cls  # type: ignore[import-not-found]
                diarize_model = diarize_cls(use_auth_token=hf_token, device=device)
                diarize_segments = diarize_model(
                    audio,
                    min_speakers=min_speakers,
                    max_speakers=max_speakers,
                )
                result = whisperx.assign_word_speakers(diarize_segments, result)
                diarization_used = True
            except Exception:
                # Graceful fallback to single-speaker / manual role tagging
                diarization_used = False

        segments: list[TranscribedSegment] = []
        for seg in result.get("segments", []):
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            start_val = max(0.0, round(float(seg.get("start", 0.0)), 3))
            end_val = round(float(seg.get("end", start_val + 0.1)), 3)
            if end_val <= start_val:
                continue
            speaker = seg.get("speaker")
            segments.append(
                TranscribedSegment(
                    start_sec=start_val,
                    end_sec=end_val,
                    text=text,
                    speaker=str(speaker) if speaker else None,
                )
            )

        return TranscriptionResult(
            language=detected_lang,
            segments=segments,
            diarization_used=diarization_used,
        )
    except DependencyMissingError:
        raise
    except Exception as exc:
        raise DubPackError(f"WhisperX transcription failed: {exc}") from exc


def retranscribe_single_clip(
    clip_audio_path: Path,
    *,
    preferred_device: Literal["auto", "cuda", "cpu"] = "auto",
    whisper_model: str = "auto",
    language: str | None = None,
) -> str:
    """Fast WhisperX transcription on a single short clip WAV for targeted caption fixes."""
    try:
        import whisperx  # type: ignore[import-not-found]
    except ImportError as exc:
        raise DependencyMissingError(
            "WhisperX is not installed. Install ML dependencies via `uv pip install -e '.[ml]'`."
        ) from exc

    device, compute_type, model_name, _ = _resolve_device_and_model(preferred_device, whisper_model)
    lang_arg = None if not language or language.lower() == "auto" else language

    try:
        model = whisperx.load_model(
            model_name,
            device=device,
            compute_type=compute_type,
            language=lang_arg,
        )
        audio = whisperx.load_audio(str(clip_audio_path))
        result = model.transcribe(audio, batch_size=1, language=lang_arg)
        parts = [str(seg.get("text") or "").strip() for seg in result.get("segments", [])]
        return " ".join(part for part in parts if part).strip()
    except Exception as exc:
        raise DubPackError(f"Single-clip transcription failed: {exc}") from exc
