# Choicer Voicer Dub-Pack Studio

Turn any local video or YouTube scene into a ready-to-play **The Choicer Voicer (v0.5+ Dub Mode)** voice pack.

## Download & Install (No Coding Required)
1. Open the repository's **Releases** page on GitHub and download the installer for your OS:
   - **macOS (Apple Silicon):** `ChoicerVoicerDubPackStudio-macOS-arm64.dmg` — open the `.dmg` and drag **Choicer Voicer Dub-Pack Studio** into **Applications**. *(First launch on macOS: right-click → **Open** if Gatekeeper prompts for an unsigned app.)*
   - **Windows (x64):** `ChoicerVoicerDubPackStudio-Windows-Setup.exe` — double-click to install (no admin rights required; click **More info → Run anyway** if SmartScreen prompts).
2. Open **Choicer Voicer Dub-Pack Studio** — `ffmpeg`, `ffprobe`, and `yt-dlp` are already bundled!
3. *(Optional, for automatic AI vocal removal & transcription)* Click **Settings → Install AI Models (One-Click)** inside the app. It automatically detects NVIDIA GPUs vs CPU/Apple Silicon and sets up `audio-separator` + `WhisperX` in an isolated runtime—no Python or terminal needed.

> **Building a new release:** Push a version tag like `git tag v0.1.0 && git push origin v0.1.0` (or click **Actions → Build Desktop Installers → Run workflow** on GitHub) to automatically build fresh `.dmg` and `Setup.exe` installers.

## Docker Quick Start (One Command — No Python, Node, or FFmpeg Install Needed)
If you have [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine) installed, everything (`ffmpeg`, Python 3.11, React UI, `yt-dlp`, `audio-separator`, and `WhisperX`) builds and runs inside one container:

```bash
# 1. Clone the repository and enter the folder
git clone https://github.com/DanielTan245/VoicerChoicer-Video-To-Pack.git
cd VoicerChoicer-Video-To-Pack

# 2. Build and start (includes ffmpeg, yt-dlp, audio-separator & WhisperX)
docker compose up --build

# --- Optional variants ---
# With NVIDIA GPU acceleration (CUDA):
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build

# Custom port (default is 8765):
PORT=9000 docker compose up --build

# Lightweight build without AI packages (fast build for manual editing/export):
INSTALL_ML=false docker compose up --build
```

3. Open **`http://localhost:8765`** in your browser.
4. Next time you want to use it, just run `docker compose up` (no `--build` needed) and press `Ctrl+C` (or run `docker compose down`) to stop it.

- **Persisted data:** Projects, settings, and downloaded WhisperX/HuggingFace model weights are saved in `./tmp/` so they aren't re-downloaded on restart.
- **Direct folder exports:** Exporting to `/app/exports` (the default inside Docker) writes straight into `./exports/` on your computer. You can also edit `docker-compose.yml` to mount your game's `packs_voice` folder directly to `/app/exports`.

## Features
- **Trim-First Ingestion:** Load a local video file or inspect a YouTube URL first and download only the chosen scene range (`yt-dlp --download-sections`, capped at 720p).
- **AI Stem Separation & Alignment:** Toggleable vocal/backing separation (`audio-separator`) and forced-alignment transcription (`WhisperX`) with optional `pyannote` speaker diarization via `HF_TOKEN` (falls back gracefully to single-speaker / manual tagging).
- **WaveSurfer.js Clip & Cast Editor:** Synced video playback, switchable waveform stems (Vocals / Backing / Original), draggable splice regions, split at playhead, merge adjacent clips, add/delete clips, bulk character rename, Undo/Redo, per-clip **Re-transcribe**, **Vocals vs Original Audio** override, and **Auto-Snap Silence**.
- **Final Dub Preview, Audit & Fast Re-Export:** Audition sliced & peak-normalized clips synced over `_backing_track` with live captions and per-character mute toggles. Jump straight back to fix any flagged line, reuse cached `dub_video.ogv` & `_backing_track.ogg` for ~1–2s re-exports, download as `.zip`, export directly into `packs_voice/`, or re-import an exported pack later.

