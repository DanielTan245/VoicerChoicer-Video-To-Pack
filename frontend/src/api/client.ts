import type {
  AuditReport,
  Character,
  ClipSegment,
  ExportFolderResponse,
  JobProgressEvent,
  MlInstallStatus,
  PackInfo,
  ProcessingConfig,
  Project,
  ProjectSummary,
  SettingsResponse,
  TrimRange,
  YouTubeMetadata,
} from "../types/project";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    const rawText = await res.text();
    if (rawText) {
      try {
        const body = JSON.parse(rawText) as { detail?: string };
        detail = body.detail ?? rawText;
      } catch {
        detail = rawText;
      }
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  // Settings & Hardware
  getSettings(): Promise<SettingsResponse> {
    return apiFetch<SettingsResponse>("/api/settings");
  },

  updateSettings(payload: {
    hf_token?: string;
    clear_hf_token?: boolean;
    default_export_dir?: string;
    device?: "auto" | "cuda" | "cpu";
    whisper_model?: string;
    separator_model?: string;
  }): Promise<SettingsResponse> {
    return apiFetch<SettingsResponse>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  startMlInstall(): Promise<MlInstallStatus> {
    return apiFetch<MlInstallStatus>("/api/settings/install-ml", {
      method: "POST",
    });
  },

  getMlInstallStatus(): Promise<MlInstallStatus> {
    return apiFetch<MlInstallStatus>("/api/settings/install-ml/status");
  },

  // Projects CRUD
  listProjects(): Promise<ProjectSummary[]> {
    return apiFetch<ProjectSummary[]>("/api/projects");
  },

  createProject(name?: string): Promise<Project> {
    return apiFetch<Project>("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || null }),
    });
  },

  getProject(projectId: string): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}`);
  },

  deleteProject(projectId: string): Promise<void> {
    return apiFetch<void>(`/api/projects/${projectId}`, { method: "DELETE" });
  },

  // Ingestion & Trim
  uploadVideo(projectId: string, file: File): Promise<Project> {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<Project>(`/api/projects/${projectId}/upload`, {
      method: "POST",
      body: form,
    });
  },

  previewYouTube(url: string): Promise<YouTubeMetadata> {
    return apiFetch<YouTubeMetadata>("/api/youtube/metadata", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
  },

  ingestYouTube(
    projectId: string,
    payload: { url: string; start_sec: number; end_sec: number | null }
  ): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/youtube`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  updateTrim(projectId: string, trim: TrimRange): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/trim`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(trim),
    });
  },

  prepareManual(projectId: string): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/prepare-manual`, {
      method: "POST",
    });
  },

  // Import existing exported pack (ZIP or local folder)
  importPackZip(file: File): Promise<Project> {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<Project>("/api/projects/import-pack-zip", {
      method: "POST",
      body: form,
    });
  },

  importPackFolder(folderPath: string): Promise<Project> {
    return apiFetch<Project>("/api/projects/import-pack-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_path: folderPath }),
    });
  },

  // Step 2 Pipeline & SSE
  startProcessing(
    projectId: string,
    processing: ProcessingConfig,
    trim?: TrimRange
  ): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/process`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ processing, trim: trim ?? null }),
    });
  },

  subscribeEvents(
    projectId: string,
    onEvent: (event: JobProgressEvent) => void,
    onError: (err: Event) => void
  ): EventSource {
    const es = new EventSource(`/api/projects/${projectId}/events`);
    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as JobProgressEvent;
        onEvent(parsed);
        if (parsed.stage === "completed" || parsed.stage === "error") {
          es.close();
        }
      } catch {
        // Ignore malformed ping frames
      }
    };
    es.onerror = (err) => {
      onError(err);
      es.close();
    };
    return es;
  },

  // Step 3 Editor & Targeted Per-Clip Fixes
  saveEditorState(
    projectId: string,
    characters: Character[],
    clips: ClipSegment[],
    clipBufferMs?: number
  ): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/editor`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        characters,
        clips,
        clip_buffer_ms: clipBufferMs ?? null,
      }),
    });
  },

  retranscribeClip(
    projectId: string,
    clipId: string,
    opts?: { language?: string | null; whisper_model?: string | null }
  ): Promise<{ clip: ClipSegment; caption: string }> {
    return apiFetch<{ clip: ClipSegment; caption: string }>(
      `/api/projects/${projectId}/clips/${clipId}/retranscribe`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(opts ?? {}),
      }
    );
  },

  snapClipSilence(
    projectId: string,
    clipId: string,
    opts?: { noise_db?: number; pad_ms?: number }
  ): Promise<{ clip: ClipSegment; trimmed_start_ms: number; trimmed_end_ms: number }> {
    return apiFetch<{ clip: ClipSegment; trimmed_start_ms: number; trimmed_end_ms: number }>(
      `/api/projects/${projectId}/clips/${clipId}/snap-silence`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(opts ?? {}),
      }
    );
  },

  // Step 4 Pack Info, Audit & Export
  updatePackInfo(
    projectId: string,
    packInfo: Pick<
      PackInfo,
      "name" | "subtitle" | "authors" | "description" | "icon_timestamp_sec" | "backing_format"
    >
  ): Promise<Project> {
    return apiFetch<Project>(`/api/projects/${projectId}/pack-info`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(packInfo),
    });
  },

  uploadIcon(projectId: string, file: File): Promise<Project> {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<Project>(`/api/projects/${projectId}/icon`, {
      method: "POST",
      body: form,
    });
  },

  getAudit(projectId: string): Promise<AuditReport> {
    return apiFetch<AuditReport>(`/api/projects/${projectId}/audit`);
  },

  async downloadZip(
    projectId: string
  ): Promise<{ filename: string; reusedOgvCache: boolean; reusedBackingCache: boolean }> {
    const res = await fetch(`/api/projects/${projectId}/export/zip`, { method: "POST" });
    if (!res.ok) {
      let detail = `Export failed (${res.status})`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    const blob = await res.blob();
    const disp = res.headers.get("Content-Disposition") ?? "";
    const match = /filename="?([^"]+)"?/.exec(disp);
    const filename = match?.[1] ?? "dub_pack.zip";
    const reusedOgvCache = res.headers.get("X-Reused-Ogv-Cache") === "true";
    const reusedBackingCache = res.headers.get("X-Reused-Backing-Cache") === "true";

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);

    return { filename, reusedOgvCache, reusedBackingCache };
  },

  exportFolder(
    projectId: string,
    payload: { target_dir?: string; folder_name?: string; overwrite?: boolean }
  ): Promise<ExportFolderResponse> {
    return apiFetch<ExportFolderResponse>(`/api/projects/${projectId}/export/folder`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  // Media URLs
  mediaUrl(
    projectId: string,
    kind:
      | "raw_video"
      | "trimmed_video"
      | "original_audio"
      | "vocals"
      | "backing"
      | "composite_backing"
      | "icon",
    query?: string
  ): string {
    return `/api/projects/${projectId}/media/${kind}${query ? `?${query}` : ""}`;
  },

  frameUrl(projectId: string, filename: string, bust?: string | number): string {
    return `/api/projects/${projectId}/frames/${filename}${bust ? `?v=${bust}` : ""}`;
  },

  clipAudioUrl(projectId: string, clipId: string, bust?: string | number): string {
    return `/api/projects/${projectId}/clips/${clipId}/audio${bust ? `?v=${bust}` : ""}`;
  },
};
