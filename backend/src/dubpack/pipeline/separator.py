"""Vocal and backing-track separation powered by audio-separator (in-process or ml_venv)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from dubpack.config import AppSettings
from dubpack.exceptions import DependencyMissingError, DubPackError, ExternalCommandError
from dubpack.pipeline.ml_installer import get_ml_venv_python, run_ml_worker

_NON_VOCAL_TAGS = (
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


def classify_separator_outputs(resolved_paths: list[Path]) -> tuple[Path | None, list[Path]]:
    """Separate vocal stem from one or more non-vocal stems.

    Checks negative tags (such as ``No_Vocals`` or ``Instrumental``) *before* checking
    ``vocal`` so stems can never be swapped, and collects all non-vocal stems (e.g.,
    ``Drums`` + ``Bass`` + ``Other`` from 4-stem Demucs models) for clean mixing.
    """
    vocals_src: Path | None = None
    backing_sources: list[Path] = []

    for path in resolved_paths:
        lower = path.name.lower()
        if any(tag in lower for tag in _NON_VOCAL_TAGS):
            backing_sources.append(path)
        elif "vocal" in lower and vocals_src is None:
            vocals_src = path
        else:
            backing_sources.append(path)

    if vocals_src is None and len(resolved_paths) >= 2:
        vocals_src = resolved_paths[0]
        backing_sources = [p for p in resolved_paths[1:] if p != vocals_src]

    return vocals_src, backing_sources


def mix_stems_wav(stem_paths: list[Path], output_path: Path) -> Path:
    """Sum multiple non-vocal stems (e.g., Drums + Bass + Other) into a single WAV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(stem_paths) == 1:
        shutil.move(str(stem_paths[0]), str(output_path))
        return output_path

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for stem in stem_paths:
        cmd.extend(["-i", str(stem)])
    inputs_label = "".join(f"[{idx}:a]" for idx in range(len(stem_paths)))
    cmd.extend(
        [
            "-filter_complex",
            f"{inputs_label}amix=inputs={len(stem_paths)}:duration=longest:normalize=0[out]",
            "-map",
            "[out]",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(output_path),
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise ExternalCommandError(
            tool="ffmpeg",
            returncode=proc.returncode,
            stderr=proc.stderr,
            command=cmd,
        )
    return output_path


def separate_vocals_and_backing(
    input_audio_path: Path,
    vocals_output_path: Path,
    backing_output_path: Path,
    model_filename: str = "UVR-MDX-NET-Inst_HQ_3.onnx",
    model_cache_dir: Path | None = None,
    settings: AppSettings | None = None,
) -> tuple[Path, Path]:
    """Run audio-separator on trimmed audio to produce isolated vocals and backing stem WAVs."""
    try:
        from audio_separator.separator import Separator  # type: ignore[import-not-found]
    except ImportError as exc:
        if settings is not None and get_ml_venv_python(settings) is not None:
            run_ml_worker(
                settings,
                "separate",
                {
                    "input_audio_path": str(input_audio_path),
                    "vocals_output_path": str(vocals_output_path),
                    "backing_output_path": str(backing_output_path),
                    "model_filename": model_filename,
                    "model_cache_dir": str(model_cache_dir) if model_cache_dir else None,
                },
            )
            return vocals_output_path, backing_output_path

        raise DependencyMissingError(
            "audio-separator is not installed. Click 'Install AI Models' in Settings "
            "(or toggle vocal separation off in Step 2)."
        ) from exc

    work_dir = vocals_output_path.parent / "separator_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    if model_cache_dir is not None:
        model_cache_dir.mkdir(parents=True, exist_ok=True)

    try:
        separator = Separator(
            output_dir=str(work_dir),
            output_format="WAV",
            model_file_dir=(
                str(model_cache_dir) if model_cache_dir else "/tmp/audio-separator-models"
            ),
        )
        separator.load_model(model_filename=model_filename)
        output_files = separator.separate(str(input_audio_path))
    except Exception as exc:
        raise DubPackError(f"audio-separator failed ({model_filename}): {exc}") from exc

    resolved_paths: list[Path] = []
    for item in output_files:
        candidate = Path(item)
        if not candidate.is_absolute():
            candidate = work_dir / candidate
        if candidate.exists():
            resolved_paths.append(candidate)

    vocals_src, backing_sources = classify_separator_outputs(resolved_paths)

    if vocals_src is None or not backing_sources:
        raise DubPackError(
            f"audio-separator did not return both vocals and instrumental stems: {output_files}"
        )

    vocals_output_path.parent.mkdir(parents=True, exist_ok=True)
    backing_output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(vocals_src), str(vocals_output_path))
    mix_stems_wav(backing_sources, backing_output_path)
    shutil.rmtree(work_dir, ignore_errors=True)
    return vocals_output_path, backing_output_path
