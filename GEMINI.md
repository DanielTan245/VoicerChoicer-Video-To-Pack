# Project Rules: Choicer Voicer Dub-Pack Generator

## 1. Tech Stack & Architecture
- **Backend:** Python 3.11+ with FastAPI (`backend/src/`). Use Pydantic v2 for all data schemas and configuration models.
- **Media & ML Pipeline:** `yt-dlp` (ingestion), `ffmpeg` via subprocess (transcoding/slicing), `audio-separator` (vocal/backing stem split), and `WhisperX` (forced-alignment transcription & speaker diarization).
- **Frontend:** React + Vite + TypeScript (`frontend/src/`), using `WaveSurfer.js` for interactive audio waveform boundary trimming.
- **Testing:** `pytest` for backend pipeline unit tests (`backend/tests/`).

## 2. Domain Constraints (The Choicer Voicer v0.5+ Format)
Every exported pack folder or ZIP must strictly conform to the game's `packs_voice` specification:
- `dub_video.ogv`: Ogg Theora video (`libtheora`), audio stripped (`-an`), capped at 720p for reasonable file size and encode speed.
- `_backing_track.(ogg|mp3|wav)`: Dialogue-removed music and SFX stem.
- Numbered voice clips (`01_LineName.wav`, `02_LineName.wav`, etc.): Uncompressed PCM WAV, normalized loudness, kept under ~6 seconds (60s hard engine limit).
- Per-clip metadata (`.txt` / `.ini`): Exact start timestamps in seconds, captions, and `dub_characters` role tags, plus optional matching frame screenshots (`.png`/`.jpg`/`.webp`).
- `_pack_info.ini`: Pack-level title, author, and icon metadata.

## 3. Coding & Repository Standards
- **Python Style:** Strict type annotations on all functions, `ruff` for linting/formatting, and `pathlib.Path` instead of `os.path`.
- **Media Handling:** Always trim videos to the user-selected start/end timestamps *before* running vocal separation, transcription, or `.ogv` transcoding.
- **Error Handling:** Validate that `ffmpeg` is installed on startup. Wrap external CLI calls (`ffmpeg`, `yt-dlp`) with clear stderr capture and descriptive exceptions.
- **Git Hygiene:** Never commit raw videos, `.ogv` exports, `.wav` clips, or ML model weights. Keep all temporary processing inside `tmp/` (gitignored).

## 4. Agent Behavior Guardrails
- Always ask before adding heavy new Python dependencies or changing the `.ini`/`.txt` exporter schema.
- When modifying media processing functions, write or update a corresponding `pytest` test using short mock audio/video fixtures.
