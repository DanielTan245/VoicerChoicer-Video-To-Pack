"""Vocal and backing-track separation powered by audio-separator (in-process or ml_venv)."""

from __future__ import annotations

import shutil
from pathlib import Path

from dubpack.config import AppSettings
from dubpack.exceptions import DependencyMissingError, DubPackError
from dubpack.pipeline.ml_installer import get_ml_venv_python, run_ml_worker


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

    vocals_src: Path | None = None
    backing_src: Path | None = None

    for path in resolved_paths:
        lower = path.name.lower()
        if "vocal" in lower and vocals_src is None:
            vocals_src = path
        elif (
            any(tag in lower for tag in ("instrumental", "no_vocals", "music", "backing"))
            and backing_src is None
        ):
            backing_src = path

    if vocals_src is None and len(resolved_paths) >= 1:
        vocals_src = resolved_paths[0]
    if backing_src is None and len(resolved_paths) >= 2:
        backing_src = resolved_paths[1]

    if vocals_src is None or backing_src is None:
        raise DubPackError(
            f"audio-separator did not return both vocals and instrumental stems: {output_files}"
        )

    vocals_output_path.parent.mkdir(parents=True, exist_ok=True)
    backing_output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(vocals_src), str(vocals_output_path))
    shutil.move(str(backing_src), str(backing_output_path))
    shutil.rmtree(work_dir, ignore_errors=True)
    return vocals_output_path, backing_output_path
