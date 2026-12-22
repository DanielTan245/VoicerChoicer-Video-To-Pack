"""Standalone ML worker script executed inside the managed ml_venv Python environment.

This file intentionally avoids importing FastAPI or dubpack internals so it can run
inside an isolated Python 3.11 venv even when the main desktop app is frozen with PyInstaller.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path


def _cmd_probe() -> dict[str, object]:
    cuda_available = False
    cuda_device_name: str | None = None
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch  # type: ignore[import-not-found]

            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                cuda_device_name = str(torch.cuda.get_device_name(0))
        except Exception:
            cuda_available = False

    return {
        "cuda_available": cuda_available,
        "cuda_device_name": cuda_device_name,
        "audio_separator_installed": importlib.util.find_spec("audio_separator") is not None,
        "whisperx_installed": importlib.util.find_spec("whisperx") is not None,
    }


def _cmd_separate(payload: dict[str, object]) -> dict[str, object]:
    from audio_separator.separator import Separator  # type: ignore[import-not-found]

    input_audio = Path(str(payload["input_audio_path"]))
    vocals_out = Path(str(payload["vocals_output_path"]))
    backing_out = Path(str(payload["backing_output_path"]))
    model_filename = str(payload.get("model_filename") or "UVR-MDX-NET-Inst_HQ_3.onnx")
    model_cache_dir = payload.get("model_cache_dir")

    work_dir = vocals_out.parent / "separator_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    if model_cache_dir:
        Path(str(model_cache_dir)).mkdir(parents=True, exist_ok=True)

    separator = Separator(
        output_dir=str(work_dir),
        output_format="WAV",
        model_file_dir=str(model_cache_dir) if model_cache_dir else "/tmp/audio-separator-models",
    )
    separator.load_model(model_filename=model_filename)
    output_files = separator.separate(str(input_audio))

    resolved_paths: list[Path] = []
    for item in output_files:
        candidate = Path(item)
        if not candidate.is_absolute():
            candidate = work_dir / candidate
        if candidate.exists():
            resolved_paths.append(candidate)

    non_vocal_tags = (
        "no_vocals",
        "no-vocals",
        "no_vocal",
        "non_vocal",
        "instrumental",
        "(inst)",
        "_inst",
        "accompaniment",
        "backing",
        "karaoke",
        "music",
        "drums",
        "bass",
        "other",
    )
    vocals_src: Path | None = None
    backing_sources: list[Path] = []
    for path in resolved_paths:
        lower = path.name.lower()
        if any(tag in lower for tag in non_vocal_tags):
            backing_sources.append(path)
        elif "vocal" in lower and vocals_src is None:
            vocals_src = path
        else:
            backing_sources.append(path)

    if vocals_src is None and len(resolved_paths) >= 2:
        vocals_src = resolved_paths[0]
        backing_sources = [p for p in resolved_paths[1:] if p != vocals_src]

    if vocals_src is None or not backing_sources:
        raise RuntimeError(
            f"audio-separator did not return both vocals and instrumental stems: {output_files}"
        )

    vocals_out.parent.mkdir(parents=True, exist_ok=True)
    backing_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(vocals_src), str(vocals_out))
    if len(backing_sources) == 1:
        shutil.move(str(backing_sources[0]), str(backing_out))
    else:
        import subprocess

        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        for stem in backing_sources:
            cmd.extend(["-i", str(stem)])
        inputs = "".join(f"[{idx}:a]" for idx in range(len(backing_sources)))
        cmd.extend(
            [
                "-filter_complex",
                f"{inputs}amix=inputs={len(backing_sources)}:duration=longest:normalize=0[out]",
                "-map",
                "[out]",
                "-acodec",
                "pcm_s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(backing_out),
            ]
        )
        subprocess.run(cmd, check=True)
    shutil.rmtree(work_dir, ignore_errors=True)
    return {"vocals": str(vocals_out), "backing": str(backing_out)}


def _resolve_device_args(preferred_device: str, whisper_model: str) -> tuple[str, str, str, int]:
    cuda_ok = False
    try:
        import torch  # type: ignore[import-not-found]

        cuda_ok = bool(torch.cuda.is_available())
    except Exception:
        cuda_ok = False

    if preferred_device == "cuda" and cuda_ok:
        device = "cuda"
    elif preferred_device == "cpu":
        device = "cpu"
    else:
        device = "cuda" if cuda_ok else "cpu"

    compute_type = "float16" if device == "cuda" else "int8"
    batch_size = 16 if device == "cuda" else 4
    recommended = "large-v3" if device == "cuda" else "small"
    model_name = recommended if whisper_model in ("", "auto") else whisper_model
    return device, compute_type, model_name, batch_size


def _ensure_torchaudio_compat() -> None:
    """Restore legacy torchaudio symbols removed in 2.9+ for WhisperX / pyannote / SpeechBrain."""
    from dataclasses import dataclass

    try:
        import torchaudio  # type: ignore[import-not-found]
    except ImportError:
        return

    if not hasattr(torchaudio, "AudioMetaData"):

        @dataclass
        class AudioMetaData:
            sample_rate: int
            num_frames: int
            num_channels: int
            bits_per_sample: int = 0
            encoding: str = "UNKNOWN"

        torchaudio.AudioMetaData = AudioMetaData  # type: ignore[attr-defined]

    if not hasattr(torchaudio, "list_audio_backends"):
        torchaudio.list_audio_backends = lambda: ["soundfile"]  # type: ignore[attr-defined]

    if not hasattr(torchaudio, "get_audio_backend"):
        torchaudio.get_audio_backend = lambda: "soundfile"  # type: ignore[attr-defined]

    if not hasattr(torchaudio, "set_audio_backend"):
        torchaudio.set_audio_backend = lambda _backend: None  # type: ignore[attr-defined]

    if not hasattr(torchaudio, "info"):

        def _info(uri: object, format: object = None, backend: object = None) -> object:
            import soundfile as sf  # type: ignore[import-not-found]

            sf_info = sf.info(str(uri))
            return torchaudio.AudioMetaData(  # type: ignore[attr-defined]
                sample_rate=int(sf_info.samplerate),
                num_frames=int(sf_info.frames),
                num_channels=int(sf_info.channels),
                bits_per_sample=0,
                encoding=str(sf_info.subtype or "UNKNOWN"),
            )

        torchaudio.info = _info  # type: ignore[attr-defined]


def _cmd_transcribe(payload: dict[str, object]) -> dict[str, object]:
    _ensure_torchaudio_compat()
    import whisperx  # type: ignore[import-not-found]

    audio_path = str(payload["audio_path"])
    preferred_device = str(payload.get("preferred_device") or "auto")
    whisper_model = str(payload.get("whisper_model") or "auto")
    language = payload.get("language")
    lang_arg = None if not language or str(language).lower() == "auto" else str(language)
    enable_diarization = bool(payload.get("enable_diarization", True))
    hf_token = payload.get("hf_token")
    min_speakers = payload.get("min_speakers")
    max_speakers = payload.get("max_speakers")

    device, compute_type, model_name, batch_size = _resolve_device_args(
        preferred_device, whisper_model
    )
    model = whisperx.load_model(
        model_name,
        device=device,
        compute_type=compute_type,
        language=lang_arg,
    )
    audio = whisperx.load_audio(audio_path)
    result = model.transcribe(audio, batch_size=batch_size, language=lang_arg)
    detected_lang = str(result.get("language") or lang_arg or "en")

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
        pass

    diarization_used = False
    if enable_diarization and hf_token:
        try:
            diarize_cls = getattr(whisperx, "DiarizationPipeline", None)
            if diarize_cls is None:
                from whisperx.diarize import (
                    DiarizationPipeline as diarize_cls,  # type: ignore[import-not-found]
                )
            diarize_model = diarize_cls(use_auth_token=str(hf_token), device=device)
            diarize_segments = diarize_model(
                audio,
                min_speakers=int(min_speakers) if min_speakers is not None else None,
                max_speakers=int(max_speakers) if max_speakers is not None else None,
            )
            result = whisperx.assign_word_speakers(diarize_segments, result)
            diarization_used = True
        except Exception:
            diarization_used = False

    segments: list[dict[str, object]] = []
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
            {
                "start_sec": start_val,
                "end_sec": end_val,
                "text": text,
                "speaker": str(speaker) if speaker else None,
            }
        )

    return {
        "language": detected_lang,
        "segments": segments,
        "diarization_used": diarization_used,
    }


def _cmd_retranscribe(payload: dict[str, object]) -> dict[str, object]:
    _ensure_torchaudio_compat()
    import whisperx  # type: ignore[import-not-found]

    clip_path = str(payload["clip_audio_path"])
    preferred_device = str(payload.get("preferred_device") or "auto")
    whisper_model = str(payload.get("whisper_model") or "auto")
    language = payload.get("language")
    lang_arg = None if not language or str(language).lower() == "auto" else str(language)

    device, compute_type, model_name, _ = _resolve_device_args(preferred_device, whisper_model)
    model = whisperx.load_model(
        model_name,
        device=device,
        compute_type=compute_type,
        language=lang_arg,
    )
    audio = whisperx.load_audio(clip_path)
    result = model.transcribe(audio, batch_size=1, language=lang_arg)
    parts = [str(seg.get("text") or "").strip() for seg in result.get("segments", [])]
    return {"caption": " ".join(part for part in parts if part).strip()}


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Missing subcommand"}))
        return 2

    command = sys.argv[1]
    raw_input = sys.stdin.read().strip()
    payload = json.loads(raw_input) if raw_input else {}

    try:
        if command == "probe":
            output = _cmd_probe()
        elif command == "separate":
            output = _cmd_separate(payload)
        elif command == "transcribe":
            output = _cmd_transcribe(payload)
        elif command == "retranscribe":
            output = _cmd_retranscribe(payload)
        else:
            raise ValueError(f"Unknown ml_worker command: {command}")
        print(json.dumps(output))
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
