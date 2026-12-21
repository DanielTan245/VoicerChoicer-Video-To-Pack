import { useState } from "react";
import { CheckCircle2, Cpu, KeyRound, Save, Trash2, X, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { SettingsResponse } from "../types/project";

interface SettingsModalProps {
  settings: SettingsResponse;
  onClose: () => void;
  onUpdated: (next: SettingsResponse) => void;
}

export function SettingsModal({ settings, onClose, onUpdated }: SettingsModalProps) {
  const [hfToken, setHfToken] = useState("");
  const [defaultExportDir, setDefaultExportDir] = useState(settings.default_export_dir ?? "");
  const [device, setDevice] = useState<"auto" | "cuda" | "cpu">(settings.device);
  const [whisperModel, setWhisperModel] = useState(settings.whisper_model);
  const [separatorModel, setSeparatorModel] = useState(settings.separator_model);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const next = await api.updateSettings({
        hf_token: hfToken.trim() || undefined,
        default_export_dir: defaultExportDir,
        device,
        whisper_model: whisperModel,
        separator_model: separatorModel,
      });
      onUpdated(next);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleClearToken = async () => {
    setSaving(true);
    setError(null);
    try {
      const next = await api.updateSettings({ clear_hf_token: true });
      setHfToken("");
      onUpdated(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear token.");
    } finally {
      setSaving(false);
    }
  };

  const hw = settings.hardware;

  return (
    <div className="overlay-backdrop" onClick={onClose}>
      <div
        className="modal-card stack"
        role="dialog"
        aria-modal="true"
        aria-label="Studio Settings and Hardware"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="row-between">
          <div>
            <h2 className="panel-title">Studio Settings &amp; Hardware</h2>
            <p className="panel-subtitle">
              Saved locally in <span className="mono">tmp/settings.json</span>
            </p>
          </div>
          <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        <div className="panel" style={{ padding: 14, background: "var(--bg-input)" }}>
          <div className="row-between" style={{ marginBottom: 10 }}>
            <span className="small" style={{ fontWeight: 600 }}>
              <Cpu size={13} style={{ verticalAlign: "-2px", marginRight: 6 }} />
              Environment Status
            </span>
            <span className={`badge ${hw.resolved_device === "cuda" ? "badge-teal" : ""}`}>
              {hw.cuda_available
                ? `CUDA: ${hw.cuda_device_name ?? "GPU"}`
                : "CPU Mode (CUDA not detected)"}
            </span>
          </div>
          <div className="row-wrap">
            <span className={`badge ${hw.ffmpeg_installed ? "badge-ok" : "badge-danger"}`}>
              {hw.ffmpeg_installed ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
              ffmpeg
            </span>
            <span className={`badge ${hw.audio_separator_installed ? "badge-ok" : "badge-warn"}`}>
              {hw.audio_separator_installed ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
              audio-separator
            </span>
            <span className={`badge ${hw.whisperx_installed ? "badge-ok" : "badge-warn"}`}>
              {hw.whisperx_installed ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
              WhisperX
            </span>
          </div>
          {(!hw.audio_separator_installed || !hw.whisperx_installed) && (
            <p className="small muted" style={{ margin: "10px 0 0" }}>
              To enable automated AI separation and transcription, install optional ML extras:{" "}
              <code className="mono">uv pip install -e &apos;.[ml]&apos;</code> inside{" "}
              <code className="mono">backend/</code>. Manual trimming, editing, preview, and export
              work without ML extras.
            </p>
          )}
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <div className="field">
          <label className="field-label" htmlFor="input-hf-token">
            <span>
              <KeyRound size={12} style={{ verticalAlign: "-2px", marginRight: 5 }} />
              HuggingFace Token (Optional — for pyannote speaker diarization)
            </span>
            {settings.hf_token_configured && (
              <span className="badge badge-ok mono">{settings.hf_token_preview}</span>
            )}
          </label>
          <div className="row">
            <input
              id="input-hf-token"
              type="password"
              className="input mono"
              placeholder={
                settings.hf_token_configured
                  ? "Enter new token to replace existing"
                  : "hf_xxxxxxxxxxxxxxxxxxxx"
              }
              value={hfToken}
              onChange={(e) => setHfToken(e.target.value)}
            />
            {settings.hf_token_configured && (
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={saving}
                onClick={handleClearToken}
                title="Remove saved token"
              >
                <Trash2 size={14} />
              </button>
            )}
          </div>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="input-export-dir">
            Default Local Export Folder (e.g., Choicer Voicer packs_voice path)
          </label>
          <input
            id="input-export-dir"
            type="text"
            className="input mono"
            placeholder="/path/to/TheChoicerVoicer/packs_voice"
            value={defaultExportDir}
            onChange={(e) => setDefaultExportDir(e.target.value)}
          />
        </div>

        <div className="grid-2">
          <div className="field">
            <label className="field-label" htmlFor="select-device">
              Compute Device
            </label>
            <select
              id="select-device"
              className="select"
              value={device}
              onChange={(e) => setDevice(e.target.value as "auto" | "cuda" | "cpu")}
            >
              <option value="auto">Auto ({hw.resolved_device.toUpperCase()})</option>
              <option value="cuda">CUDA GPU</option>
              <option value="cpu">CPU</option>
            </select>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="select-whisper">
              Default WhisperX Model
            </label>
            <select
              id="select-whisper"
              className="select"
              value={whisperModel}
              onChange={(e) => setWhisperModel(e.target.value)}
            >
              <option value="auto">Auto ({hw.recommended_whisper_model})</option>
              <option value="tiny">tiny (fastest)</option>
              <option value="base">base</option>
              <option value="small">small (CPU default)</option>
              <option value="medium">medium</option>
              <option value="turbo">turbo</option>
              <option value="large-v3">large-v3 (GPU default)</option>
            </select>
          </div>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="select-separator">
            Default Vocal Separator Model
          </label>
          <select
            id="select-separator"
            className="select mono"
            value={separatorModel}
            onChange={(e) => setSeparatorModel(e.target.value)}
          >
            <option value="UVR-MDX-NET-Inst_HQ_3.onnx">
              UVR-MDX-NET-Inst_HQ_3.onnx (Balanced HQ)
            </option>
            <option value="model_bs_roformer_ep_317_sdr_12.9755.ckpt">
              BS-Roformer SDR 12.97 (Best Vocal Isolation)
            </option>
            <option value="htdemucs_ft.yaml">htdemucs_ft.yaml (Demucs Fine-Tuned)</option>
          </select>
        </div>

        <div className="row-between" style={{ marginTop: 6 }}>
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button
            id="btn-save-settings"
            type="button"
            className="btn btn-primary"
            disabled={saving}
            onClick={handleSave}
          >
            <Save size={14} />
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </div>
    </div>
  );
}
