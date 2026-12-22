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
  clip_buffer_ms: number;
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
  raw_start_sec: number | null;
  raw_end_sec: number | null;
  caption: string;
  character_id: string | null;
  dub_only: boolean;
  audio_source: "vocals" | "original" | "imported_clip";
  imported_wav_filename: string | null;
  thumbnail_filename: string | null;
}

export type BackingFormat = "mp3" | "wav" | "ogg";

export interface PackInfo {
  name: string;
  subtitle: string;
  authors: string[];
  description: string;
  icon_timestamp_sec: number | null;
  has_custom_icon: boolean;
  backing_format: BackingFormat;
}

export interface ExportCacheState {
  ogv_cache_key: string | null;
  backing_cache_key: string | null;
  backing_cache_format: BackingFormat | null;
  composite_backing_key: string | null;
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

export function applyClipBuffer(
  clips: ClipSegment[],
  bufferMs: number,
  sceneDuration: number | null
): ClipSegment[] {
  if (clips.length === 0) return [];
  const padSec = Math.max(0, bufferMs) / 1000;
  const ordered = [...clips].sort((a, b) => {
    const as = a.raw_start_sec ?? a.start_sec;
    const bs = b.raw_start_sec ?? b.start_sec;
    if (as !== bs) return as - bs;
    return (a.raw_end_sec ?? a.end_sec) - (b.raw_end_sec ?? b.end_sec);
  });

  const bases = ordered.map((c) => ({
    start: c.raw_start_sec ?? c.start_sec,
    end: c.raw_end_sec ?? c.end_sec,
  }));

  const padded = bases.map((b) => {
    const s = Math.max(0, b.start - padSec);
    let e = b.end + padSec;
    if (sceneDuration && sceneDuration > 0) {
      e = Math.min(sceneDuration, e);
    }
    return { start: s, end: e };
  });

  for (let i = 0; i < padded.length - 1; i++) {
    if (padded[i].end > padded[i + 1].start) {
      if (bases[i].end <= bases[i + 1].start) {
        const mid = (bases[i].end + bases[i + 1].start) / 2;
        padded[i].end = Math.max(padded[i].start + 0.05, mid);
        padded[i + 1].start = Math.min(padded[i + 1].end - 0.05, mid);
      } else {
        padded[i].end = Math.min(padded[i].end, bases[i].end);
        padded[i + 1].start = Math.max(padded[i + 1].start, bases[i + 1].start);
      }
    }
  }

  return ordered.map((clip, i) => {
    let finalStart = Number(Math.max(0, padded[i].start).toFixed(3));
    let finalEnd = Number(Math.max(finalStart + 0.05, padded[i].end).toFixed(3));
    if (sceneDuration && sceneDuration > 0) {
      finalEnd = Number(Math.min(sceneDuration, finalEnd).toFixed(3));
      if (finalEnd <= finalStart) {
        finalStart = Number(Math.max(0, finalEnd - 0.05).toFixed(3));
      }
    }
    return {
      ...clip,
      raw_start_sec: Number(bases[i].start.toFixed(3)),
      raw_end_sec: Number(bases[i].end.toFixed(3)),
      start_sec: finalStart,
      end_sec: finalEnd,
    };
  });
}
