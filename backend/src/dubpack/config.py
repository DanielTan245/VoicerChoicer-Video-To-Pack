"""Application configuration and runtime user preferences."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TMP_ROOT = REPO_ROOT / "tmp"


class AppSettings(BaseSettings):
    """Environment-backed backend configuration."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / "backend" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    hf_token: str | None = Field(default=None, alias="HF_TOKEN")
    default_export_dir: str | None = Field(default=None, alias="DEFAULT_EXPORT_DIR")
    device: Literal["auto", "cuda", "cpu"] = Field(default="auto", alias="DEVICE")
    whisper_model: str = Field(default="auto", alias="WHISPER_MODEL")
    separator_model: str = Field(
        default="UVR-MDX-NET-Inst_HQ_3.onnx",
        alias="SEPARATOR_MODEL",
    )
    tmp_dir: Path = Field(default=DEFAULT_TMP_ROOT)

    @property
    def projects_dir(self) -> Path:
        path = self.tmp_dir / "projects"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def models_cache_dir(self) -> Path:
        path = self.tmp_dir / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def runtime_prefs_path(self) -> Path:
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        return self.tmp_dir / "settings.json"


class RuntimePreferences(BaseModel):
    """User-editable preferences persisted locally in tmp/settings.json."""

    hf_token: str | None = None
    default_export_dir: str | None = None
    device: Literal["auto", "cuda", "cpu"] = "auto"
    whisper_model: str = "auto"
    separator_model: str = "UVR-MDX-NET-Inst_HQ_3.onnx"


def load_runtime_preferences(settings: AppSettings) -> RuntimePreferences:
    """Load persisted UI settings overlaid on top of .env defaults."""
    base = RuntimePreferences(
        hf_token=settings.hf_token or None,
        default_export_dir=settings.default_export_dir or None,
        device=settings.device,
        whisper_model=settings.whisper_model,
        separator_model=settings.separator_model,
    )
    prefs_path = settings.runtime_prefs_path
    if not prefs_path.exists():
        return base
    try:
        raw = json.loads(prefs_path.read_text(encoding="utf-8"))
        saved = RuntimePreferences.model_validate(raw)
        return RuntimePreferences(
            hf_token=saved.hf_token if saved.hf_token is not None else base.hf_token,
            default_export_dir=(
                saved.default_export_dir
                if saved.default_export_dir is not None
                else base.default_export_dir
            ),
            device=saved.device or base.device,
            whisper_model=saved.whisper_model or base.whisper_model,
            separator_model=saved.separator_model or base.separator_model,
        )
    except Exception:
        return base


def save_runtime_preferences(
    settings: AppSettings,
    prefs: RuntimePreferences,
) -> RuntimePreferences:
    """Persist runtime preferences to tmp/settings.json."""
    settings.runtime_prefs_path.write_text(
        prefs.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return prefs
