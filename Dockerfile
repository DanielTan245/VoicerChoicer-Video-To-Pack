# syntax=docker/dockerfile:1.7

# Stage 1: Build the React + Vite + WaveSurfer.js frontend once
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.11 runtime with ffmpeg, yt-dlp, FastAPI, and optional ML packages
FROM python:3.11-slim AS runtime

ARG INSTALL_ML=true
ARG TORCH_INDEX_URL=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DUBPACK_STATIC_DIR=/app/frontend/dist \
    DUBPACK_APP_DATA_DIR=/app/tmp \
    HF_HOME=/app/tmp/hf_cache \
    TORCH_HOME=/app/tmp/torch_cache \
    XDG_CACHE_HOME=/app/tmp/xdg_cache

# System media & audio libraries required by ffmpeg, soundfile, audio-separator, and WhisperX
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    git \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy standalone uv binary for fast dependency installation
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app/backend
COPY backend/pyproject.toml ./
COPY backend/src ./src

# Install core backend dependencies
RUN uv pip install --system --no-cache .

# Install heavy ML packages (audio-separator + WhisperX) when INSTALL_ML=true
# Pin torch/torchaudio <2.9 (2.8.x) because torchaudio 2.9+ removed AudioMetaData / list_audio_backends used by WhisperX & pyannote
# build-essential is installed temporarily to compile diffq's C extension, then purged to keep the image lean
RUN if [ "$INSTALL_ML" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends build-essential && \
      if [ -n "$TORCH_INDEX_URL" ]; then \
        uv pip install --system --no-cache --extra-index-url "$TORCH_INDEX_URL" --index-strategy unsafe-best-match \
          "torch>=2.5,<2.9" "torchaudio>=2.5,<2.9" "audio-separator[gpu]" whisperx; \
      else \
        uv pip install --system --no-cache --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match \
          "torch>=2.5,<2.9" "torchaudio>=2.5,<2.9" "audio-separator[cpu]" whisperx; \
      fi && \
      apt-get purge -y --auto-remove build-essential && \
      rm -rf /var/lib/apt/lists/*; \
    fi

# Copy compiled frontend static bundle served directly by FastAPI
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

WORKDIR /app
RUN mkdir -p /app/tmp /app/exports

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1

CMD ["uvicorn", "dubpack.main:app", "--host", "0.0.0.0", "--port", "8765"]
