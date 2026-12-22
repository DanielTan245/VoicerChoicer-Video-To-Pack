"""Pydantic v2 domain models and API request/response schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

CHARACTER_PALETTE: list[str] = [
    "#38bdf8",  # sky
    "#f472b6",  # pink
    "#a78bfa",  # violet
    "#34d399",  # emerald
    "#fbbf24",  # amber
    "#fb7185",  # rose
    "#2dd4bf",  # teal
    "#f97316",  # orange
]


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return uuid4().hex[:12]


class MediaInfo(BaseModel):
    """Technical metadata extracted via ffprobe."""

    duration: float = Field(ge=0.0)
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool = True
    codec_name: str | None = None


class MediaSource(BaseModel):
    """Source description for a project (local file, YouTube URL, or imported pack)."""

    kind: Literal["local", "youtube", "imported_pack"] = "local"
    original_filename: str | None = None
    youtube_url: str | None = None
    youtube_title: str | None = None
    youtube_thumbnail: str | None = None
    media_info: MediaInfo | None = None


class TrimRange(BaseModel):
    """Selected scene range in seconds from the source video."""

    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> TrimRange:
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class ProcessingConfig(BaseModel):
    """Configuration for Step 2 AI & media processing."""

    separate_vocals: bool = True
    separator_model: str = "UVR-MDX-NET-Inst_HQ_3.onnx"
    whisper_model: str = "auto"
    language: str | None = None  # None or "auto" means auto-detect
    enable_diarization: bool = True
    min_speakers: int | None = Field(default=None, ge=1)
    max_speakers: int | None = Field(default=None, ge=1)
    clip_buffer_ms: int = Field(default=150, ge=0, le=2000)

    @model_validator(mode="after")
    def validate_speakers(self) -> ProcessingConfig:
        if (
            self.min_speakers is not None
            and self.max_speakers is not None
            and self.max_speakers < self.min_speakers
        ):
            raise ValueError("max_speakers must be >= min_speakers")
        return self


class Character(BaseModel):
    """Named dubbing role with an assigned UI color."""

    id: str = Field(default_factory=new_id)
    name: str = Field(min_length=1, max_length=64)
    color: str = Field(default="#38bdf8")


class ClipSegment(BaseModel):
    """Single spoken line clip aligned to the trimmed scene timeline."""

    id: str = Field(default_factory=new_id)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    raw_start_sec: float | None = Field(default=None, ge=0.0)
    raw_end_sec: float | None = Field(default=None, gt=0.0)
    caption: str = ""
    character_id: str | None = None
    dub_only: bool = False
    audio_source: Literal["vocals", "original", "imported_clip"] = "vocals"
    imported_wav_filename: str | None = None
    thumbnail_filename: str | None = None

    @model_validator(mode="after")
    def validate_times(self) -> ClipSegment:
        if self.end_sec <= self.start_sec:
            raise ValueError("Clip end_sec must be greater than start_sec")
        return self

    @property
    def duration(self) -> float:
        return round(self.end_sec - self.start_sec, 4)


class PackInfo(BaseModel):
    """Pack-level metadata written to _pack_info.ini and _icon.png."""

    name: str = Field(default="Untitled Dub Pack", min_length=1, max_length=100)
    subtitle: str = Field(default="", max_length=160)
    authors: list[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=1000)
    icon_timestamp_sec: float | None = Field(default=None, ge=0.0)
    has_custom_icon: bool = False
    backing_format: Literal["mp3", "wav", "ogg"] = "mp3"


class ExportCacheState(BaseModel):
    """Tracks hashes for cached dub_video.ogv and _backing_track for fast re-exports."""

    ogv_cache_key: str | None = None
    backing_cache_key: str | None = None
    backing_cache_format: Literal["mp3", "wav", "ogg"] | None = None
    composite_backing_key: str | None = None
    last_export_path: str | None = None
    last_exported_at: str | None = None


class Project(BaseModel):
    """Full persisted workspace state stored in tmp/projects/<id>/project.json."""

    id: str = Field(default_factory=new_id)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    status: Literal["draft", "ingested", "processing", "ready", "error"] = "draft"
    error_message: str | None = None
    source: MediaSource = Field(default_factory=MediaSource)
    trim: TrimRange = Field(default_factory=TrimRange)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    scene_duration: float | None = None
    has_trimmed_video: bool = False
    has_original_audio: bool = False
    has_vocals_stem: bool = False
    has_backing_stem: bool = False
    diarization_used: bool = False
    characters: list[Character] = Field(default_factory=list)
    clips: list[ClipSegment] = Field(default_factory=list)
    pack_info: PackInfo = Field(default_factory=PackInfo)
    export_cache: ExportCacheState = Field(default_factory=ExportCacheState)


class ProjectSummary(BaseModel):
    """Lightweight project card shown in the Recent Projects drawer."""

    id: str
    name: str
    status: str
    source_kind: str
    clip_count: int
    scene_duration: float | None = None
    updated_at: str


class CreateProjectRequest(BaseModel):
    name: str | None = None


class UpdateTrimRequest(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> UpdateTrimRequest:
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class UpdateEditorStateRequest(BaseModel):
    """Bulk update of characters and clips from Step 3 Editor (supports undo/redo sync)."""

    characters: list[Character]
    clips: list[ClipSegment]
    clip_buffer_ms: int | None = Field(default=None, ge=0, le=2000)


class UpdatePackInfoRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    subtitle: str = Field(default="", max_length=160)
    authors: list[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=1000)
    icon_timestamp_sec: float | None = Field(default=None, ge=0.0)
    backing_format: Literal["mp3", "wav", "ogg"] | None = None

    @field_validator("authors", mode="before")
    @classmethod
    def clean_authors(cls, value: list[str] | str) -> list[str]:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return [item.strip() for item in value if item.strip()]


class YouTubeMetadataRequest(BaseModel):
    url: str = Field(min_length=5)


class YouTubeMetadata(BaseModel):
    url: str
    video_id: str | None = None
    title: str
    duration: float | None = None
    uploader: str | None = None
    thumbnail: str | None = None


class YouTubeIngestRequest(BaseModel):
    url: str = Field(min_length=5)
    start_sec: float = Field(default=0.0, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def validate_bounds(self) -> YouTubeIngestRequest:
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class ProcessProjectRequest(BaseModel):
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    trim: TrimRange | None = None


class RetranscribeClipRequest(BaseModel):
    language: str | None = None
    whisper_model: str | None = None


class RetranscribeClipResponse(BaseModel):
    clip: ClipSegment
    caption: str


class SnapSilenceRequest(BaseModel):
    noise_db: float = Field(default=-35.0, le=-5.0, ge=-80.0)
    pad_ms: float = Field(default=40.0, ge=0.0, le=500.0)


class SnapSilenceResponse(BaseModel):
    clip: ClipSegment
    trimmed_start_ms: float
    trimmed_end_ms: float


class AuditIssue(BaseModel):
    severity: Literal["error", "warning"]
    code: str
    message: str
    clip_id: str | None = None
    clip_index: int | None = None


class AuditReport(BaseModel):
    can_export: bool
    clip_count: int
    total_duration: float
    error_count: int
    warning_count: int
    ogv_cached: bool
    backing_cached: bool
    issues: list[AuditIssue] = Field(default_factory=list)


class ExportFolderRequest(BaseModel):
    target_dir: str | None = None
    folder_name: str | None = None
    overwrite: bool = True


class ExportFolderResponse(BaseModel):
    export_path: str
    pack_folder_name: str
    clip_count: int
    reused_ogv_cache: bool
    reused_backing_cache: bool


class ImportFolderRequest(BaseModel):
    folder_path: str = Field(min_length=1)


class JobProgressEvent(BaseModel):
    project_id: str
    stage: Literal[
        "queued",
        "trimming",
        "extracting_audio",
        "separating_vocals",
        "transcribing",
        "aligning_diarizing",
        "extracting_frames",
        "completed",
        "error",
    ]
    progress: float = Field(ge=0.0, le=1.0)
    message: str
    detail: str | None = None
    timestamp: str = Field(default_factory=utc_now_iso)


class MlInstallStatus(BaseModel):
    state: Literal["idle", "installing", "completed", "error"] = "idle"
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    message: str = "Not started"
    detail: str | None = None
    logs: list[str] = Field(default_factory=list)


class HardwareCapabilities(BaseModel):
    ffmpeg_installed: bool
    ffmpeg_version: str | None = None
    uv_installed: bool = False
    cuda_available: bool = False
    cuda_device_name: str | None = None
    resolved_device: Literal["cuda", "cpu"] = "cpu"
    audio_separator_installed: bool = False
    whisperx_installed: bool = False
    ml_managed_venv: bool = False
    recommended_whisper_model: str = "small"


class SettingsResponse(BaseModel):
    hf_token_configured: bool
    hf_token_preview: str | None = None
    default_export_dir: str | None = None
    device: Literal["auto", "cuda", "cpu"] = "auto"
    whisper_model: str = "auto"
    separator_model: str = "UVR-MDX-NET-Inst_HQ_3.onnx"
    hardware: HardwareCapabilities


class SettingsUpdateRequest(BaseModel):
    hf_token: str | None = None
    clear_hf_token: bool = False
    default_export_dir: str | None = None
    device: Literal["auto", "cuda", "cpu"] | None = None
    whisper_model: str | None = None
    separator_model: str | None = None
