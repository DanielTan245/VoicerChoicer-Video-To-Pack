import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Play,
  Settings,
  SlidersHorizontal,
} from "lucide-react";
import { api } from "../api/client";
import type {
  JobProgressEvent,
  ProcessingConfig,
  Project,
  SettingsResponse,
} from "../types/project";

interface Step2ProcessingProps {
  project: Project;
  settings: SettingsResponse | null;
  onProjectUpdated: (next: Project) => void;
  onOpenSettings: () => void;
  onContinueToEditor: () => void;
}

const STAGES: { key: JobProgressEvent["stage"]; label: string }[] = [
  { key: "trimming", label: "Trim video to selected scene range" },
  { key: "extracting_audio", label: "Extract lossless PCM WAV audio" },
  { key: "separating_vocals", label: "Separate vocals & backing stem (audio-separator)" },
  { key: "transcribing", label: "Transcribe speech (WhisperX)" },
  { key: "aligning_diarizing", label: "Force-align words & speaker diarization" },
  { key: "extracting_frames", label: "Capture midpoint cue frames" },
];

export function Step2Processing({
  project,
  settings,
  onProjectUpdated,
  onOpenSettings,
  onContinueToEditor,
}: Step2ProcessingProps) {
  const [config, setConfig] = useState<ProcessingConfig>(project.processing);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [running, setRunning] = useState(project.status === "processing");
  const [events, setEvents] = useState<JobProgressEvent[]>([]);
  const [error, setError] = useState<string | null>(project.error_message);
  const eventSourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    setConfig(project.processing);
  }, [project.id]);

  useEffect(() => {
    return () => {
      eventSourceRef.current?.close();
    };
  }, []);

  const connectStream = (projectId: string) => {
    eventSourceRef.current?.close();
    eventSourceRef.current = api.subscribeEvents(
      projectId,
      (ev) => {
        setEvents((prev) => [...prev, ev]);
        if (ev.stage === "completed") {
          setRunning(false);
          setError(null);
          void api.getProject(projectId).then((fresh) => {
            onProjectUpdated(fresh);
          });
        } else if (ev.stage === "error") {
          setRunning(false);
          setError(ev.detail || ev.message);
          void api.getProject(projectId).then(onProjectUpdated);
        }
      },
      () => {
        setRunning(false);
      }
    );
  };

  const handleStart = async () => {
    setError(null);
    setEvents([]);
    setRunning(true);
    try {
      const updated = await api.startProcessing(project.id, config, project.trim);
      onProjectUpdated(updated);
      connectStream(project.id);
    } catch (err) {
      setRunning(false);
      setError(err instanceof Error ? err.message : "Failed to start processing.");
    }
  };

  const handleSkipAi = async () => {
    setError(null);
    setRunning(true);
    try {
      const ready = await api.prepareManual(project.id);
      onProjectUpdated(ready);
      onContinueToEditor();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Manual preparation failed.");
    } finally {
      setRunning(false);
    }
  };

  const latest = events[events.length - 1] ?? null;
  const progressPct = Math.round((latest?.progress ?? (project.status === "ready" ? 1 : 0)) * 100);
  const completedStages = new Set(events.map((e) => e.stage));
  const hw = settings?.hardware;
  const mlMissing = hw && (!hw.whisperx_installed || (config.separate_vocals && !hw.audio_separator_installed));

  return (
    <div className="two-col">
      <section className="panel stack">
        <div>
          <h2 className="panel-title">2. AI Vocal Separation &amp; Transcription</h2>
          <p className="panel-subtitle">
            Isolate dialogue for clean scoring, extract the backing track, and align every spoken line.
          </p>
        </div>

        {mlMissing && (
          <div className="alert alert-warn" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <div className="row" style={{ alignItems: "flex-start" }}>
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>AI packages are not installed yet.</strong>
                <div className="small" style={{ marginTop: 4 }}>
                  Click <strong>Install AI Models</strong> in Settings for one-click setup, or click{" "}
                  <strong>Skip AI &amp; Mark Manually</strong> below.
                </div>
              </div>
            </div>
            <button type="button" className="btn btn-teal btn-sm" onClick={onOpenSettings}>
              <Settings size={13} /> Install AI Models
            </button>
          </div>
        )}

        <div className="switch-row">
          <div>
            <div style={{ fontWeight: 500 }}>Separate Vocals &amp; Backing Track</div>
            <div className="small muted">
              Produces <code className="mono">_backing_track.mp3</code> with dialogue removed and
              non-clip SFX restored (if turned off, exports a ducked fallback track instead)
            </div>
          </div>
          <input
            id="toggle-separate-vocals"
            type="checkbox"
            checked={config.separate_vocals}
            disabled={running}
            onChange={(e) => setConfig({ ...config, separate_vocals: e.target.checked })}
          />
        </div>

        <div className="switch-row">
          <div>
            <div className="row" style={{ gap: 8 }}>
              <span style={{ fontWeight: 500 }}>Automatic Speaker Diarization (pyannote)</span>
              {settings?.hf_token_configured ? (
                <span className="badge badge-ok">HF Token Ready</span>
              ) : (
                <span className="badge badge-warn">No HF Token — Single Speaker Fallback</span>
              )}
            </div>
            <div className="small muted">
              Automatically groups lines by speaker when a HuggingFace token is configured in Settings
            </div>
          </div>
          <div className="row">
            {!settings?.hf_token_configured && (
              <button type="button" className="btn btn-sm" onClick={onOpenSettings}>
                <Settings size={12} /> Add Token
              </button>
            )}
            <input
              id="toggle-diarization"
              type="checkbox"
              checked={config.enable_diarization}
              disabled={running}
              onChange={(e) => setConfig({ ...config, enable_diarization: e.target.checked })}
            />
          </div>
        </div>

        <div className="switch-row">
          <div>
            <label htmlFor="input-clip-buffer-ms" style={{ fontWeight: 500 }}>
              Clip Edge Buffer (ms) — Optional
            </label>
            <div className="small muted">
              Pads both ends of each AI-detected clip by ±ms so cuts aren&apos;t abrupt (clamped
              automatically so adjacent clips never overlap; set 0 for exact WhisperX cuts)
            </div>
          </div>
          <div className="row" style={{ gap: 6, flexShrink: 0 }}>
            <input
              id="input-clip-buffer-ms"
              type="number"
              min={0}
              max={2000}
              step={25}
              className="input mono small"
              style={{ width: 92 }}
              disabled={running}
              value={config.clip_buffer_ms ?? 150}
              onChange={(e) =>
                setConfig({
                  ...config,
                  clip_buffer_ms: Math.max(0, Math.min(2000, Number(e.target.value) || 0)),
                })
              }
            />
            <span className="small muted mono">ms</span>
          </div>
        </div>

        <div>
          <button
            id="btn-toggle-advanced"
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setShowAdvanced((v) => !v)}
          >
            <SlidersHorizontal size={13} />
            Advanced Processing Settings
            {showAdvanced ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>

          {showAdvanced && (
            <div
              className="panel stack"
              style={{ marginTop: 10, padding: 14, background: "var(--bg-input)" }}
            >
              <div className="grid-2">
                <div className="field">
                  <label className="field-label" htmlFor="adv-whisper-model">
                    WhisperX Model Size
                  </label>
                  <select
                    id="adv-whisper-model"
                    className="select"
                    disabled={running}
                    value={config.whisper_model}
                    onChange={(e) => setConfig({ ...config, whisper_model: e.target.value })}
                  >
                    <option value="auto">
                      Auto ({hw?.recommended_whisper_model ?? "small"})
                    </option>
                    <option value="tiny">tiny</option>
                    <option value="base">base</option>
                    <option value="small">small</option>
                    <option value="medium">medium</option>
                    <option value="turbo">turbo</option>
                    <option value="large-v3">large-v3</option>
                  </select>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="adv-language">
                    Spoken Language (blank = auto-detect)
                  </label>
                  <input
                    id="adv-language"
                    type="text"
                    className="input mono"
                    placeholder="auto (or en, ja, es, fr...)"
                    disabled={running}
                    value={config.language ?? ""}
                    onChange={(e) =>
                      setConfig({ ...config, language: e.target.value.trim() || null })
                    }
                  />
                </div>
              </div>

              <div className="field">
                <label className="field-label" htmlFor="adv-separator-model">
                  Vocal Separator Model Preset
                </label>
                <select
                  id="adv-separator-model"
                  className="select mono"
                  disabled={running || !config.separate_vocals}
                  value={config.separator_model}
                  onChange={(e) => setConfig({ ...config, separator_model: e.target.value })}
                >
                  <option value="UVR-MDX-NET-Inst_HQ_3.onnx">
                    UVR-MDX-NET-Inst_HQ_3.onnx (Balanced HQ)
                  </option>
                  <option value="model_bs_roformer_ep_317_sdr_12.9755.ckpt">
                    BS-Roformer SDR 12.97 (Highest Quality)
                  </option>
                  <option value="htdemucs_ft.yaml">htdemucs_ft.yaml (Demucs Fine-Tuned)</option>
                </select>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label className="field-label" htmlFor="adv-min-speakers">
                    Min Speakers Hint (optional)
                  </label>
                  <input
                    id="adv-min-speakers"
                    type="number"
                    min={1}
                    max={12}
                    className="input mono"
                    disabled={running || !config.enable_diarization}
                    value={config.min_speakers ?? ""}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        min_speakers: e.target.value ? Number(e.target.value) : null,
                      })
                    }
                  />
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="adv-max-speakers">
                    Max Speakers Hint (optional)
                  </label>
                  <input
                    id="adv-max-speakers"
                    type="number"
                    min={1}
                    max={12}
                    className="input mono"
                    disabled={running || !config.enable_diarization}
                    value={config.max_speakers ?? ""}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        max_speakers: e.target.value ? Number(e.target.value) : null,
                      })
                    }
                  />
                </div>
              </div>
            </div>
          )}
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <div className="row-wrap">
          <button
            id="btn-run-pipeline"
            type="button"
            className="btn btn-primary"
            disabled={running}
            onClick={handleStart}
          >
            {running ? <Loader2 size={15} className="spin" /> : <Play size={15} />}
            {running ? "Processing Scene..." : "Run AI Processing Pipeline"}
          </button>

          <button
            id="btn-skip-ai"
            type="button"
            className="btn"
            disabled={running}
            onClick={handleSkipAi}
          >
            Skip AI &amp; Mark Manually
          </button>

          {project.status === "ready" && !running && (
            <button
              id="btn-step2-next"
              type="button"
              className="btn btn-teal"
              onClick={onContinueToEditor}
            >
              Open Clip Editor
              <ArrowRight size={15} />
            </button>
          )}
        </div>
      </section>

      <aside className="panel stack">
        <div className="row-between">
          <div>
            <h2 className="panel-title">Live Pipeline Progress</h2>
            <p className="panel-subtitle">
              {latest ? latest.message : "Ready to process trimmed scene"}
            </p>
          </div>
          <span className="badge mono">{progressPct}%</span>
        </div>

        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${progressPct}%` }} />
        </div>

        <div className="stage-list">
          {STAGES.map((stage) => {
            if (stage.key === "separating_vocals" && !config.separate_vocals) {
              return (
                <div key={stage.key} className="stage-row muted" style={{ opacity: 0.55 }}>
                  <span>{stage.label}</span>
                  <span className="badge">Skipped</span>
                </div>
              );
            }
            const isCurrent = latest?.stage === stage.key && running;
            const isDone =
              completedStages.has("completed") ||
              (completedStages.has(stage.key) && latest?.stage !== stage.key) ||
              (project.status === "ready" && events.length === 0);

            return (
              <div
                key={stage.key}
                className={`stage-row ${isCurrent ? "active" : ""} ${isDone ? "done" : ""}`}
              >
                <span>{stage.label}</span>
                {isCurrent ? (
                  <span className="badge badge-warn">Running</span>
                ) : isDone ? (
                  <CheckCircle2 size={16} style={{ color: "var(--ok)" }} />
                ) : (
                  <span className="small muted">Pending</span>
                )}
              </div>
            );
          })}
        </div>
      </aside>
    </div>
  );
}
