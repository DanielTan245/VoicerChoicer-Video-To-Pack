import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  FolderOutput,
  Image as ImageIcon,
  Save,
  Upload,
  Wrench,
  Zap,
} from "lucide-react";
import { api } from "../api/client";
import type { AuditReport, BackingFormat, Project, SettingsResponse } from "../types/project";
import { DubPreviewPlayer } from "./DubPreviewPlayer";

interface Step4ExportProps {
  project: Project;
  settings: SettingsResponse | null;
  onProjectUpdated: (next: Project) => void;
  onJumpToClip: (clipId: string) => void;
}

export function Step4Export({
  project,
  settings,
  onProjectUpdated,
  onJumpToClip,
}: Step4ExportProps) {
  const [audit, setAudit] = useState<AuditReport | null>(null);
  const [name, setName] = useState(project.pack_info.name);
  const [subtitle, setSubtitle] = useState(project.pack_info.subtitle);
  const [authorsText, setAuthorsText] = useState(project.pack_info.authors.join(", "));
  const [description, setDescription] = useState(project.pack_info.description);
  const [backingFormat, setBackingFormat] = useState<BackingFormat>(
    project.pack_info.backing_format ?? "mp3"
  );
  const [iconTs, setIconTs] = useState<number>(
    project.pack_info.icon_timestamp_sec ?? Math.min(1.0, (project.scene_duration ?? 2) / 2)
  );
  const [iconRevision, setIconRevision] = useState(0);

  const [targetDir, setTargetDir] = useState(settings?.default_export_dir ?? "");
  const [savingMeta, setSavingMeta] = useState(false);
  const [exportBusy, setExportBusy] = useState<"zip" | "folder" | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const iconUploadRef = useRef<HTMLInputElement | null>(null);

  const refreshAudit = async () => {
    try {
      const report = await api.getAudit(project.id);
      setAudit(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run pack audit.");
    }
  };

  useEffect(() => {
    setName(project.pack_info.name);
    setSubtitle(project.pack_info.subtitle);
    setAuthorsText(project.pack_info.authors.join(", "));
    setDescription(project.pack_info.description);
    setBackingFormat(project.pack_info.backing_format ?? "mp3");
    setIconTs(
      project.pack_info.icon_timestamp_sec ?? Math.min(1.0, (project.scene_duration ?? 2) / 2)
    );
    void refreshAudit();
  }, [project.id, project.updated_at]);

  useEffect(() => {
    if (!targetDir && settings?.default_export_dir) {
      setTargetDir(settings.default_export_dir);
    }
  }, [settings?.default_export_dir, targetDir]);

  const handleSavePackInfo = async (): Promise<boolean> => {
    setSavingMeta(true);
    setError(null);
    try {
      const updated = await api.updatePackInfo(project.id, {
        name: name.trim() || "Untitled Dub Pack",
        subtitle,
        authors: authorsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        description,
        backing_format: backingFormat,
        icon_timestamp_sec: project.pack_info.has_custom_icon ? null : iconTs,
      });
      onProjectUpdated(updated);
      setIconRevision((v) => v + 1);
      setFeedback("Saved _pack_info.ini metadata.");
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save pack metadata.");
      return false;
    } finally {
      setSavingMeta(false);
    }
  };

  const handleUploadIcon = async (file: File) => {
    setError(null);
    try {
      const updated = await api.uploadIcon(project.id, file);
      onProjectUpdated(updated);
      setIconRevision((v) => v + 1);
      setFeedback("Uploaded custom _icon.png.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload icon.");
    }
  };

  const handleDownloadZip = async () => {
    setExportBusy("zip");
    setError(null);
    setFeedback(null);
    try {
      const ok = await handleSavePackInfo();
      if (!ok) return;
      const res = await api.downloadZip(project.id);
      const cacheNote = res.reusedOgvCache ? " (reused cached dub_video.ogv)" : "";
      setFeedback(`Downloaded ${res.filename}${cacheNote}.`);
      await refreshAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ZIP export failed.");
    } finally {
      setExportBusy(null);
    }
  };

  const handleExportFolder = async () => {
    if (!targetDir.trim()) {
      setError("Enter a local destination folder (e.g. your game's packs_voice folder).");
      return;
    }
    setExportBusy("folder");
    setError(null);
    setFeedback(null);
    try {
      const ok = await handleSavePackInfo();
      if (!ok) return;
      const res = await api.exportFolder(project.id, {
        target_dir: targetDir.trim(),
        overwrite: true,
      });
      const cacheNote = res.reused_ogv_cache ? " (fast cached OGV re-export)" : "";
      setFeedback(`Exported ${res.clip_count} clips to ${res.export_path}${cacheNote}.`);
      await refreshAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Folder export failed.");
    } finally {
      setExportBusy(null);
    }
  };

  const iconQuery = project.pack_info.has_custom_icon
    ? `v=${iconRevision}`
    : `ts=${iconTs.toFixed(2)}&v=${iconRevision}`;

  return (
    <div className="two-col">
      {/* Left: Final Dub Preview + Audit Checklist */}
      <div className="stack">
        <DubPreviewPlayer project={project} />

        <section className="panel stack">
          <div className="row-between" style={{ flexWrap: "wrap" }}>
            <div>
              <h3 className="panel-title">Pack Audit Checklist</h3>
              <p className="panel-subtitle">
                Verify Choicer Voicer v0.5+ rules before exporting — jump straight back to fix any
                line.
              </p>
            </div>
            {audit && (
              <div className="row-wrap">
                {audit.can_export ? (
                  <span className="badge badge-ok">
                    <CheckCircle2 size={12} /> Ready to Export
                  </span>
                ) : (
                  <span className="badge badge-danger">
                    <AlertCircle size={12} /> {audit.error_count} Blocking Error(s)
                  </span>
                )}
                {audit.ogv_cached && (
                  <span className="badge badge-teal">
                    <Zap size={12} /> OGV Cached (~1s Re-Export)
                  </span>
                )}
              </div>
            )}
          </div>

          {!audit ? (
            <p className="small muted">Running validation...</p>
          ) : audit.issues.length === 0 ? (
            <div className="alert alert-ok">
              <CheckCircle2 size={16} />
              <span>
                All {audit.clip_count} voice clips passed validation (under 6s, non-overlapping,
                captioned, and assigned to characters).
              </span>
            </div>
          ) : (
            <div className="stack">
              {audit.issues.map((issue, idx) => (
                <div
                  key={`${issue.code}-${issue.clip_id ?? idx}`}
                  className={`alert ${issue.severity === "error" ? "alert-error" : "alert-warn"}`}
                  style={{ justifyContent: "space-between", alignItems: "center" }}
                >
                  <div className="row">
                    {issue.severity === "error" ? (
                      <AlertCircle size={16} style={{ flexShrink: 0 }} />
                    ) : (
                      <AlertTriangle size={16} style={{ flexShrink: 0 }} />
                    )}
                    <span>{issue.message}</span>
                  </div>
                  {issue.clip_id && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => onJumpToClip(issue.clip_id!)}
                    >
                      <Wrench size={12} /> Fix in Editor
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Right: _pack_info.ini, _icon.png, and Export Actions */}
      <aside className="panel stack">
        <div>
          <div className="row-between" style={{ gap: 8, flexWrap: "wrap" }}>
            <h2 className="panel-title">4. Pack Metadata &amp; Export</h2>
            {project.has_backing_stem ? (
              <span className="badge badge-teal">AI-Separated Backing</span>
            ) : project.has_original_audio ? (
              <span className="badge badge-warn">Ducked Fallback Backing</span>
            ) : null}
          </div>
          <p className="panel-subtitle">
            Generates <code className="mono">dub_video.ogv</code> (≤720p, no audio),{" "}
            <code className="mono">_backing_track.{backingFormat}</code>, peak-normalized{" "}
            <code className="mono">.wav</code> clips, <code className="mono">.ini</code> metadata,
            and <code className="mono">.jpg</code> cue frames.
          </p>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {feedback && <div className="alert alert-ok">{feedback}</div>}

        <div className="row" style={{ alignItems: "flex-start", gap: 14 }}>
          <img
            src={api.mediaUrl(project.id, "icon", iconQuery)}
            alt="Pack icon preview"
            style={{
              width: 88,
              height: 88,
              borderRadius: 10,
              objectFit: "cover",
              border: "1px solid var(--border-strong)",
              background: "#080a0d",
              flexShrink: 0,
            }}
          />
          <div className="stack" style={{ flex: 1, gap: 8 }}>
            <div className="small" style={{ fontWeight: 600 }}>
              <ImageIcon size={13} style={{ verticalAlign: "-2px", marginRight: 5 }} />
              Pack Icon (<code className="mono">_icon.png</code>)
            </div>
            <div className="row">
              <input
                type="range"
                min={0}
                max={project.scene_duration || 1}
                step={0.1}
                value={iconTs}
                onChange={(e) => {
                  setIconTs(Number(e.target.value));
                  if (project.pack_info.has_custom_icon) {
                    onProjectUpdated({
                      ...project,
                      pack_info: { ...project.pack_info, has_custom_icon: false },
                    });
                  }
                }}
                style={{ flex: 1, accentColor: "var(--accent)" }}
              />
              <span className="mono small muted">{iconTs.toFixed(1)}s</span>
            </div>
            <div>
              <input
                ref={iconUploadRef}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                style={{ display: "none" }}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleUploadIcon(file);
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => iconUploadRef.current?.click()}
              >
                <Upload size={12} /> Upload Custom Icon
              </button>
            </div>
          </div>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="pack-name">
            Pack Name
          </label>
          <input
            id="pack-name"
            type="text"
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="pack-subtitle">
            Subtitle
          </label>
          <input
            id="pack-subtitle"
            type="text"
            className="input"
            placeholder="Short tagline shown under the pack name"
            value={subtitle}
            onChange={(e) => setSubtitle(e.target.value)}
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="pack-authors">
            Author(s) (comma-separated)
          </label>
          <input
            id="pack-authors"
            type="text"
            className="input"
            placeholder="YourName"
            value={authorsText}
            onChange={(e) => setAuthorsText(e.target.value)}
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="pack-desc">
            Description
          </label>
          <textarea
            id="pack-desc"
            className="textarea"
            placeholder="Optional pack description or casting notes"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="pack-backing-format">
            Backing Track Format
          </label>
          <select
            id="pack-backing-format"
            className="select"
            value={backingFormat}
            onChange={(e) => setBackingFormat(e.target.value as BackingFormat)}
          >
            <option value="mp3">MP3 — _backing_track.mp3 (Recommended)</option>
            <option value="wav">WAV — _backing_track.wav (Lossless)</option>
            <option value="ogg">OGG — _backing_track.ogg</option>
          </select>
          <span className="small muted">
            MP3 is universally supported in The Choicer Voicer v0.5+ and keeps ZIP sizes compact.
          </span>
        </div>

        <button
          type="button"
          className="btn btn-sm"
          disabled={savingMeta}
          onClick={() => void handleSavePackInfo()}
        >
          <Save size={13} /> {savingMeta ? "Saving..." : "Save Pack Metadata"}
        </button>

        <div className="divider" />

        <div className="stack">
          <button
            id="btn-export-zip"
            type="button"
            className="btn btn-primary"
            disabled={!audit?.can_export || exportBusy !== null}
            onClick={() => void handleDownloadZip()}
          >
            <Download size={15} />
            {exportBusy === "zip" ? "Building Pack ZIP..." : "Download Dub Pack (.zip)"}
          </button>

          <div className="field">
            <label className="field-label" htmlFor="export-folder-path">
              Direct Export to Local Folder (e.g., packs_voice)
            </label>
            <div className="row">
              <input
                id="export-folder-path"
                type="text"
                className="input mono small"
                placeholder="/path/to/TheChoicerVoicer/packs_voice"
                value={targetDir}
                onChange={(e) => setTargetDir(e.target.value)}
              />
              <button
                id="btn-export-folder"
                type="button"
                className="btn btn-teal"
                disabled={!audit?.can_export || exportBusy !== null}
                onClick={() => void handleExportFolder()}
              >
                <FolderOutput size={14} />
                {exportBusy === "folder" ? "Exporting..." : "Export"}
              </button>
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}
