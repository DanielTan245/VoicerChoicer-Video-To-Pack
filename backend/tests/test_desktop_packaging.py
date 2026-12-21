"""Unit tests for desktop SPA serving, app-data path resolution, and ml_worker probing."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dubpack.config import AppSettings, resolve_default_data_dir
from dubpack.main import create_app
from dubpack.pipeline.ml_installer import get_ml_worker_script_path


def test_app_data_dir_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    custom = tmp_path / "custom_appdata"
    monkeypatch.setenv("DUBPACK_APP_DATA_DIR", str(custom))
    assert resolve_default_data_dir() == custom


def test_spa_static_serving_and_api_404(tmp_path: Path) -> None:
    dist_dir = tmp_path / "frontend_dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>DubPack UI</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app = create_app(AppSettings(tmp_dir=tmp_path / "data"), static_dir=dist_dir)
    with TestClient(app) as client:
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "DubPack UI" in root_res.text

        asset_res = client.get("/assets/app.js")
        assert asset_res.status_code == 200
        assert "console.log('ok')" in asset_res.text

        spa_fallback = client.get("/editor/123")
        assert spa_fallback.status_code == 200
        assert "DubPack UI" in spa_fallback.text

        missing_api = client.get("/api/does-not-exist")
        assert missing_api.status_code == 404


def test_ml_worker_probe_and_install_status_endpoint(api_client: TestClient) -> None:
    worker = get_ml_worker_script_path()
    assert worker.is_file()

    proc = subprocess.run(
        [sys.executable, str(worker), "probe"],
        input="{}",
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(proc.stdout.strip())
    assert "cuda_available" in payload
    assert "audio_separator_installed" in payload
    assert "whisperx_installed" in payload

    status_res = api_client.get("/api/settings/install-ml/status")
    assert status_res.status_code == 200
    assert status_res.json()["state"] == "idle"