---

## How to Use the App (Step-by-Step Guide)

### Optional First-Time Setup (Settings Button)
Click **Settings** in the top-right header to check your hardware status (`ffmpeg`, `CUDA` vs `CPU`, and whether the optional AI packages are installed) and optionally configure:
1. **Default Export Folder:** Paste your game's `packs_voice` path (for example `%APPDATA%\YeahMaybe\ChoicerVoicer\game\packs_voice` on Windows) so you can export packs straight into the game with one click.
2. **HuggingFace Token (`HF_TOKEN`, optional):** Needed only if you want automatic multi-speaker detection (`pyannote/speaker-diarization-3.1`). Accept the model terms on HuggingFace and paste your token here. Without a token, the app still transcribes everything and puts all lines on `Speaker 1` for quick manual tagging.

---

### Step 1: Load a Video & Trim Your Scene
Always trim down to just the scene you want to dub (usually 15 seconds to 2 minutes) before running AI processing:

- **Local Video:** Drag and drop an `.mp4`, `.mkv`, `.webm`, or `.mov` file onto the dropzone. Scrub the video player and click **Set Start to Playhead** and **Set End to Playhead** (or type exact seconds).
- **YouTube URL:** Switch to the **YouTube URL** tab, paste a link, and click **Fetch Info** to preview the title, thumbnail, and full duration. Enter your desired **Scene Start** and **Scene End** seconds, then click **Download Selected Scene Range**—only that slice will be downloaded (capped at 720p).
- **Open Pack:** Already exported a pack before and noticed a typo or bad cut? Switch to **Open Pack** to load an existing `.zip` or `packs_voice` folder directly into Step 3.

When your scene range looks right, click **Continue to AI Processing** (or click **Skip AI — Trim & Mark Clips Manually** if you want to place lines by hand without running ML models).

---

### Step 2: Run AI Vocal Separation & Transcription
1. **Separate Vocals & Backing Track (on by default):** Removes speech to create `_backing_track.ogg` (so music and sound effects keep playing underneath your voice in-game) and isolates vocals so your voice clips score cleanly. Turn this off if your clip already has clean dialogue with no background music.
2. **Automatic Speaker Diarization:** Automatically assigns different voices to `Speaker 1`, `Speaker 2`, etc. when an `HF_TOKEN` is configured.
3. **Advanced Processing Settings (optional):** Click to customize WhisperX model size (`small` is fast on CPU; `large-v3` or `turbo` is great on an NVIDIA GPU), force a spoken language (or leave blank for auto-detect), pick a vocal separation model preset, or give a min/max speaker hint.
4. Click **Run AI Processing Pipeline** and watch the live progress tracker move through Trimming → Extracting Audio → Separating Vocals → Transcribing → Aligning/Diarizing → Capturing Cue Frames. When finished, click **Open Clip Editor**.

---

### Step 3: Edit Splices, Captions & Characters
This is your studio workspace for polishing every line before exporting:

- **Playback & Waveform:** Press **`Space`** (or click **Play**) to watch the video synced with the `WaveSurfer.js` waveform. Use the track tabs to solo **Isolated Vocals**, **Backing Track**, or **Original Mix**, and adjust the **Zoom** slider for precision cuts.
- **Adjusting Splices:**
  - Drag the left or right edge of any colored region on the waveform to tighten where a line starts and ends, or edit **Start (s)** / **End (s)** directly in the Clip Inspector.
  - **Too long (`>6s` warning)?** Place the playhead at a natural pause and click **Split at Playhead** to break it into two shorter, easier-to-dub lines. (Clips over `60s` are blocked by the game engine.)
  - **Cut too small?** Select the first clip and click **Merge Next**.
  - **Missed a line?** Move the playhead where the line starts and click **Add Clip**.
  - **Undo / Redo:** Press **`Ctrl+Z`** / **`Ctrl+Y`** (or use the toolbar buttons) at any time.
