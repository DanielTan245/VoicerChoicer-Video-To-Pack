"""Pack audit checklist, ZIP download, and direct local folder export endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from dubpack.api.deps import get_settings, get_store
from dubpack.config import AppSettings, load_runtime_preferences
from dubpack.models import AuditReport, ExportFolderRequest, ExportFolderResponse
from dubpack.pipeline.exporter import (
    audit_project,
    export_pack_to_folder,
    export_pack_to_zip,
    sanitize_slug,
)
from dubpack.store import ProjectStore

router = APIRouter(prefix="/api/projects/{project_id}", tags=["export"])


@router.get("/audit", response_model=AuditReport)
def get_pack_audit(
    project_id: str,
    store: ProjectStore = Depends(get_store),
) -> AuditReport:
    """Return hard errors, soft warnings, and OGV/backing cache hit status before exporting."""
    project = store.load(project_id)
    return audit_project(project, store)


@router.post("/export/zip")
def export_zip(
    project_id: str,
    store: ProjectStore = Depends(get_store),
) -> FileResponse:
    """Build a Choicer Voicer v0.5+ pack ZIP (reusing cached OGV/backing when valid)."""
    project = store.load(project_id)
    pack_slug = sanitize_slug(project.pack_info.name, fallback="DubPack", max_len=60)
    zip_path = store.cache_dir(project.id) / f"{pack_slug}.zip"
    result = export_pack_to_zip(project, store, zip_path)
    return FileResponse(
        result.export_path,
        media_type="application/zip",
        filename=f"{result.pack_folder_name}.zip",
        headers={
            "X-Reused-Ogv-Cache": "true" if result.reused_ogv_cache else "false",
            "X-Reused-Backing-Cache": "true" if result.reused_backing_cache else "false",
        },
    )


@router.post("/export/folder", response_model=ExportFolderResponse)
def export_folder(
    project_id: str,
    payload: ExportFolderRequest,
    store: ProjectStore = Depends(get_store),
    settings: AppSettings = Depends(get_settings),
) -> ExportFolderResponse:
    """Export the pack directly into a local directory (e.g., Choicer Voicer's packs_voice)."""
    project = store.load(project_id)
    prefs = load_runtime_preferences(settings)
    target_str = (payload.target_dir or prefs.default_export_dir or "").strip()
    if not target_str:
        raise HTTPException(
            status_code=400,
            detail="Specify target_dir or configure Default Export Folder in Settings.",
        )

    target_dir = Path(target_str).expanduser().resolve()
    result = export_pack_to_folder(
        project=project,
        store=store,
        target_dir=target_dir,
        folder_name=payload.folder_name,
        overwrite=payload.overwrite,
    )
    return ExportFolderResponse(
        export_path=str(result.export_path),
        pack_folder_name=result.pack_folder_name,
        clip_count=result.clip_count,
        reused_ogv_cache=result.reused_ogv_cache,
        reused_backing_cache=result.reused_backing_cache,
    )
