import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import RegionsPlugin, { type Region } from "wavesurfer.js/dist/plugins/regions.esm.js";
import TimelinePlugin from "wavesurfer.js/dist/plugins/timeline.esm.js";
import {
  AlertTriangle,
  ArrowRight,
  Combine,
  Loader2,
  Pause,
  Play,
  Plus,
  Redo2,
  RefreshCw,
  Save,
  Scissors,
  Trash2,
  Undo2,
  Users,
  Volume2,
  Wand2,
} from "lucide-react";
import { api } from "../api/client";
import { useUndoRedo } from "../hooks/useUndoRedo";
import {
  applyClipBuffer,
  formatTimecode,
  SPEAKER_COLORS,
  type Character,
  type ClipSegment,
  type Project,
} from "../types/project";

interface Step3EditorProps {
  project: Project;
  focusClipId: string | null;
  onClearFocusClip: () => void;
  onProjectUpdated: (next: Project) => void;
  onContinueToExport: () => void;
}

interface EditorSnapshot {
  characters: Character[];
  clips: ClipSegment[];
}

type AudioTrackKind = "vocals" | "backing" | "original_audio";

function hexToRgba(hex: string, alpha: number): string {
  const clean = hex.replace("#", "");
  const r = parseInt(clean.slice(0, 2), 16) || 56;
  const g = parseInt(clean.slice(2, 4), 16) || 189;
  const b = parseInt(clean.slice(4, 6), 16) || 248;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function makeLocalId(): string {
  return Math.random().toString(16).slice(2, 14);
}

export function Step3Editor({
  project,
  focusClipId,
  onClearFocusClip,
  onProjectUpdated,
  onContinueToExport,
}: Step3EditorProps) {
  const {
    state: editor,
    set: setEditor,
    reset: resetEditor,
    undo,
    redo,
    canUndo,
    canRedo,
  } = useUndoRedo<EditorSnapshot>({
    characters: project.characters,
    clips: project.clips,
  });

  const [selectedClipId, setSelectedClipId] = useState<string | null>(
    focusClipId ?? project.clips[0]?.id ?? null
  );
  const [activeTrack, setActiveTrack] = useState<AudioTrackKind>(
    project.has_vocals_stem ? "vocals" : "original_audio"
  );
  const [zoom, setZoom] = useState(60);
  const [bufferMs, setBufferMs] = useState<number>(project.processing.clip_buffer_ms ?? 150);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [clipActionBusy, setClipActionBusy] = useState<"retranscribe" | "snap" | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Character editing state
  const [editingCharId, setEditingCharId] = useState<string | null>(null);
  const [editingCharName, setEditingCharName] = useState("");
  const [newCharName, setNewCharName] = useState("");

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const waveContainerRef = useRef<HTMLDivElement | null>(null);
  const timelineContainerRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const regionsRef = useRef<RegionsPlugin | null>(null);
  const syncingRegionsRef = useRef(false);
  const playStopAtRef = useRef<number | null>(null);

  // Reset undo history when switching projects
  useEffect(() => {
    resetEditor({ characters: project.characters, clips: project.clips });
    setBufferMs(project.processing.clip_buffer_ms ?? 150);
    setDirty(false);
    setActiveTrack(project.has_vocals_stem ? "vocals" : "original_audio");
    setSelectedClipId((prev) =>
      project.clips.some((c) => c.id === prev) ? prev : (project.clips[0]?.id ?? null)
    );
  }, [project.id]);

  // Handle jump-from-Step-4 deep focus on a specific clip
  useEffect(() => {
    if (!focusClipId) return;
    const target = editor.clips.find((c) => c.id === focusClipId);
    if (target) {
      setSelectedClipId(target.id);
      if (wsRef.current) {
        wsRef.current.setTime(target.start_sec);
      }
      if (videoRef.current) {
        videoRef.current.currentTime = target.start_sec;
      }
    }
    onClearFocusClip();
  }, [focusClipId, editor.clips, onClearFocusClip]);

  const sortedClips = useMemo(
    () => [...editor.clips].sort((a, b) => a.start_sec - b.start_sec || a.end_sec - b.end_sec),
    [editor.clips]
  );

  const charById = useMemo(() => {
    const map = new Map<string, Character>();
    for (const c of editor.characters) map.set(c.id, c);
    return map;
  }, [editor.characters]);

  const selectedClip = useMemo(
    () => sortedClips.find((c) => c.id === selectedClipId) ?? null,
    [sortedClips, selectedClipId]
  );

  const activeCaptionClip = useMemo(
    () =>
      sortedClips.find((c) => currentTime >= c.start_sec && currentTime <= c.end_sec) ?? null,
    [sortedClips, currentTime]
  );

  const commitEditor = useCallback(
    (updater: (prev: EditorSnapshot) => EditorSnapshot) => {
      setEditor(updater);
      setDirty(true);
    },
    [setEditor]
  );

  // Keyboard shortcuts: Ctrl+Z / Ctrl+Y / Space
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.tagName === "SELECT";

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) {
          redo();
        } else {
          undo();
        }
        setDirty(true);
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        redo();
        setDirty(true);
        return;
      }
      if (!inInput && e.code === "Space") {
        e.preventDefault();
        wsRef.current?.playPause();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [undo, redo]);

  // Initialize WaveSurfer whenever project or activeTrack changes
  useEffect(() => {
    if (!waveContainerRef.current || !timelineContainerRef.current) return;

    const prevTime = wsRef.current?.getCurrentTime() ?? 0;
    wsRef.current?.destroy();

    const regions = RegionsPlugin.create();
    const timeline = TimelinePlugin.create({
      container: timelineContainerRef.current,
      primaryLabelInterval: 5,
      secondaryLabelInterval: 1,
      style: { fontSize: "11px", color: "#9aa6b5", fontFamily: "JetBrains Mono, monospace" },
    });

    const waveColor =
      activeTrack === "vocals"
        ? "#38bdf8"
        : activeTrack === "backing"
          ? "#14b8a6"
          : "#94a3b8";

    const ws = WaveSurfer.create({
      container: waveContainerRef.current,
      height: 112,
      waveColor,
      progressColor: "#f59e0b",
      cursorColor: "#fbbf24",
      cursorWidth: 2,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      minPxPerSec: zoom,
      autoScroll: true,
      autoCenter: true,
      plugins: [regions, timeline],
      url: api.mediaUrl(project.id, activeTrack, `u=${project.updated_at}`),
    });

    wsRef.current = ws;
    regionsRef.current = regions;

    ws.on("ready", () => {
      if (prevTime > 0 && prevTime < ws.getDuration()) {
        ws.setTime(prevTime);
      }
    });

    ws.on("play", () => {
      setIsPlaying(true);
      if (videoRef.current) {
        videoRef.current.currentTime = ws.getCurrentTime();
        void videoRef.current.play().catch(() => {});
      }
    });

    ws.on("pause", () => {
      setIsPlaying(false);
      playStopAtRef.current = null;
      videoRef.current?.pause();
    });

    ws.on("timeupdate", (time) => {
      setCurrentTime(time);
      if (playStopAtRef.current !== null && time >= playStopAtRef.current) {
        playStopAtRef.current = null;
        ws.pause();
      }
      if (videoRef.current && Math.abs(videoRef.current.currentTime - time) > 0.14) {
        videoRef.current.currentTime = time;
      }
    });

    ws.on("seeking", (time) => {
      setCurrentTime(time);
      if (videoRef.current) {
        videoRef.current.currentTime = time;
      }
    });

    regions.on("region-clicked", (region: Region, e: MouseEvent) => {
      e.stopPropagation();
      setSelectedClipId(region.id);
      ws.setTime(region.start);
      if (videoRef.current) {
        videoRef.current.currentTime = region.start;
      }
    });

    regions.on("region-updated", (region: Region) => {
      if (syncingRegionsRef.current) return;
      const start = Math.max(0, Number(region.start.toFixed(3)));
      const end = Math.max(start + 0.08, Number(region.end.toFixed(3)));
      setSelectedClipId(region.id);
      commitEditor((prev) => ({
        ...prev,
        clips: prev.clips.map((c) =>
          c.id === region.id
            ? { ...c, start_sec: start, end_sec: end, raw_start_sec: start, raw_end_sec: end }
            : c
        ),
      }));
    });

    return () => {
      ws.destroy();
      wsRef.current = null;
      regionsRef.current = null;
    };
  }, [project.id, activeTrack]);

  // Apply zoom changes smoothly
  useEffect(() => {
    try {
      wsRef.current?.zoom(zoom);
    } catch {
      // WaveSurfer zoom throws if audio hasn't finished decoding yet
    }
  }, [zoom]);

  // Synchronize WaveSurfer regions whenever clips/characters/selection change
  useEffect(() => {
    const regions = regionsRef.current;
    if (!regions) return;

    syncingRegionsRef.current = true;
    regions.clearRegions();
    for (const clip of sortedClips) {
      const char = clip.character_id ? charById.get(clip.character_id) : null;
      const hex = char?.color ?? "#94a3b8";
      const isSelected = clip.id === selectedClipId;
      regions.addRegion({
        id: clip.id,
        start: clip.start_sec,
        end: clip.end_sec,
        color: hexToRgba(hex, isSelected ? 0.36 : 0.18),
        drag: true,
        resize: true,
        content: char ? `${char.name}` : "Line",
      });
    }
    syncingRegionsRef.current = false;
  }, [sortedClips, charById, selectedClipId, activeTrack]);

  const handleSave = async (): Promise<Project | null> => {
    setSaving(true);
    setError(null);
    try {
      const clampedBuffer = Math.max(0, Math.min(2000, Math.round(bufferMs) || 0));
      const updated = await api.saveEditorState(
        project.id,
        editor.characters,
        sortedClips,
        clampedBuffer
      );
      onProjectUpdated(updated);
      setDirty(false);
      setStatusMessage("Saved clip boundaries & cast.");
      return updated;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save edits.");
      return null;
    } finally {
      setSaving(false);
    }
  };

  const handleApplyBuffer = () => {
    const clampedMs = Math.max(0, Math.min(2000, Math.round(bufferMs) || 0));
    setBufferMs(clampedMs);
    const dur = project.scene_duration ?? wsRef.current?.getDuration() ?? null;
    commitEditor((prev) => ({
      ...prev,
      clips: applyClipBuffer(prev.clips, clampedMs, dur),
    }));
    setStatusMessage(
      clampedMs > 0
        ? `Applied ±${clampedMs} ms clip edge buffer (clamped at midpoints to prevent overlaps).`
        : "Reset all clips to exact unbuffered bounds (0 ms)."
    );
  };

  const handlePlaySelectedClip = () => {
    if (!selectedClip || !wsRef.current) return;
    playStopAtRef.current = selectedClip.end_sec;
    wsRef.current.setTime(selectedClip.start_sec);
    void wsRef.current.play();
  };

  const handleAddClipAtPlayhead = () => {
    const dur = project.scene_duration ?? wsRef.current?.getDuration() ?? 10;
    const start = Math.max(0, Number(currentTime.toFixed(3)));
    const end = Math.min(dur, Number((start + 2.0).toFixed(3)));
    if (end - start < 0.1) return;

    const newClip: ClipSegment = {
      id: makeLocalId(),
      start_sec: start,
      end_sec: end,
      raw_start_sec: start,
      raw_end_sec: end,
      caption: "",
      character_id: editor.characters[0]?.id ?? null,
      dub_only: false,
      audio_source: project.has_vocals_stem ? "vocals" : "original",
      imported_wav_filename: null,
      thumbnail_filename: null,
    };
    commitEditor((prev) => ({ ...prev, clips: [...prev.clips, newClip] }));
    setSelectedClipId(newClip.id);
    setStatusMessage("Added new clip at playhead.");
  };

  const handleSplitAtPlayhead = () => {
    const target =
      sortedClips.find(
        (c) => currentTime > c.start_sec + 0.12 && currentTime < c.end_sec - 0.12
      ) ?? selectedClip;
    if (!target) return;

    const splitPoint =
      currentTime > target.start_sec + 0.12 && currentTime < target.end_sec - 0.12
        ? Number(currentTime.toFixed(3))
        : Number(((target.start_sec + target.end_sec) / 2).toFixed(3));

    const words = target.caption.trim().split(/\s+/).filter(Boolean);
    const midWord = Math.ceil(words.length / 2);
    const leftCaption = words.slice(0, midWord).join(" ");
    const rightCaption = words.slice(midWord).join(" ");

    const rightClip: ClipSegment = {
      ...target,
      id: makeLocalId(),
      start_sec: splitPoint,
      raw_start_sec: splitPoint,
      raw_end_sec: target.raw_end_sec ?? target.end_sec,
      caption: rightCaption,
      thumbnail_filename: null,
    };

    commitEditor((prev) => ({
      ...prev,
      clips: prev.clips.flatMap((c) =>
        c.id === target.id
          ? [
              {
                ...c,
                end_sec: splitPoint,
                raw_start_sec: c.raw_start_sec ?? c.start_sec,
                raw_end_sec: splitPoint,
                caption: leftCaption,
              },
              rightClip,
            ]
          : [c]
      ),
    }));
    setSelectedClipId(rightClip.id);
    setStatusMessage(`Split clip at ${formatTimecode(splitPoint)}.`);
  };

  const handleMergeWithNext = () => {
    if (!selectedClip) return;
    const idx = sortedClips.findIndex((c) => c.id === selectedClip.id);
    if (idx < 0 || idx >= sortedClips.length - 1) return;
    const nextClip = sortedClips[idx + 1];

    const mergedEnd = Math.max(selectedClip.end_sec, nextClip.end_sec);
    const merged: ClipSegment = {
      ...selectedClip,
      end_sec: mergedEnd,
      raw_start_sec: selectedClip.raw_start_sec ?? selectedClip.start_sec,
      raw_end_sec: Math.max(
        selectedClip.raw_end_sec ?? selectedClip.end_sec,
        nextClip.raw_end_sec ?? nextClip.end_sec
      ),
      caption: [selectedClip.caption.trim(), nextClip.caption.trim()].filter(Boolean).join(" "),
    };

    commitEditor((prev) => ({
      ...prev,
      clips: prev.clips
        .filter((c) => c.id !== nextClip.id)
        .map((c) => (c.id === selectedClip.id ? merged : c)),
    }));
    setStatusMessage("Merged selected clip with the next line.");
  };

  const handleDeleteClip = (clipId: string) => {
    commitEditor((prev) => ({
      ...prev,
      clips: prev.clips.filter((c) => c.id !== clipId),
    }));
    if (selectedClipId === clipId) {
      const remaining = sortedClips.filter((c) => c.id !== clipId);
      setSelectedClipId(remaining[0]?.id ?? null);
    }
  };

  const updateSelectedClip = (patch: Partial<ClipSegment>) => {
    if (!selectedClip) return;
    commitEditor((prev) => ({
      ...prev,
      clips: prev.clips.map((c) => (c.id === selectedClip.id ? { ...c, ...patch } : c)),
    }));
  };

  const handleAddCharacter = () => {
    const trimmed = newCharName.trim();
    if (!trimmed) return;
    const color = SPEAKER_COLORS[editor.characters.length % SPEAKER_COLORS.length];
    const nextChar: Character = { id: makeLocalId(), name: trimmed, color };
    commitEditor((prev) => ({ ...prev, characters: [...prev.characters, nextChar] }));
    setNewCharName("");
  };

  const handleRenameCharacter = (charId: string) => {
    const trimmed = editingCharName.trim();
    if (!trimmed) {
      setEditingCharId(null);
      return;
    }
    commitEditor((prev) => ({
      ...prev,
      characters: prev.characters.map((c) => (c.id === charId ? { ...c, name: trimmed } : c)),
    }));
    setEditingCharId(null);
    setStatusMessage(`Renamed character to "${trimmed}" across all clips.`);
  };

  const handleRetranscribeSelected = async () => {
    if (!selectedClip) return;
    setError(null);
    setClipActionBusy("retranscribe");
    try {
      // Persist current boundaries first so backend slices the latest trim
      if (dirty) {
        const saved = await handleSave();
        if (!saved) return;
      }
      const res = await api.retranscribeClip(project.id, selectedClip.id);
      commitEditor((prev) => ({
        ...prev,
        clips: prev.clips.map((c) =>
          c.id === selectedClip.id ? { ...c, caption: res.caption } : c
        ),
      }));
      setStatusMessage("Re-transcribed selected clip via WhisperX.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-transcription failed.");
    } finally {
      setClipActionBusy(null);
    }
  };

  const handleSnapSilenceSelected = async () => {
    if (!selectedClip) return;
    setError(null);
    setClipActionBusy("snap");
    try {
      if (dirty) {
        const saved = await handleSave();
        if (!saved) return;
      }
      const res = await api.snapClipSilence(project.id, selectedClip.id);
      commitEditor((prev) => ({
        ...prev,
        clips: prev.clips.map((c) =>
          c.id === selectedClip.id
            ? {
                ...c,
                start_sec: res.clip.start_sec,
                end_sec: res.clip.end_sec,
                raw_start_sec: res.clip.start_sec,
                raw_end_sec: res.clip.end_sec,
              }
            : c
        ),
      }));
      setStatusMessage(
        `Snapped silence (trimmed ${Math.max(0, res.trimmed_start_ms).toFixed(0)}ms start, ${Math.max(0, res.trimmed_end_ms).toFixed(0)}ms end).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Silence snap failed.");
    } finally {
      setClipActionBusy(null);
    }
  };

  const handleContinue = async () => {
    if (dirty) {
      const saved = await handleSave();
      if (!saved) return;
    }
    onContinueToExport();
  };

  const selectedDuration = selectedClip ? selectedClip.end_sec - selectedClip.start_sec : 0;

  return (
    <div className="stack">
      {error && <div className="alert alert-error">{error}</div>}

      <div className="editor-layout">
        {/* Left: Synced Video + WaveSurfer Timeline */}
        <section className="panel stack">
          <div className="row-between" style={{ flexWrap: "wrap" }}>
            <div className="row" style={{ flexWrap: "wrap" }}>
              <h2 className="panel-title">3. Waveform &amp; Splice Editor</h2>
              {project.has_backing_stem ? (
                <span
                  className="badge badge-teal"
                  title="AI-separated instrumental plays during spoken clips; original SFX & music play in all non-clip gaps"
                >
                  AI-Separated Backing
                </span>
              ) : project.has_original_audio ? (
                <span
                  className="badge badge-warn"
                  title="Original music & SFX plays between spoken clips and ducks smoothly during spoken lines"
                >
                  Ducked Fallback Backing
                </span>
              ) : null}
              {dirty && <span className="badge badge-warn">Unsaved edits</span>}
              {statusMessage && !dirty && <span className="small muted">{statusMessage}</span>}
            </div>
            <div className="row">
              <button
                type="button"
                className="btn btn-sm"
                disabled={!canUndo}
                onClick={() => {
                  undo();
                  setDirty(true);
                }}
                title="Undo (Ctrl+Z)"
              >
                <Undo2 size={14} /> Undo
              </button>
              <button
                type="button"
                className="btn btn-sm"
                disabled={!canRedo}
                onClick={() => {
                  redo();
                  setDirty(true);
                }}
                title="Redo (Ctrl+Y)"
              >
                <Redo2 size={14} /> Redo
              </button>
              <button
                id="btn-save-editor"
                type="button"
                className="btn btn-sm"
                disabled={saving || !dirty}
                onClick={() => void handleSave()}
              >
                <Save size={14} /> {saving ? "Saving..." : "Save"}
              </button>
              <button
                id="btn-step3-continue"
                type="button"
                className="btn btn-primary btn-sm"
                disabled={saving}
                onClick={() => void handleContinue()}
              >
                Preview &amp; Export <ArrowRight size={14} />
              </button>
            </div>
          </div>

          <div className="video-stage">
            <video
              ref={videoRef}
              src={api.mediaUrl(project.id, "trimmed_video", `u=${project.updated_at}`)}
              muted
              playsInline
              onClick={() => wsRef.current?.playPause()}
              style={{ cursor: "pointer" }}
            />
            {activeCaptionClip && (
              <div className="dub-caption-overlay">
                <div className="row" style={{ gap: 6 }}>
                  <span
                    className="speaker-dot"
                    style={{
                      background:
                        (activeCaptionClip.character_id &&
                          charById.get(activeCaptionClip.character_id)?.color) ||
                        "#94a3b8",
                    }}
                  />
                  <span className="small muted" style={{ fontWeight: 600 }}>
                    {(activeCaptionClip.character_id &&
                      charById.get(activeCaptionClip.character_id)?.name) ||
                      "Unassigned"}
                  </span>
                </div>
                <div className="dub-caption-text">
                  {activeCaptionClip.caption || "(No caption yet)"}
                </div>
              </div>
            )}
          </div>

          <div className="waveform-rack">
            <div className="row-between" style={{ marginBottom: 10, flexWrap: "wrap" }}>
              <div className="segmented">
                {project.has_vocals_stem && (
                  <button
                    type="button"
                    className={activeTrack === "vocals" ? "active" : ""}
                    onClick={() => setActiveTrack("vocals")}
                  >
                    Isolated Vocals
                  </button>
                )}
                {project.has_backing_stem && (
                  <button
                    type="button"
                    className={activeTrack === "backing" ? "active" : ""}
                    onClick={() => setActiveTrack("backing")}
                  >
                    Backing Track
                  </button>
                )}
                <button
                  type="button"
                  className={activeTrack === "original_audio" ? "active" : ""}
                  onClick={() => setActiveTrack("original_audio")}
                >
                  Original Mix
                </button>
              </div>

              <div className="row small muted">
                <span>Zoom</span>
                <input
                  type="range"
                  min={15}
                  max={240}
                  value={zoom}
                  onChange={(e) => setZoom(Number(e.target.value))}
                  style={{ width: 110, accentColor: "var(--accent)" }}
                />
                <span className="mono">{formatTimecode(currentTime)}</span>
              </div>
            </div>

            <div ref={timelineContainerRef} style={{ marginBottom: 6 }} />
            <div ref={waveContainerRef} />

            <div className="transport-bar">
              <div className="row-wrap">
                <button
                  id="btn-play-pause"
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => wsRef.current?.playPause()}
                >
                  {isPlaying ? <Pause size={14} /> : <Play size={14} />}
                  {isPlaying ? "Pause" : "Play"}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={!selectedClip}
                  onClick={handlePlaySelectedClip}
                >
                  <Volume2 size={14} /> Play Clip
                </button>
              </div>

              <div className="row-wrap">
                <button
                  id="btn-add-clip"
                  type="button"
                  className="btn btn-sm"
                  onClick={handleAddClipAtPlayhead}
                >
                  <Plus size={14} /> Add Clip
                </button>
                <button
                  id="btn-split-clip"
                  type="button"
                  className="btn btn-sm"
                  disabled={!selectedClip}
                  onClick={handleSplitAtPlayhead}
                >
                  <Scissors size={14} /> Split at Playhead
                </button>
                <button
                  id="btn-merge-clip"
                  type="button"
                  className="btn btn-sm"
                  disabled={
                    !selectedClip ||
                    sortedClips.findIndex((c) => c.id === selectedClip.id) >=
                      sortedClips.length - 1
                  }
                  onClick={handleMergeWithNext}
                >
                  <Combine size={14} /> Merge Next
                </button>
              </div>
            </div>

            <div
              className="row-between"
              style={{
                marginTop: 10,
                paddingTop: 10,
                borderTop: "1px solid var(--border)",
                flexWrap: "wrap",
                gap: 8,
              }}
            >
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <label
                  htmlFor="input-editor-buffer-ms"
                  className="small muted"
                  style={{ fontWeight: 600 }}
                >
                  Clip Edge Buffer (ms):
                </label>
                <input
                  id="input-editor-buffer-ms"
                  type="number"
                  min={0}
                  max={2000}
                  step={25}
                  className="input mono small"
                  style={{ width: 92, padding: "4px 8px" }}
                  value={bufferMs}
                  onChange={(e) =>
                    setBufferMs(Math.max(0, Math.min(2000, Number(e.target.value) || 0)))
                  }
                />
                <button
                  id="btn-apply-buffer"
                  type="button"
                  className="btn btn-sm"
                  disabled={editor.clips.length === 0}
                  onClick={handleApplyBuffer}
                  title="Re-pad every clip outward from its base boundaries (clamped at midpoints so clips never overlap; Undo restores prior bounds)"
                >
                  Apply to All Clips
                </button>
              </div>
              <span className="small muted">
                Pads ±ms non-destructively (0 = exact cuts, auto-clamped between neighbors).
              </span>
            </div>
          </div>

          {/* Cast / Bulk Character Rename */}
          <div className="panel stack" style={{ padding: 14, background: "var(--bg-input)" }}>
            <div className="row-between">
              <span className="small" style={{ fontWeight: 600 }}>
                <Users size={13} style={{ verticalAlign: "-2px", marginRight: 6 }} />
                Cast / Speaker Roles (click a character to bulk-rename across all lines)
              </span>
              <div className="row">
                <input
                  type="text"
                  className="input small"
                  style={{ width: 150, padding: "5px 8px" }}
                  placeholder="New character..."
                  value={newCharName}
                  onChange={(e) => setNewCharName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleAddCharacter();
                  }}
                />
                <button type="button" className="btn btn-sm" onClick={handleAddCharacter}>
                  <Plus size={13} /> Add
                </button>
              </div>
            </div>

            <div className="row-wrap">
              {editor.characters.map((char) =>
                editingCharId === char.id ? (
                  <div key={char.id} className="row" style={{ gap: 4 }}>
                    <input
                      autoFocus
                      type="text"
                      className="input small"
                      style={{ width: 130, padding: "4px 8px" }}
                      value={editingCharName}
                      onChange={(e) => setEditingCharName(e.target.value)}
                      onBlur={() => handleRenameCharacter(char.id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") handleRenameCharacter(char.id);
                        if (e.key === "Escape") setEditingCharId(null);
                      }}
                    />
                  </div>
                ) : (
                  <button
                    key={char.id}
                    type="button"
                    className="speaker-chip"
                    onClick={() => {
                      setEditingCharId(char.id);
                      setEditingCharName(char.name);
                    }}
                    title="Click to rename this character on every clip"
                  >
                    <span className="speaker-dot" style={{ background: char.color }} />
                    <span>{char.name}</span>
                    <span className="small muted mono">
                      ({editor.clips.filter((c) => c.character_id === char.id).length})
                    </span>
                  </button>
                )
              )}
            </div>
          </div>
        </section>

        {/* Right: Selected Clip Inspector + Clip List */}
        <aside className="stack">
          <div className="panel stack">
            <div className="row-between">
              <h3 className="panel-title">Clip Inspector</h3>
              {selectedClip && (
                <div className="row">
                  {selectedDuration > 60 && (
                    <span className="badge badge-danger">
                      <AlertTriangle size={11} /> &gt;60s Limit!
                    </span>
                  )}
                  {selectedDuration > 6 && selectedDuration <= 60 && (
                    <span className="badge badge-warn">
                      <AlertTriangle size={11} /> &gt;6s (Consider splitting)
                    </span>
                  )}
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => handleDeleteClip(selectedClip.id)}
                    title="Delete clip"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              )}
            </div>

            {!selectedClip ? (
              <p className="small muted">
                Select a region on the waveform or click <strong>Add Clip</strong> to start editing.
              </p>
            ) : (
              <>
                <div className="grid-3">
                  <div className="field">
                    <label className="field-label">Start (s)</label>
                    <input
                      type="number"
                      step={0.05}
                      min={0}
                      className="input mono small"
                      value={Number(selectedClip.start_sec.toFixed(3))}
                      onChange={(e) => {
                        const val = Math.max(0, Number(e.target.value) || 0);
                        if (val < selectedClip.end_sec - 0.05) {
                          updateSelectedClip({ start_sec: val, raw_start_sec: val });
                        }
                      }}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label">End (s)</label>
                    <input
                      type="number"
                      step={0.05}
                      min={0.1}
                      className="input mono small"
                      value={Number(selectedClip.end_sec.toFixed(3))}
                      onChange={(e) => {
                        const val = Math.max(selectedClip.start_sec + 0.08, Number(e.target.value) || 0);
                        updateSelectedClip({ end_sec: val, raw_end_sec: val });
                      }}
                    />
                  </div>
                  <div className="field">
                    <label className="field-label">Length</label>
                    <div
                      className="input mono small"
                      style={{
                        color:
                          selectedDuration > 60
                            ? "var(--danger)"
                            : selectedDuration > 6
                              ? "var(--warn)"
                              : "var(--text-primary)",
                      }}
                    >
                      {selectedDuration.toFixed(2)}s
                    </div>
                  </div>
                </div>

                <div className="field">
                  <label className="field-label" htmlFor="clip-caption-input">
                    <span>Caption (shown to player when dubbing)</span>
                    <button
                      id="btn-retranscribe-clip"
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={clipActionBusy !== null}
                      onClick={() => void handleRetranscribeSelected()}
                      title="Re-run WhisperX on just this splice"
                    >
                      {clipActionBusy === "retranscribe" ? (
                        <Loader2 size={12} />
                      ) : (
                        <RefreshCw size={12} />
                      )}
                      Re-transcribe Clip
                    </button>
                  </label>
                  <textarea
                    id="clip-caption-input"
                    className="textarea"
                    placeholder="Type or re-transcribe the spoken line..."
                    value={selectedClip.caption}
                    onChange={(e) => updateSelectedClip({ caption: e.target.value })}
                  />
                </div>

                <div className="grid-2">
                  <div className="field">
                    <label className="field-label" htmlFor="clip-character-select">
                      Character Role
                    </label>
                    <select
                      id="clip-character-select"
                      className="select"
                      value={selectedClip.character_id ?? ""}
                      onChange={(e) =>
                        updateSelectedClip({ character_id: e.target.value || null })
                      }
                    >
                      <option value="">Unassigned</option>
                      {editor.characters.map((ch) => (
                        <option key={ch.id} value={ch.id}>
                          {ch.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="field">
                    <label className="field-label" htmlFor="clip-audio-source">
                      Clip Audio Source
                    </label>
                    <select
                      id="clip-audio-source"
                      className="select"
                      value={selectedClip.audio_source}
                      onChange={(e) =>
                        updateSelectedClip({
                          audio_source: e.target.value as ClipSegment["audio_source"],
                        })
                      }
                    >
                      {project.has_vocals_stem && <option value="vocals">Isolated Vocals</option>}
                      <option value="original">Original Audio</option>
                      {selectedClip.imported_wav_filename && (
                        <option value="imported_clip">Imported Clip WAV</option>
                      )}
                    </select>
                  </div>
                </div>

                <div className="row-between">
                  <label className="row small" style={{ cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={selectedClip.dub_only}
                      onChange={(e) => updateSelectedClip({ dub_only: e.target.checked })}
                      style={{ accentColor: "var(--accent)" }}
                    />
                    <span>Dub Mode Only (<code className="mono">dub_only=true</code>)</span>
                  </label>

                  <button
                    id="btn-snap-silence"
                    type="button"
                    className="btn btn-sm"
                    disabled={clipActionBusy !== null}
                    onClick={() => void handleSnapSilenceSelected()}
                    title="Auto-trim leading and trailing silence on this clip"
                  >
                    {clipActionBusy === "snap" ? <Loader2 size={13} /> : <Wand2 size={13} />}
                    Auto-Snap Silence
                  </button>
                </div>
              </>
            )}
          </div>

          <div className="panel stack">
            <div className="row-between">
              <h3 className="panel-title">Scene Lines ({sortedClips.length})</h3>
              <span className="small muted">Sorted chronologically</span>
            </div>

            <div className="clip-list">
              {sortedClips.map((clip, index) => {
                const dur = clip.end_sec - clip.start_sec;
                const char = clip.character_id ? charById.get(clip.character_id) : null;
                const isSelected = clip.id === selectedClipId;

                return (
                  <div
                    key={clip.id}
                    className={`clip-card ${isSelected ? "selected" : ""}`}
                    onClick={() => {
                      setSelectedClipId(clip.id);
                      wsRef.current?.setTime(clip.start_sec);
                      if (videoRef.current) videoRef.current.currentTime = clip.start_sec;
                    }}
                  >
                    {clip.thumbnail_filename ? (
                      <img
                        className="clip-thumb"
                        src={api.frameUrl(project.id, clip.thumbnail_filename, project.updated_at)}
                        alt={`Line ${index + 1}`}
                      />
                    ) : (
                      <div className="clip-thumb" />
                    )}

                    <div style={{ minWidth: 0 }}>
                      <div className="row-between" style={{ gap: 6 }}>
                        <div className="row" style={{ gap: 6, minWidth: 0 }}>
                          <span className="mono small muted">
                            {String(index + 1).padStart(2, "0")}
                          </span>
                          <span
                            className="speaker-dot"
                            style={{ background: char?.color ?? "#64748b" }}
                          />
                          <span
                            className="small"
                            style={{
                              fontWeight: 600,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {char?.name ?? "Unassigned"}
                          </span>
                        </div>
                        <span
                          className={`badge mono ${
                            dur > 60 ? "badge-danger" : dur > 6 ? "badge-warn" : ""
                          }`}
                        >
                          {dur.toFixed(1)}s
                        </span>
                      </div>
                      <div
                        className="small"
                        style={{
                          marginTop: 4,
                          color: clip.caption ? "var(--text-primary)" : "var(--text-muted)",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {clip.caption || "(Empty caption)"}
                      </div>
                      <div className="small muted mono" style={{ marginTop: 2 }}>
                        {formatTimecode(clip.start_sec)} → {formatTimecode(clip.end_sec)}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
