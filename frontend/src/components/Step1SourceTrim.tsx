import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Download,
  FileArchive,
  Film,
  FolderInput,
  Scissors,
  Sparkles,
  Upload,
  Youtube,
} from "lucide-react";
import { api } from "../api/client";
import { formatTimecode, type Project, type YouTubeMetadata } from "../types/project";

interface Step1SourceTrimProps {
  project: Project;
  onProjectUpdated: (next: Project) => void;
  onContinueToProcess: () => void;
  onPreparedManual: (next: Project) => void;
  onImportedPack: (next: Project) => void;
}

type SourceTab = "local" | "youtube" | "import";

export function Step1SourceTrim({
  project,
  onProjectUpdated,
  onContinueToProcess,
  onPreparedManual,
  onImportedPack,
}: Step1SourceTrimProps) {
  const [tab, setTab] = useState<SourceTab>(
    project.source.kind === "youtube" ? "youtube" : "local"
  );
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Trim state
  const [startSec, setStartSec] = useState<number>(project.trim.start_sec ?? 0);
  const [endSec, setEndSec] = useState<number>(
    project.trim.end_sec ?? project.source.media_info?.duration ?? 0
  );
  const [playhead, setPlayhead] = useState(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const zipInputRef = useRef<HTMLInputElement | null>(null);

  // YouTube state
  const [ytUrl, setYtUrl] = useState(project.source.youtube_url ?? "");
  const [ytMeta, setYtMeta] = useState<YouTubeMetadata | null>(
    project.source.youtube_url
      ? {
          url: project.source.youtube_url,
          video_id: null,
          title: project.source.youtube_title ?? "YouTube Video",
          duration: project.source.media_info?.duration ?? null,
          uploader: null,
          thumbnail: project.source.youtube_thumbnail,
        }
      : null
  );
  const [ytStart, setYtStart] = useState("0");
  const [ytEnd, setYtEnd] = useState("");
  const [ytLoading, setYtLoading] = useState(false);

  // Pack folder import state
  const [packFolderPath, setPackFolderPath] = useState("");
  const [manualBusy, setManualBusy] = useState(false);

  useEffect(() => {
    setStartSec(project.trim.start_sec ?? 0);
    setEndSec(project.trim.end_sec ?? project.source.media_info?.duration ?? 0);
  }, [project.id, project.trim.start_sec, project.trim.end_sec, project.source.media_info?.duration]);

  const totalDuration = project.source.media_info?.duration ?? 0;
  const hasRawVideo = Boolean(project.source.media_info && project.source.kind !== "imported_pack");

  const handleFileUpload = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      const updated = await api.uploadVideo(project.id, file);
      onProjectUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handlePreviewYouTube = async () => {
    if (!ytUrl.trim()) return;
    setYtLoading(true);
    setError(null);
    try {
      const meta = await api.previewYouTube(ytUrl.trim());
      setYtMeta(meta);
      setYtStart("0");
      setYtEnd(meta.duration ? String(Math.min(Math.round(meta.duration), 60)) : "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not fetch YouTube metadata.");
    } finally {
      setYtLoading(false);
    }
  };

  const handleDownloadYouTube = async () => {
    if (!ytUrl.trim()) return;
    setYtLoading(true);
    setError(null);
    try {
      const parsedStart = Math.max(0, Number(ytStart) || 0);
      const parsedEnd = ytEnd.trim() ? Number(ytEnd) : null;
      const updated = await api.ingestYouTube(project.id, {
        url: ytUrl.trim(),
        start_sec: parsedStart,
        end_sec: parsedEnd !== null && parsedEnd > parsedStart ? parsedEnd : null,
      });
      onProjectUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "YouTube download failed.");
    } finally {
      setYtLoading(false);
    }
  };

  const handleSaveTrimAndContinue = async () => {
    setError(null);
    try {
      const validEnd = endSec > startSec ? endSec : null;
      const updated = await api.updateTrim(project.id, {
        start_sec: Math.max(0, startSec),
        end_sec: validEnd,
      });
      onProjectUpdated(updated);
      onContinueToProcess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid trim bounds.");
    }
  };

  const handlePrepareManual = async () => {
    setManualBusy(true);
    setError(null);
    try {
      const validEnd = endSec > startSec ? endSec : null;
      await api.updateTrim(project.id, {
        start_sec: Math.max(0, startSec),
        end_sec: validEnd,
      });
      const ready = await api.prepareManual(project.id);
      onPreparedManual(ready);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to prepare trimmed scene.");
    } finally {
      setManualBusy(false);
    }
  };

  const handleImportZip = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      const imported = await api.importPackZip(file);
      onImportedPack(imported);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import ZIP pack.");
    } finally {
      setUploading(false);
    }
  };

  const handleImportFolder = async () => {
    if (!packFolderPath.trim()) return;
    setUploading(true);
    setError(null);
    try {
      const imported = await api.importPackFolder(packFolderPath.trim());
      onImportedPack(imported);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import local pack folder.");
    } finally {
      setUploading(false);
    }
  };

  const selectedLen = Math.max(0, (endSec || totalDuration) - startSec);
  const leftPct = totalDuration > 0 ? Math.min(100, (startSec / totalDuration) * 100) : 0;
  const widthPct =
    totalDuration > 0 ? Math.max(1, (selectedLen / totalDuration) * 100) : 100;

  return (
    <div className="two-col">
      <section className="panel stack">
        <div className="row-between" style={{ flexWrap: "wrap" }}>
          <div>
            <h2 className="panel-title">1. Load Source Video or Existing Pack</h2>
            <p className="panel-subtitle">
              Trim the exact scene first so vocal separation, WhisperX, and OGV encoding stay fast.
            </p>
          </div>
          <div className="segmented" role="tablist">
            <button
              id="tab-source-local"
              type="button"
              className={tab === "local" ? "active" : ""}
              onClick={() => setTab("local")}
            >
              <Film size={14} /> Local Video
            </button>
            <button
              id="tab-source-youtube"
              type="button"
              className={tab === "youtube" ? "active" : ""}
              onClick={() => setTab("youtube")}
            >
              <Youtube size={14} /> YouTube URL
            </button>
            <button
              id="tab-source-import"
              type="button"
              className={tab === "import" ? "active" : ""}
              onClick={() => setTab("import")}
            >
              <FileArchive size={14} /> Open Pack
            </button>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        {tab === "local" && (
          <>
            <input
              ref={fileInputRef}
              type="file"
              accept="video/*"
              style={{ display: "none" }}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleFileUpload(file);
                e.target.value = "";
              }}
            />
            {!hasRawVideo ? (
              <div
                id="video-dropzone"
                className={`dropzone ${dragging ? "dragging" : ""}`}
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  const file = e.dataTransfer.files?.[0];
                  if (file) void handleFileUpload(file);
                }}
              >
                <Upload size={28} style={{ color: "var(--accent)", marginBottom: 10 }} />
                <div style={{ fontWeight: 600, marginBottom: 4 }}>
                  {uploading ? "Uploading and probing video..." : "Drop an MP4, MKV, WebM, or MOV scene"}
                </div>
                <div className="small muted">
                  or click to browse — processed 100% locally on your machine
                </div>
              </div>
            ) : (
              <div className="stack">
                <div className="video-stage">
                  <video
                    ref={videoRef}
                    src={api.mediaUrl(project.id, "raw_video", `u=${project.updated_at}`)}
                    controls
                    onTimeUpdate={(e) => setPlayhead(e.currentTarget.currentTime)}
                  />
                </div>
                <div className="row-between">
                  <div className="row-wrap">
                    <span className="badge">{project.source.original_filename}</span>
                    {project.source.media_info?.width && (
                      <span className="badge mono">
                        {project.source.media_info.width}×{project.source.media_info.height}
                      </span>
                    )}
                    <span className="badge mono">{formatTimecode(totalDuration)}</span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Upload size={13} /> Replace Video
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {tab === "youtube" && (
          <div className="stack">
            <div className="row">
              <input
                id="input-youtube-url"
                type="url"
                className="input"
                placeholder="https://www.youtube.com/watch?v=..."
                value={ytUrl}
                onChange={(e) => setYtUrl(e.target.value)}
              />
              <button
                id="btn-fetch-youtube"
                type="button"
                className="btn"
                disabled={ytLoading || !ytUrl.trim()}
                onClick={handlePreviewYouTube}
              >
                {ytLoading ? "Loading..." : "Fetch Info"}
              </button>
            </div>

            {ytMeta && (
              <div className="panel stack" style={{ padding: 14, background: "var(--bg-input)" }}>
                <div className="row" style={{ alignItems: "flex-start" }}>
                  {ytMeta.thumbnail && (
                    <img
                      src={ytMeta.thumbnail}
                      alt={ytMeta.title}
                      style={{
                        width: 132,
                        height: 76,
                        objectFit: "cover",
                        borderRadius: 6,
                        border: "1px solid var(--border)",
                      }}
                    />
                  )}
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600 }}>{ytMeta.title}</div>
                    <div className="small muted" style={{ marginTop: 4 }}>
                      {ytMeta.uploader ? `${ytMeta.uploader} • ` : ""}
                      {ytMeta.duration ? `Full length: ${formatTimecode(ytMeta.duration)}` : ""}
                    </div>
                  </div>
                </div>

                <div className="grid-2">
                  <div className="field">
                    <label className="field-label" htmlFor="yt-start-sec">
                      Scene Start (seconds)
                    </label>
                    <input
                      id="yt-start-sec"
                      type="number"
                      min={0}
                      step={0.5}
                      className="input mono"
                      value={ytStart}
                      onChange={(e) => setYtStart(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor="yt-end-sec">
                      Scene End (seconds, blank = full)
                    </label>
                    <input
                      id="yt-end-sec"
                      type="number"
                      min={0}
                      step={0.5}
                      className="input mono"
                      value={ytEnd}
                      onChange={(e) => setYtEnd(e.target.value)}
                    />
                  </div>
                </div>

                <button
                  id="btn-download-youtube"
                  type="button"
                  className="btn btn-primary"
                  disabled={ytLoading}
                  onClick={handleDownloadYouTube}
                >
                  <Download size={14} />
                  {ytLoading
                    ? "Downloading scene via yt-dlp..."
                    : "Download Selected Scene Range (≤720p)"}
                </button>
              </div>
            )}

            {hasRawVideo && (
              <div className="video-stage">
                <video
                  ref={videoRef}
                  src={api.mediaUrl(project.id, "raw_video", `u=${project.updated_at}`)}
                  controls
                  onTimeUpdate={(e) => setPlayhead(e.currentTarget.currentTime)}
                />
              </div>
            )}
          </div>
        )}

        {tab === "import" && (
          <div className="stack">
            <input
              ref={zipInputRef}
              type="file"
              accept=".zip"
              style={{ display: "none" }}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleImportZip(file);
                e.target.value = "";
              }}
            />
            <div
              className="dropzone"
              onClick={() => zipInputRef.current?.click()}
            >
              <FileArchive size={28} style={{ color: "var(--teal)", marginBottom: 10 }} />
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                {uploading ? "Importing dub pack..." : "Open an Exported Choicer Voicer Pack (.zip)"}
              </div>
              <div className="small muted">
                Re-edit captions, character roles, clip trims, and re-export in ~1–2s using cached OGV
              </div>
            </div>

            <div className="field">
              <label className="field-label" htmlFor="import-pack-folder">
                Or open an extracted local pack folder (inside packs_voice)
              </label>
              <div className="row">
                <input
                  id="import-pack-folder"
                  type="text"
                  className="input mono"
                  placeholder="/path/to/packs_voice/My_Scene_Pack"
                  value={packFolderPath}
                  onChange={(e) => setPackFolderPath(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-teal"
                  disabled={uploading || !packFolderPath.trim()}
                  onClick={handleImportFolder}
                >
                  <FolderInput size={14} /> Open Folder
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      <aside className="panel stack">
        <div>
          <h2 className="panel-title">Scene Trim Selection</h2>
          <p className="panel-subtitle">
            Scrub the video and mark the exact start and end of the scene to dub.
          </p>
        </div>

        <div className="range-bar" aria-label="Selected scene span">
          <div
            className="range-selected"
            style={{ left: `${leftPct}%`, width: `${Math.min(100 - leftPct, widthPct)}%` }}
          />
        </div>

        <div className="row-between small muted mono">
          <span>Playhead: {formatTimecode(playhead)}</span>
          <span>Selected: {formatTimecode(selectedLen)}</span>
        </div>

        <div className="grid-2">
          <div className="field">
            <label className="field-label" htmlFor="trim-start">
              Start (sec)
            </label>
            <input
              id="trim-start"
              type="number"
              min={0}
              max={totalDuration || undefined}
              step={0.1}
              className="input mono"
              disabled={!hasRawVideo}
              value={Number(startSec.toFixed(2))}
              onChange={(e) => setStartSec(Math.max(0, Number(e.target.value) || 0))}
            />
            <button
              type="button"
              className="btn btn-sm"
              disabled={!hasRawVideo}
              onClick={() => setStartSec(Number(playhead.toFixed(2)))}
            >
              <Scissors size={12} /> Set Start to Playhead
            </button>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="trim-end">
              End (sec)
            </label>
            <input
              id="trim-end"
              type="number"
              min={0}
              max={totalDuration || undefined}
              step={0.1}
              className="input mono"
              disabled={!hasRawVideo}
              value={Number(endSec.toFixed(2))}
              onChange={(e) => setEndSec(Math.max(0, Number(e.target.value) || 0))}
            />
            <button
              type="button"
              className="btn btn-sm"
              disabled={!hasRawVideo}
              onClick={() => setEndSec(Number(playhead.toFixed(2)))}
            >
              <Scissors size={12} /> Set End to Playhead
            </button>
          </div>
        </div>

        <div className="divider" />

        <div className="stack">
          <button
            id="btn-step1-continue"
            type="button"
            className="btn btn-primary"
            disabled={!hasRawVideo || selectedLen <= 0.1}
            onClick={handleSaveTrimAndContinue}
          >
            <Sparkles size={15} />
            Continue to AI Processing
            <ArrowRight size={15} />
          </button>

          <button
            id="btn-step1-manual"
            type="button"
            className="btn"
            disabled={!hasRawVideo || selectedLen <= 0.1 || manualBusy}
            onClick={handlePrepareManual}
          >
            {manualBusy ? "Trimming scene..." : "Skip AI — Trim & Mark Clips Manually"}
          </button>
        </div>
      </aside>
    </div>
  );
}
