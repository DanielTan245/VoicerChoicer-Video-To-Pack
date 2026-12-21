import { useRef, useState } from "react";
import { FolderInput, Plus, Trash2, Upload, X } from "lucide-react";
import { api } from "../api/client";
import { formatTimecode, type Project, type ProjectSummary } from "../types/project";

interface ProjectsDrawerProps {
  projects: ProjectSummary[];
  activeProjectId: string | null;
  onClose: () => void;
  onSelectProject: (projectId: string) => void;
  onNewProject: () => void;
  onDeleteProject: (projectId: string) => void;
  onImportedProject: (project: Project) => void;
}

export function ProjectsDrawer({
  projects,
  activeProjectId,
  onClose,
  onSelectProject,
  onNewProject,
  onDeleteProject,
  onImportedProject,
}: ProjectsDrawerProps) {
  const zipInputRef = useRef<HTMLInputElement | null>(null);
  const [folderPath, setFolderPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleImportZip = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const imported = await api.importPackZip(file);
      onImportedProject(imported);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import ZIP pack.");
    } finally {
      setBusy(false);
    }
  };

  const handleImportFolder = async () => {
    if (!folderPath.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const imported = await api.importPackFolder(folderPath.trim());
      onImportedProject(imported);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import pack folder.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer-card" onClick={(e) => e.stopPropagation()}>
        <div className="row-between">
          <div>
            <h2 className="panel-title">Workspaces &amp; Packs</h2>
            <p className="panel-subtitle">Resume a project or reopen an exported pack</p>
          </div>
          <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <button
          id="btn-new-project"
          type="button"
          className="btn btn-primary"
          onClick={() => {
            onNewProject();
            onClose();
          }}
        >
          <Plus size={15} />
          New Dub Pack Project
        </button>

        <div className="panel stack" style={{ padding: 14, background: "var(--bg-input)" }}>
          <div className="small" style={{ fontWeight: 600 }}>
            Open Existing Pack for Editing
          </div>
          {error && <div className="alert alert-error small">{error}</div>}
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
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={() => zipInputRef.current?.click()}
          >
            <Upload size={14} />
            {busy ? "Importing..." : "Import Exported Pack (.zip)"}
          </button>
          <div className="row">
            <input
              type="text"
              className="input mono small"
              placeholder="/path/to/packs_voice/My_Pack"
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy || !folderPath.trim()}
              onClick={handleImportFolder}
              title="Open local pack folder"
            >
              <FolderInput size={14} />
            </button>
          </div>
        </div>

        <div className="divider" />

        <div className="stack" style={{ flex: 1 }}>
          <div className="small muted" style={{ fontWeight: 600 }}>
            Recent Local Workspaces ({projects.length})
          </div>
          {projects.length === 0 ? (
            <p className="small muted">No saved workspaces yet.</p>
          ) : (
            projects.map((item) => {
              const active = item.id === activeProjectId;
              return (
                <div
                  key={item.id}
                  className="panel"
                  style={{
                    padding: 12,
                    background: active ? "var(--bg-elevated)" : "var(--bg-input)",
                    borderColor: active ? "var(--accent)" : "var(--border)",
                    cursor: "pointer",
                  }}
                  onClick={() => {
                    onSelectProject(item.id);
                    onClose();
                  }}
                >
                  <div className="row-between">
                    <strong style={{ fontSize: 13.5 }}>{item.name}</strong>
                    <button
                      type="button"
                      className="btn btn-ghost btn-icon btn-sm"
                      title="Delete workspace"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteProject(item.id);
                      }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                  <div className="row-wrap" style={{ marginTop: 6 }}>
                    <span className="badge">{item.source_kind}</span>
                    <span className="badge mono">{item.clip_count} clips</span>
                    {item.scene_duration !== null && (
                      <span className="badge mono">{formatTimecode(item.scene_duration)}</span>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
}
