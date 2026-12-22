"""One-click isolated ML environment installer powered by uv (audio-separator + WhisperX)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from dubpack.config import AppSettings, get_bundle_root, get_bundled_bin_dir
from dubpack.exceptions import DependencyMissingError, DubPackError, ExternalCommandError
from dubpack.models import MlInstallStatus


def find_uv_binary() -> Path | None:
    """Locate bundled uv binary or system uv on PATH."""
    bin_dir = get_bundled_bin_dir()
    if bin_dir is not None:
        exe_name = "uv.exe" if sys.platform == "win32" else "uv"
        bundled = bin_dir / exe_name
        if bundled.is_file():
            return bundled
    found = shutil.which("uv")
    return Path(found) if found else None


def get_ml_venv_python(settings: AppSettings) -> Path | None:
    """Return path to managed ml_venv Python executable if it exists."""
    venv_dir = settings.ml_venv_dir
    if sys.platform == "win32":
        candidate = venv_dir / "Scripts" / "python.exe"
    else:
        candidate = venv_dir / "bin" / "python"
    return candidate if candidate.is_file() else None


def get_ml_worker_script_path() -> Path:
    """Locate ml_worker.py whether running from source or inside a PyInstaller bundle."""
    bundle_candidate = get_bundle_root() / "ml_worker.py"
    if bundle_candidate.is_file():
        return bundle_candidate
    return Path(__file__).resolve().parent / "ml_worker.py"


def has_nvidia_gpu() -> bool:
    """Detect an NVIDIA GPU via nvidia-smi without importing torch."""
    if sys.platform == "darwin":
        return False
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    try:
        proc = subprocess.run([smi, "-L"], capture_output=True, text=True, check=False, timeout=5)
        return proc.returncode == 0 and "GPU" in proc.stdout
    except Exception:
        return False


def run_ml_worker(
    settings: AppSettings,
    command: str,
    payload: dict[str, Any] | None = None,
    timeout: int | None = None,
) -> dict[str, Any]:
    """Run ml_worker.py inside the managed ml_venv and return its parsed JSON output."""
    python_bin = get_ml_venv_python(settings)
    if python_bin is None:
        raise DependencyMissingError(
            "AI packages are not installed yet. Click 'Install AI Models' in Settings "
            "(or install `uv pip install -e '.[ml]'` in dev mode)."
        )

    worker_script = get_ml_worker_script_path()
    cmd = [str(python_bin), str(worker_script), command]
    proc = subprocess.run(
        cmd,
        input=json.dumps(payload or {}),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise ExternalCommandError(
            tool=f"ml_worker:{command}",
            returncode=proc.returncode,
            stderr=proc.stderr or proc.stdout,
            command=cmd,
        )

    # Parse last JSON line in case third-party libs printed banners to stdout
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("{") and line.endswith("}"):
            return dict(json.loads(line))
    raise DubPackError(f"ml_worker:{command} returned unexpected output: {proc.stdout[-500:]}")


class MlInstallerManager:
    """Manages one-click background installation of WhisperX + audio-separator via uv."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._status = MlInstallStatus(state="idle", progress=0.0, message="Not started")

    def status(self) -> MlInstallStatus:
        with self._lock:
            return self._status.model_copy(deep=True)

    def _update(
        self,
        *,
        state: str | None = None,
        progress: float | None = None,
        message: str | None = None,
        detail: str | None = None,
        log_line: str | None = None,
    ) -> None:
        with self._lock:
            if state is not None:
                self._status.state = state  # type: ignore[assignment]
            if progress is not None:
                self._status.progress = progress
            if message is not None:
                self._status.message = message
            if detail is not None:
                self._status.detail = detail
            if log_line is not None:
                self._status.logs = [*self._status.logs[-40:], log_line]

    def start_install(self, settings: AppSettings) -> MlInstallStatus:
        with self._lock:
            if self._status.state == "installing":
                return self._status.model_copy(deep=True)
            uv_bin = find_uv_binary()
            if uv_bin is None:
                raise DependencyMissingError(
                    "The 'uv' package manager was not found. Install uv from "
                    "https://docs.astral.sh/uv/ or use the desktop installer which bundles uv."
                )
            self._status = MlInstallStatus(
                state="installing",
                progress=0.05,
                message="Preparing isolated Python 3.11 environment for AI models...",
                detail=None,
                logs=[],
            )

        thread = threading.Thread(
            target=self._run_install,
            args=(settings, uv_bin),
            name="dubpack-ml-installer",
            daemon=True,
        )
        thread.start()
        return self.status()

    def _stream_cmd(self, cmd: list[str], progress: float, label: str) -> None:
        self._update(progress=progress, message=label, log_line=f"$ {' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        assert proc.stdout is not None
        tail: list[str] = []
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            tail.append(line)
            if len(tail) > 25:
                tail.pop(0)
            self._update(log_line=line)
        code = proc.wait()
        if code != 0:
            raise ExternalCommandError(
                tool="uv",
                returncode=code,
                stderr="\n".join(tail),
                command=cmd,
            )

    def _run_install(self, settings: AppSettings, uv_bin: Path) -> None:
        try:
            venv_dir = settings.ml_venv_dir
            venv_dir.parent.mkdir(parents=True, exist_ok=True)

            # 1. Create isolated Python 3.11 venv (uv auto-downloads Python 3.11 if missing!)
            self._stream_cmd(
                [str(uv_bin), "venv", str(venv_dir), "--python", "3.11", "--clear"],
                progress=0.18,
                label="Creating isolated Python 3.11 environment for AI models...",
            )

            python_bin = get_ml_venv_python(settings)
            if python_bin is None:
                raise DubPackError(f"Failed to locate Python inside {venv_dir}")

            # 2. Install PyTorch (CUDA wheel automatically if NVIDIA GPU detected on Windows/Linux)
            # Pin <2.9 (2.8.x): torchaudio 2.9+ removed AudioMetaData used by WhisperX/pyannote
            nvidia = has_nvidia_gpu()
            if nvidia:
                self._stream_cmd(
                    [
                        str(uv_bin),
                        "pip",
                        "install",
                        "--python",
                        str(python_bin),
                        "torch>=2.5,<2.9",
                        "torchaudio>=2.5,<2.9",
                        "--index-url",
                        "https://download.pytorch.org/whl/cu124",
                    ],
                    progress=0.48,
                    label="NVIDIA GPU detected — installing CUDA-accelerated PyTorch...",
                )
            else:
                self._stream_cmd(
                    [
                        str(uv_bin),
                        "pip",
                        "install",
                        "--python",
                        str(python_bin),
                        "torch>=2.5,<2.9",
                        "torchaudio>=2.5,<2.9",
                    ],
                    progress=0.45,
                    label="Installing PyTorch runtime...",
                )

            # 3. Install audio-separator & whisperx (keep torch/torchaudio <2.9 pinned)
            sep_pkg = "audio-separator[gpu]" if nvidia else "audio-separator[cpu]"
            self._stream_cmd(
                [
                    str(uv_bin),
                    "pip",
                    "install",
                    "--python",
                    str(python_bin),
                    "torch>=2.5,<2.9",
                    "torchaudio>=2.5,<2.9",
                    sep_pkg,
                    "whisperx",
                ],
                progress=0.82,
                label="Installing audio-separator and WhisperX...",
            )

            # 4. Verify via ml_worker probe
            self._update(progress=0.95, message="Verifying installed AI runtime...")
            probe = run_ml_worker(settings, "probe", timeout=60)
            if not probe.get("audio_separator_installed") or not probe.get("whisperx_installed"):
                raise DubPackError(f"AI verification failed: {probe}")

            self._update(
                state="completed",
                progress=1.0,
                message="AI models installed and ready! Vocal separation & WhisperX are unlocked.",
            )
        except Exception as exc:
            self._update(
                state="error",
                progress=1.0,
                message="AI installation failed",
                detail=str(exc),
            )
