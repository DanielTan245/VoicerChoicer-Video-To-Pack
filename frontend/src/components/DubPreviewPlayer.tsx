import { useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Pause, Play, RotateCcw, Volume2, VolumeX } from "lucide-react";
import { api } from "../api/client";
import { formatTimecode, type Character, type Project } from "../types/project";

interface DubPreviewPlayerProps {
  project: Project;
}

export function DubPreviewPlayer({ project }: DubPreviewPlayerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const backingBufRef = useRef<AudioBuffer | null>(null);
  const clipBufsRef = useRef<Map<string, AudioBuffer>>(new Map());
  const activeNodesRef = useRef<AudioBufferSourceNode[]>([]);
  const rafRef = useRef<number | null>(null);
  const playOffsetRef = useRef(0);
  const playCtxStartRef = useRef(0);

  const [loadingAudio, setLoadingAudio] = useState(true);
  const [audioError, setAudioError] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [muteBacking, setMuteBacking] = useState(false);
  const [mutedCharIds, setMutedCharIds] = useState<Set<string>>(new Set());

  const sortedClips = useMemo(
    () => [...project.clips].sort((a, b) => a.start_sec - b.start_sec || a.end_sec - b.end_sec),
    [project.clips]
  );

  const charById = useMemo(() => {
    const map = new Map<string, Character>();
    for (const c of project.characters) map.set(c.id, c);
    return map;
  }, [project.characters]);

  const stopAudioNodes = () => {
    for (const node of activeNodesRef.current) {
      try {
        node.stop();
      } catch {
        // already stopped
      }
    }
    activeNodesRef.current = [];
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  };

  const hasBackingAudio = project.has_backing_stem || project.has_original_audio;

  const clipBoundsKey = useMemo(
    () => sortedClips.map((c) => `${c.id}:${c.start_sec.toFixed(3)}-${c.end_sec.toFixed(3)}`).join("|"),
    [sortedClips]
  );

  // Preload composite backing track + every sliced peak-normalized clip WAV into Web Audio buffers
  useEffect(() => {
    let cancelled = false;
    setLoadingAudio(true);
    setAudioError(null);
    stopAudioNodes();
    setIsPlaying(false);

    const loadAll = async () => {
      try {
        const ctx = audioCtxRef.current ?? new AudioContext();
        audioCtxRef.current = ctx;

        if (hasBackingAudio) {
          const res = await fetch(
            api.mediaUrl(
              project.id,
              "composite_backing",
              `u=${encodeURIComponent(project.updated_at)}&n=${sortedClips.length}`
            )
          );
          if (res.ok) {
            const arr = await res.arrayBuffer();
            backingBufRef.current = await ctx.decodeAudioData(arr);
          } else {
            backingBufRef.current = null;
          }
        } else {
          backingBufRef.current = null;
        }

        const nextMap = new Map<string, AudioBuffer>();
        await Promise.all(
          sortedClips.map(async (clip) => {
            const res = await fetch(api.clipAudioUrl(project.id, clip.id, project.updated_at));
            if (!res.ok) return;
            const arr = await res.arrayBuffer();
            const decoded = await ctx.decodeAudioData(arr);
            nextMap.set(clip.id, decoded);
          })
        );
        if (!cancelled) {
          clipBufsRef.current = nextMap;
          setLoadingAudio(false);
        }
      } catch (err) {
        if (!cancelled) {
          setAudioError(err instanceof Error ? err.message : "Could not load preview audio.");
          setLoadingAudio(false);
        }
      }
    };

    void loadAll();
    return () => {
      cancelled = true;
      stopAudioNodes();
    };
  }, [project.id, project.updated_at, hasBackingAudio, clipBoundsKey, sortedClips]);

  const startPlaybackAt = async (offsetSec: number) => {
    const ctx = audioCtxRef.current ?? new AudioContext();
    audioCtxRef.current = ctx;
    if (ctx.state === "suspended") {
      await ctx.resume();
    }
    stopAudioNodes();

    const now = ctx.currentTime + 0.04;
    playOffsetRef.current = offsetSec;
    playCtxStartRef.current = now;

    // Schedule backing track
    if (backingBufRef.current && !muteBacking && offsetSec < backingBufRef.current.duration) {
      const src = ctx.createBufferSource();
      src.buffer = backingBufRef.current;
      src.connect(ctx.destination);
      src.start(now, offsetSec);
      activeNodesRef.current.push(src);
    }

    // Schedule each unmuted voice clip at its exact dub_timestamp
    for (const clip of sortedClips) {
      if (clip.character_id && mutedCharIds.has(clip.character_id)) continue;
      const buf = clipBufsRef.current.get(clip.id);
      if (!buf) continue;

      const clipEnd = clip.start_sec + buf.duration;
      if (clipEnd <= offsetSec) continue;

      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(ctx.destination);

      if (clip.start_sec >= offsetSec) {
        src.start(now + (clip.start_sec - offsetSec), 0);
      } else {
        src.start(now, offsetSec - clip.start_sec);
      }
      activeNodesRef.current.push(src);
    }

    if (videoRef.current) {
      videoRef.current.currentTime = offsetSec;
      void videoRef.current.play().catch(() => {});
    }
    setIsPlaying(true);

    const totalDur = project.scene_duration ?? videoRef.current?.duration ?? 0;
    const tick = () => {
      const elapsed = playOffsetRef.current + Math.max(0, ctx.currentTime - playCtxStartRef.current);
      setCurrentTime(elapsed);
      if (totalDur > 0 && elapsed >= totalDur) {
        stopAudioNodes();
        videoRef.current?.pause();
        setIsPlaying(false);
        setCurrentTime(totalDur);
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const pausePlayback = () => {
    stopAudioNodes();
    videoRef.current?.pause();
    setIsPlaying(false);
  };

  const togglePlay = () => {
    if (isPlaying) {
      pausePlayback();
    } else {
      const total = project.scene_duration ?? 0;
      const startFrom = total > 0 && currentTime >= total - 0.1 ? 0 : currentTime;
      void startPlaybackAt(startFrom);
    }
  };

  const toggleMuteChar = (charId: string) => {
    setMutedCharIds((prev) => {
      const next = new Set(prev);
      if (next.has(charId)) next.delete(charId);
      else next.add(charId);
      return next;
    });
    if (isPlaying) {
      pausePlayback();
    }
  };

  const activeClip = sortedClips.find(
    (c) => currentTime >= c.start_sec && currentTime <= c.end_sec
  );
  const activeChar = activeClip?.character_id ? charById.get(activeClip.character_id) : null;
  const activeIsMuted = Boolean(activeClip?.character_id && mutedCharIds.has(activeClip.character_id));
  const totalDur = project.scene_duration ?? 0;

  return (
    <div className="panel stack">
      <div className="row-between" style={{ flexWrap: "wrap" }}>
        <div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <h3 className="panel-title">Final Dub-Mode Playback Simulator</h3>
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
                title="Original music & SFX plays between spoken clips and ducks cleanly during each voice line"
              >
                Ducked Fallback Backing
              </span>
            ) : null}
          </div>
          <p className="panel-subtitle">
            Audition the exact sliced &amp; peak-normalized clips synced over{" "}
            <code className="mono">
              _backing_track.{project.pack_info.backing_format ?? "mp3"}
            </code>
            . Mute a role to rehearse dubbing it.
          </p>
        </div>
        {loadingAudio && (
          <span className="badge">
            <Loader2 size={12} /> Loading sliced clips...
          </span>
        )}
      </div>

      {audioError && <div className="alert alert-error small">{audioError}</div>}

      <div className="video-stage">
        <video
          ref={videoRef}
          src={api.mediaUrl(project.id, "trimmed_video", `u=${project.updated_at}`)}
          muted
          playsInline
          onClick={togglePlay}
          style={{ cursor: "pointer" }}
        />
        {activeClip && (
          <div className="dub-caption-overlay">
            <div className="row-between">
              <div className="row" style={{ gap: 6 }}>
                <span
                  className="speaker-dot"
                  style={{ background: activeChar?.color ?? "#94a3b8" }}
                />
                <span className="small" style={{ fontWeight: 600 }}>
                  {activeChar?.name ?? "Unassigned"}
                </span>
                {activeIsMuted && <span className="badge badge-warn">Muted (Your Line!)</span>}
              </div>
              <span className="mono small muted">{formatTimecode(activeClip.start_sec)}</span>
            </div>
            <div className="dub-caption-text">{activeClip.caption || "(No caption)"}</div>
          </div>
        )}
      </div>

      <div className="row">
        <button
          id="btn-dub-preview-play"
          type="button"
          className="btn btn-primary btn-sm"
          disabled={loadingAudio}
          onClick={togglePlay}
        >
          {isPlaying ? <Pause size={14} /> : <Play size={14} />}
          {isPlaying ? "Pause" : "Play Dub Mix"}
        </button>
        <button
          type="button"
          className="btn btn-sm"
          disabled={loadingAudio}
          onClick={() => {
            pausePlayback();
            setCurrentTime(0);
            if (videoRef.current) videoRef.current.currentTime = 0;
          }}
          title="Restart from 00:00"
        >
          <RotateCcw size={13} />
        </button>
        <input
          type="range"
          min={0}
          max={totalDur || 1}
          step={0.05}
          value={Math.min(currentTime, totalDur || 1)}
          onChange={(e) => {
            const next = Number(e.target.value);
            setCurrentTime(next);
            if (videoRef.current) videoRef.current.currentTime = next;
            if (isPlaying) void startPlaybackAt(next);
          }}
          style={{ flex: 1, accentColor: "var(--accent)" }}
        />
        <span className="mono small muted">
          {formatTimecode(currentTime)} / {formatTimecode(totalDur)}
        </span>
      </div>

      <div className="row-wrap">
        <span className="small muted" style={{ fontWeight: 600 }}>
          Role Audio:
        </span>
        {hasBackingAudio && (
          <button
            type="button"
            className="speaker-chip"
            style={{ opacity: muteBacking ? 0.5 : 1 }}
            onClick={() => {
              setMuteBacking((m) => !m);
              if (isPlaying) pausePlayback();
            }}
          >
            {muteBacking ? <VolumeX size={12} /> : <Volume2 size={12} />}
            Backing Track
          </button>
        )}
        {project.characters.map((ch) => {
          const muted = mutedCharIds.has(ch.id);
          return (
            <button
              key={ch.id}
              type="button"
              className="speaker-chip"
              style={{ opacity: muted ? 0.48 : 1 }}
              onClick={() => toggleMuteChar(ch.id)}
              title={muted ? "Unmute character audio" : "Mute character to rehearse dubbing"}
            >
              <span className="speaker-dot" style={{ background: ch.color }} />
              {muted ? <VolumeX size={12} /> : <Volume2 size={12} />}
              {ch.name}
            </button>
          );
        })}
      </div>
    </div>
  );
}
