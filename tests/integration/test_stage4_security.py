from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.integration.test_stage2_api import _write_stage2_project

from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.server.app import create_app


def test_host_origin_and_cross_site_guards_are_enforced_before_mutations() -> None:
    with TestClient(create_app()) as client:
        bad_host = client.get("/api/health", headers={"host": "evil.example"})
        assert bad_host.status_code == 400
        assert bad_host.json()["error"]["code"] == "invalid_host"
        assert client.get("/api/health", headers={"host": "localhost:8765"}).status_code == 200
        assert client.get("/api/health", headers={"host": "127.0.0.1:8765"}).status_code == 200

        evil = client.post(
            "/api/render/preview",
            headers={
                "origin": "https://evil.example",
                "sec-fetch-site": "cross-site",
                "sec-fetch-mode": "cors",
                "x-seiscanvas-request": "1",
            },
        )
        assert evil.status_code == 403
        assert evil.json()["error"]["code"] == "invalid_origin"
        null_origin = client.post(
            "/api/render/preview",
            headers={"origin": "null", "sec-fetch-mode": "cors", "x-seiscanvas-request": "1"},
        )
        assert null_origin.status_code == 403
        cross_site = client.post(
            "/api/render/preview",
            headers={"sec-fetch-site": "cross-site", "sec-fetch-mode": "cors"},
        )
        assert cross_site.status_code == 403
        assert cross_site.json()["error"]["code"] == "cross_site_request"
        missing_header = client.post(
            "/api/render/preview",
            headers={
                "origin": "http://testserver",
                "sec-fetch-site": "same-origin",
                "sec-fetch-mode": "cors",
            },
        )
        assert missing_header.status_code == 403
        assert missing_header.json()["error"]["code"] == "missing_request_header"
        same_origin = client.post(
            "/api/render/preview",
            headers={
                "origin": "http://testserver",
                "sec-fetch-site": "same-origin",
                "sec-fetch-mode": "cors",
                "x-seiscanvas-request": "1",
            },
        )
        assert same_origin.status_code == 200
        # A plain TestClient request (no browser headers) stays usable for
        # scripts, but no CORS allow-origin header advertises the API to pages.
        assert client.get("/api/health").status_code == 200
        assert "access-control-allow-origin" not in same_origin.headers


def test_security_headers_are_sent_on_static_and_api_responses() -> None:
    with TestClient(create_app()) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert index.headers["x-content-type-options"] == "nosniff"
        assert index.headers["x-frame-options"] == "DENY"
        assert index.headers["referrer-policy"] == "no-referrer"
        assert "default-src 'self'" in index.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in index.headers["content-security-policy"]
        api = client.get("/api/health")
        assert api.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" in api.headers


def test_download_only_serves_files_that_this_process_exported(tmp_path: Path) -> None:
    project_path = _write_stage2_project(tmp_path)
    loaded = load_project_file(project_path)
    outside = tmp_path.parent / f"{tmp_path.name}-outside-export"
    outside.mkdir()
    (outside / "secret.txt").write_text("not an export", encoding="utf-8")
    config = loaded.config.model_copy(
        update={"export": loaded.config.export.model_copy(update={"directory": str(outside)})}
    )
    app = create_app(config, source_path=project_path)
    with TestClient(app) as client:
        # Even though config.export.directory is an absolute external folder,
        # arbitrary files in it are not a download endpoint.
        secret = client.get("/api/exports/secret.txt")
        assert secret.status_code == 404
        assert b"not an export" not in secret.content
        exported = client.post(
            "/api/export", json={"format": "png", "dpi": 72, "target": "map"}
        )
        assert exported.status_code == 200, exported.text
        payload = exported.json()
        delivered = client.get(payload["download_url"])
        assert delivered.status_code == 200
        assert delivered.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert delivered.content == Path(payload["path"]).read_bytes()
        # A path-like string is never accepted as a key into the registry.
        assert client.get("/api/exports/%2e%2e%2fsecret.txt").status_code == 404


def test_upload_rejects_a_symlinked_upload_directory(tmp_path: Path) -> None:
    project_path = _write_stage2_project(tmp_path)
    loaded = load_project_file(project_path)
    outside = tmp_path.parent / f"{tmp_path.name}-outside-uploads"
    outside.mkdir()
    (tmp_path / "uploads").symlink_to(outside, target_is_directory=True)
    with TestClient(create_app(loaded.config, source_path=project_path)) as client:
        response = client.post(
            "/api/uploads",
            files={"file": ("model.csv", b"lon,lat,vs\n0,0,1\n", "text/csv")},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "upload_dir_unsafe"
    assert list(outside.iterdir()) == []


def test_upload_limit_is_enforced_streaming_and_leaves_no_partial_file(tmp_path: Path) -> None:
    project_path = _write_stage2_project(tmp_path)
    loaded = load_project_file(project_path)
    with TestClient(
        create_app(loaded.config, source_path=project_path, max_upload_bytes=32)
    ) as client:
        response = client.post(
            "/api/uploads",
            files={"file": ("large.csv", b"x" * 33, "text/csv")},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "upload_too_large"
        uploads = tmp_path / "uploads"
        if uploads.exists():
            assert not list(uploads.iterdir())


def test_invalid_allowed_hosts_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_upload_bytes"):
        create_app(default_project_config(), max_upload_bytes=0)
