"""YouTube metadata preview and range-trimmed ingestion endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from dubpack.api.deps import get_store
from dubpack.models import (
    MediaSource,
    Project,
    TrimRange,
    YouTubeIngestRequest,
    YouTubeMetadata,
    YouTubeMetadataRequest,
)
from dubpack.pipeline.ffmpeg import probe_media
from dubpack.pipeline.youtube import download_youtube_scene, fetch_youtube_metadata
from dubpack.store import ProjectStore

router = APIRouter(tags=["youtube"])


@router.post("/api/youtube/metadata", response_model=YouTubeMetadata)
def preview_youtube_metadata(payload: YouTubeMetadataRequest) -> YouTubeMetadata:
    """Inspect a YouTube URL before downloading so the user can pick start/end timestamps."""
    return fetch_youtube_metadata(payload.url)


@router.post("/api/projects/{project_id}/youtube", response_model=Project)
def ingest_youtube_scene(
    project_id: str,
    payload: YouTubeIngestRequest,
    store: ProjectStore = Depends(get_store),
) -> Project:
    """Download a YouTube scene (using --download-sections when range is provided)."""
    project = store.load(project_id)
    meta = fetch_youtube_metadata(payload.url)

    proj_dir = store.project_dir(project.id)
    range_requested = payload.end_sec is not None and payload.end_sec > payload.start_sec
    downloaded = download_youtube_scene(
        url=payload.url,
        dest_dir=proj_dir,
        start_sec=payload.start_sec if range_requested else None,
        end_sec=payload.end_sec if range_requested else None,
        max_height=720,
    )
    media_info = probe_media(downloaded)

    project.source = MediaSource(
        kind="youtube",
        original_filename=downloaded.name,
        youtube_url=payload.url,
        youtube_title=meta.title,
        youtube_thumbnail=meta.thumbnail,
        media_info=media_info,
    )
    # If yt-dlp already downloaded only the requested section, the local raw file starts at 0.0
    if range_requested:
        project.trim = TrimRange(start_sec=0.0, end_sec=media_info.duration)
    else:
        project.trim = TrimRange(
            start_sec=min(payload.start_sec, max(0.0, media_info.duration - 0.1)),
            end_sec=media_info.duration,
        )

    if project.pack_info.name == "Untitled Dub Pack" and meta.title:
        project.pack_info.name = meta.title[:100]

    project.status = "ingested"
    project.error_message = None
    project.export_cache.ogv_cache_key = None
    project.export_cache.backing_cache_key = None
    store.save(project)
    return project