- **Targeted Per-Clip Fixes:**
  - **Caption inaccurate after re-splicing?** Edit the text directly in the **Caption** box, or click **Re-transcribe Clip** to re-run WhisperX on *just* that single slice.
  - **Dead air at the start or end?** Click **Auto-Snap Silence** to tighten leading/trailing silence automatically.
  - **Soft whisper or shout got clipped by vocal separation?** Change **Clip Audio Source** for just that one clip from *Isolated Vocals* to *Original Audio*.
  - **Background/non-standalone line?** Check **Dub Mode Only** (`dub_only=true`) so it only appears in Dub Mode and not standard voice-pack rounds.
- **Naming Characters (Cast):** Click any colored speaker chip under **Cast / Speaker Roles** (e.g., `Speaker 1`) to rename that character across **every** line at once. You can also add new characters and reassign individual lines using the **Character Role** dropdown.

Click **Preview & Export** when you're happy with your lines.

---

### Step 4: Preview, Audit & Export Your Dub Pack
1. **Final Dub-Mode Playback Simulator:** Click **Play Dub Mix** to watch the scene using the *exact* sliced, peak-normalized clips synced over `_backing_track` with live captions. Click any character's speaker chip under **Role Audio** to mute their voice and hear what it will feel like to dub their lines over the backing track.
2. **Pack Audit Checklist:** Review any errors (red, must fix) or warnings (amber, e.g. clips >6s, empty captions, overlapping lines). Click **Fix in Editor** on any item to jump straight back to Step 3 focused on that exact clip.
3. **Pack Metadata & Icon:** Fill in the **Pack Name**, **Subtitle**, **Author(s)**, and **Description** (`_pack_info.ini`). Drag the **Pack Icon** slider to pick a scene frame for `_icon.png`, or click **Upload Custom Icon**.
4. **Export:**
   - Click **Download Dub Pack (.zip)** to save a ready-to-share archive, **or**
   - Enter your game's `packs_voice` folder and click **Export** to write the pack folder directly into the game.

### Playing Your Pack in *The Choicer Voicer*
1. If you downloaded a `.zip`, extract the pack folder into your game's `packs_voice` directory (accessible from the game's main menu, or typically `%APPDATA%\YeahMaybe\ChoicerVoicer\game\packs_voice` on Windows).
2. Restart *The Choicer Voicer*, select **Dub Mode**, and pick your new pack.

### Fixing Issues Later (Fast Re-Export)
- **From a Recent Workspace:** Click **Projects** in the top-right header to reopen any saved project, tweak a splice or caption in Step 3, and export again. Because `dub_video.ogv` and `_backing_track.ogg` are cached, re-exports finish in **~1–2 seconds**.
- **From an Exported Pack:** Click **Projects → Import Exported Pack (.zip)** (or enter the local pack folder path) to reopen any previously exported pack for caption, role, or inward trim edits.

---

## Local Installation & Developer Quick Start

### Prerequisites
- Python **3.11+**
- Node.js **20+**
- `ffmpeg` and `ffprobe` installed on `PATH`

### 1. Backend (FastAPI)
```bash
cd backend
cp .env.example .env  # optional: set HF_TOKEN and DEFAULT_EXPORT_DIR
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"

# Optional heavy ML dependencies (audio-separator + WhisperX):
# Required for Step 2 AI vocal separation, auto-transcription, diarization, and Re-transcribe Clip
uv pip install --python .venv/bin/python -e ".[ml]"

.venv/bin/uvicorn dubpack.main:app --reload --port 8000
```

### 2. Frontend (React + Vite + WaveSurfer.js)
```bash
cd frontend
npm install
npm run dev
```

Open the studio in your browser at `http://localhost:5173`.

### 3. Tests & Linting
```bash
cd backend
.venv/bin/pytest -v
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
```
