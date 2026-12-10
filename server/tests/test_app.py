"""上传边界与健康检查：失败的上传不能留下幽灵任务。"""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from musicsplit_server.app import create_app
from musicsplit_server.config import ServerConfig


@pytest.fixture()
def app_client(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("需要 ffmpeg")
    config = ServerConfig(
        data_dir=tmp_path,
        ffmpeg=ffmpeg,
        max_upload_mb=0,
        keep_jobs=1,
        discovery_port=47999,
        warm_up_on_start=False,
    )
    app = create_app(config)
    with TestClient(app) as client:
        yield client, app, config


def test_health_reports_engine_and_limits(app_client):
    client, _app, config = app_client
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["kind"] == "engine"
    assert payload["engine"]["running"] is False
    assert payload["limits"]["max_upload_mb"] == config.max_upload_mb
    assert payload["limits"]["stem_modes"] == ["vocals", "four", "six"]


def test_oversized_upload_is_rejected_without_ghost_job(app_client):
    client, app, config = app_client
    response = client.post(
        "/api/jobs",
        files={"file": ("too-big.wav", b"x" * 4096, "audio/wav")},
        data={"stem_mode": "vocals", "output_format": "wav"},
    )

    assert response.status_code == 413
    assert app.state.store.list() == []
    assert list(config.jobs_dir.iterdir()) == []


def test_empty_upload_is_rejected_without_ghost_job(app_client):
    client, app, config = app_client
    response = client.post(
        "/api/jobs",
        files={"file": ("empty.wav", b"", "audio/wav")},
        data={"stem_mode": "vocals", "output_format": "wav"},
    )

    assert response.status_code == 400
    assert app.state.store.list() == []
    assert list(config.jobs_dir.iterdir()) == []


def test_unsupported_extension_is_rejected_before_creating_job(app_client):
    client, app, config = app_client
    response = client.post(
        "/api/jobs",
        files={"file": ("song.txt", b"hello", "text/plain")},
        data={"stem_mode": "vocals", "output_format": "wav"},
    )

    assert response.status_code == 400
    assert app.state.store.list() == []
    assert list(config.jobs_dir.iterdir()) == []
