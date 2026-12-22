"""FastAPI integration tests for upload, manual prep, editor, retranscribe, and export."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dubpack.api import pipeline as pipeline_api


def test_health_and_settings_endpoints(api_client: TestClient) -> None:
    health = api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    settings_res = api_client.get("/api/settings")
    assert settings_res.status_code == 200
    data = settings_res.json()
    assert data["hardware"]["ffmpeg_installed"] is True
    assert data["hf_token_configured"] is False

    updated = api_client.put(
        "/api/settings",
        json={"hf_token": "hf_secret_token_1234", "default_export_dir": "/tmp/packs_voice"},
    )
    assert updated.status_code == 200
    assert updated.json()["hf_token_configured"] is True
    assert updated.json()["hf_token_preview"] == "hf_s••••1234"
    assert updated.json()["default_export_dir"] == "/tmp/packs_voice"


def test_end_to_end_upload_edit_retranscribe_snap_export_and_import(
    api_client: TestClient,
    sample_video_1080p: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Create project & upload synthetic video
    created = api_client.post("/api/projects", json={"name": "Integration Scene"})
    assert created.status_code == 200
    project_id = created.json()["id"]

    with sample_video_1080p.open("rb") as fh:
        uploaded = api_client.post(
            f"/api/projects/{project_id}/upload",
            files={"file": ("scene.mp4", fh, "video/mp4")},
        )
    assert uploaded.status_code == 200
    assert uploaded.json()["status"] == "ingested"
    assert uploaded.json()["source"]["media_info"]["height"] == 1080

    # 2. Update trim & prepare manual workspace (trim + audio extraction)
    trimmed = api_client.put(
        f"/api/projects/{project_id}/trim",
        json={"start_sec": 0.2, "end_sec": 2.4},
    )
    assert trimmed.status_code == 200

    prepped = api_client.post(f"/api/projects/{project_id}/prepare-manual")
    assert prepped.status_code == 200
    proj = prepped.json()
    assert proj["status"] == "ready"
    assert proj["has_trimmed_video"] is True
    assert proj["has_original_audio"] is True
    char_id = proj["characters"][0]["id"]

    # 3. Save clips and clip_buffer_ms in Step 3 Editor
    edited = api_client.put(
        f"/api/projects/{project_id}/editor",
        json={
            "characters": [{"id": char_id, "name": "Narrator", "color": "#38bdf8"}],
            "clips": [
                {
                    "id": "clip01",
                    "start_sec": 0.1,
                    "end_sec": 1.1,
                    "caption": "Initial rough text",
                    "character_id": char_id,
                    "dub_only": False,
                    "audio_source": "original",
                }
            ],
            "clip_buffer_ms": 200,
        },
    )
    assert edited.status_code == 200
    assert edited.json()["clips"][0]["thumbnail_filename"] == "clip01.jpg"
    assert edited.json()["processing"]["clip_buffer_ms"] == 200

    # 4. Targeted per-clip re-transcribe (mocked WhisperX)
    monkeypatch.setattr(
        pipeline_api,
        "retranscribe_single_clip",
        lambda *args, **kwargs: "Crisp accurate dub caption!",
    )
    retrans = api_client.post(f"/api/projects/{project_id}/clips/clip01/retranscribe", json={})
    assert retrans.status_code == 200
    assert retrans.json()["caption"] == "Crisp accurate dub caption!"

    # 5. Per-clip normalized preview audio, composite backing preview, & frame thumbnail
    clip_audio = api_client.get(f"/api/projects/{project_id}/clips/clip01/audio")
    assert clip_audio.status_code == 200
    assert len(clip_audio.content) > 100

    comp_backing = api_client.get(f"/api/projects/{project_id}/media/composite_backing")
    assert comp_backing.status_code == 200
    assert len(comp_backing.content) > 100

    frame_res = api_client.get(f"/api/projects/{project_id}/frames/clip01.jpg")
    assert frame_res.status_code == 200
    assert len(frame_res.content) > 100

    # 6. Audit & Export ZIP
    audit = api_client.get(f"/api/projects/{project_id}/audit")
    assert audit.status_code == 200
    assert audit.json()["can_export"] is True

    zip_res = api_client.post(f"/api/projects/{project_id}/export/zip")
    assert zip_res.status_code == 200
    assert zip_res.headers["x-reused-ogv-cache"] == "false"

    zf = zipfile.ZipFile(io.BytesIO(zip_res.content))
    assert any(name.endswith("dub_video.ogv") for name in zf.namelist())
    assert any(name.endswith("_backing_track.mp3") for name in zf.namelist())
    assert any(name.endswith("_pack_info.ini") for name in zf.namelist())

    # 7. Export directly to local folder (should reuse cached OGV!)
    folder_res = api_client.post(
        f"/api/projects/{project_id}/export/folder",
        json={"target_dir": str(tmp_path / "packs_voice")},
    )
    assert folder_res.status_code == 200
    assert folder_res.json()["reused_ogv_cache"] is True

    # 8. Import the exported ZIP back as a brand-new editable project
    imp_res = api_client.post(
        "/api/projects/import-pack-zip",
        files={"file": ("Integration_Scene.zip", zip_res.content, "application/zip")},
    )
    assert imp_res.status_code == 200
    imp_proj = imp_res.json()
    assert imp_proj["source"]["kind"] == "imported_pack"
    assert imp_proj["clips"][0]["caption"] == "Crisp accurate dub caption!"
