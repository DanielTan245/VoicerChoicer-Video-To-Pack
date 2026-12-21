export interface MediaInfo {
  duration: number;
  width: number | null;
  height: number | null;
  fps: number | null;
  has_audio: boolean;
  codec_name: string | null;
}

export interface MediaSource {
  kind: "local" | "youtube" | "imported_pack";
  original_filename: string | null;
  youtube_url: string | null;
  youtube_title: string | null;
  youtube_thumbnail: string | null;
  media_info: MediaInfo | null;
}

export interface TrimRange {
  start_sec: number;
  end_sec: number | null;
}

export interface ProcessingConfig {
  separate_vocals: boolean;
  separator_model: string;
  whisper_model: string;
  language: string | null;
  enable_diarization: boolean;
  min_speakers: number | null;
  max_speakers: number | null;
}

export interface Character {
  id: string;
  name: string;
  color: string;
}

export interface ClipSegment {
  id: string;
  start_sec: number;
  end_sec: number;
  caption: string;
  character_id: string | null;
  dub_only: boolean;
  audio_source: "vocals" | "original" | "imported_clip";
  imported_wav_filename: string | null;
  thumbnail_filename: string | null;
}

export interface PackInfo {
  name: string;
  subtitle: string;
  authors: string[];
  description: string;
  icon_timestamp_sec: number | null;
  has_custom_icon: boolean;
}

export interface ExportCacheState {
  ogv_cache_key: string | null;
  backing_cache_key: string | null;
  last_export_path: string | null;
  last_exported_at: string | null;
}

export interface Project {
  id: string;
  created_at: string;
  updated_at: string;
  status: "draft" | "ingested" | "processing" | "ready" | "error";
  error_message: string | null;
  source: MediaSource;
  trim: TrimRange;
  processing: ProcessingConfig;
  scene_duration: number | null;
  has_trimmed_video: boolean;
  has_original_audio: boolean;
  has_vocals_stem: boolean;
  has_backing_stem: boolean;
  diarization_used: boolean;
  characters: Character[];
  clips: ClipSegment[];
  pack_info: PackInfo;
  export_cache: ExportCacheState;
}

export interface ProjectSummary {
  id: string;
  name: string;
  status: string;
  source_kind: string;
  clip_count: number;
  scene_duration: number | null;
  updated_at: string;
}

export interface YouTubeMetadata {
  url: string;
  video_id: string | null;
  title: string;
  duration: number | null;
  uploader: string | null;
  thumbnail: string | null;
}

export interface JobProgressEvent {
  project_id: string;
  stage:
    | "queued"
    | "trimming"
    | "extracting_audio"
    | "separating_vocals"
    | "transcribing"
    | "aligning_diarizing"
    | "extracting_frames"
    | "completed"
    | "error";
  progress: number;
  message: string;
  detail: string | null;
  timestamp: string;
}

export interface AuditIssue {
  severity: "error" | "warning";
  code: string;
  message: string;
  clip_id: string | null;
  clip_index: number | null;
}

export interface AuditReport {
  can_export: boolean;
  clip_count: number;
  total_duration: number;
  error_count: number;
  warning_count: number;
  ogv_cached: boolean;
  backing_cached: boolean;
  issues: AuditIssue[];
}

export interface ExportFolderResponse {
  export_path: string;
  pack_folder_name: string;
  clip_count: number;
  reused_ogv_cache: boolean;
  reused_backing_cache: boolean;
}

export interface MlInstallStatus {
  state: "idle" | "installing" | "completed" | "error";
  progress: number;
  message: string;
  detail: string | null;
  logs: string[];
}

export interface HardwareCapabilities {
  ffmpeg_installed: boolean;
  ffmpeg_version: string | null;
  uv_installed: boolean;
  cuda_available: boolean;
  cuda_device_name: string | null;
  resolved_device: "cuda" | "cpu";
  audio_separator_installed: boolean;
  whisperx_installed: boolean;
  ml_managed_venv: boolean;
  recommended_whisper_model: string;
}

export interface SettingsResponse {
  hf_token_configured: boolean;
  hf_token_preview: string | null;
  default_export_dir: string | null;
  device: "auto" | "cuda" | "cpu";
  whisper_model: string;
  separator_model: string;
  hardware: HardwareCapabilities;
}

export const SPEAKER_COLORS = [
  "#38bdf8",
  "#fb7185",
  "#34d399",
  "#fbbf24",
  "#2dd4bf",
  "#f97316",
  "#60a5fa",
  "#facc15",
] as const;

export function formatTimecode(seconds: number): string {
  const safe = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
  const mins = Math.floor(safe / 60);
  const secs = safe - mins * 60;
  return `${String(mins).padStart(2, "0")}:${secs.toFixed(2).padStart(5, "0")}`;
}
