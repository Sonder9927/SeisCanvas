from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from tests.integration.test_stage2_api import _write_stage2_project

from seiscanvas.project.config import (
    load_project_file,
    project_config_text,
)
from seiscanvas.server.app import create_app


def _client(tmp_path: Path):
    path = _write_stage2_project(tmp_path)
    loaded = load_project_file(path)
    return TestClient(create_app(loaded.config, source_path=loaded.path)), path


def test_put_project_updates_config_revision_preview_and_invalidates_old_renders(
    tmp_path: Path,
) -> None:
    with _client(tmp_path)[0] as client:
        initial = client.get("/api/project").json()
        config = initial["config"]
        config["colormap"]["name"] = "coolwarm"
        config["map"]["region"] = [1.0, 9.0, 1.0, 9.0]
        put = client.put("/api/project", json=config)
        assert put.status_code == 200, put.text
        updated = put.json()
        assert updated["revision"] == initial["revision"] + 1
        assert updated["config"]["colormap"]["name"] == "coolwarm"
        assert updated["map"]["region"] == [1.0, 9.0, 1.0, 9.0]
        assert updated["config"]["map"]["region"] == [1.0, 9.0, 1.0, 9.0]
        preview = client.post("/api/render/preview").json()
        assert preview["revision"] == updated["revision"]
        assert preview["metadata"]["scientific"]["color_scale"]["colormap"] == "coolwarm"
        assert preview["metadata"]["map_bounds"]["west"] == 1.0
        assert preview["metadata"]["map_bounds"]["east"] == 9.0

        # Invalid configuration is rejected without mutating the last good state.
        invalid = client.put("/api/project", json={**config, "unknown": True})
        assert invalid.status_code == 422
        still = client.get("/api/project").json()
        assert still["revision"] == updated["revision"]
        assert still["config"]["colormap"]["name"] == "coolwarm"


def test_put_project_reports_data_validation_errors_without_mutating_state(
    tmp_path: Path,
) -> None:
    with _client(tmp_path)[0] as client:
        config = client.get("/api/project").json()["config"]
        config["models"][0]["path"] = "missing-model.csv"
        response = client.put("/api/project", json=config)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "data_validation_failed"
        unchanged = client.get("/api/project").json()
        assert unchanged["revision"] == 1
        assert unchanged["config"]["models"][0]["path"] == "model.csv"


def test_save_reload_save_as_rebases_relative_paths_and_refuses_overwrite(tmp_path: Path) -> None:
    client, path = _client(tmp_path)
    with client:
        config = client.get("/api/project").json()["config"]
        config["project"]["name"] = "Saved project"
        config["colormap"]["reverse"] = True
        assert client.put("/api/project", json=config).status_code == 200
        saved = client.post("/api/project/save", json={})
        assert saved.status_code == 200, saved.text
        assert saved.json()["source"]["kind"] == "file"
        assert saved.json()["config"]["project"]["name"] == "Saved project"
        reloaded = load_project_file(path)
        assert reloaded.config.project.name == "Saved project"
        assert reloaded.config.colormap.reverse is True
        assert project_config_text(reloaded.config) == path.read_text(encoding="utf-8")

        # Save As into a different directory must rewrite data references.
        target = tmp_path / "copy" / "seiscanvas.toml"
        saved_as = client.post("/api/project/save", json={"path": "copy/seiscanvas.toml"})
        assert saved_as.status_code == 200, saved_as.text
        assert saved_as.json()["source"]["path"] == str(target.resolve())
        new_config = load_project_file(target).config
        assert new_config.models[0].path == "../model.csv"
        assert (target.parent / new_config.models[0].path).resolve() == (tmp_path / "model.csv").resolve()
        assert client.post("/api/render/preview").status_code == 200

        # Existing destination needs explicit overwrite.
        conflict_target = tmp_path / "existing.toml"
        conflict_target.write_text("# keep\n", encoding="utf-8")
        conflict = client.post("/api/project/save", json={"path": str(conflict_target)})
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "file_exists"
        assert conflict_target.read_text(encoding="utf-8") == "# keep\n"
        forced = client.post(
            "/api/project/save", json={"path": str(conflict_target), "overwrite": True}
        )
        assert forced.status_code == 200
        assert load_project_file(conflict_target).config.project.name == "Saved project"


def test_save_without_a_path_and_open_another_project(tmp_path: Path) -> None:
    with TestClient(create_app()) as client:
        no_path = client.post("/api/project/save", json={})
        assert no_path.status_code == 422
        assert no_path.json()["error"]["code"] == "save_failed"
        # Open a project from an explicit external path.
        other = tmp_path / "other"
        path = _write_stage2_project(other, projection="plate_carree")
        opened = client.post("/api/project/open", json={"path": str(path)})
        assert opened.status_code == 200, opened.text
        assert opened.json()["source"]["path"] == str(path.resolve())
        assert opened.json()["config"]["map"]["projection"] == "plate_carree"
        preview = client.post("/api/render/preview").json()
        assert preview["metadata"]["projection"]["name"] == "plate_carree"
        missing = client.post("/api/project/open", json={"path": str(tmp_path / "none.toml")})
        assert missing.status_code == 422
        assert missing.json()["error"]["code"] == "project_open_failed"


def test_upload_is_sanitised_renamed_streamed_hashed_and_inspectable(tmp_path: Path) -> None:
    with _client(tmp_path)[0] as client:
        content = b"lon,lat,vs\n0,0,1\n1,0,2\n0,1,3\n1,1,4\n"
        response = client.post(
            "/api/uploads",
            files={"file": ("../../latent-name.csv", content, "text/csv")},
        )
        assert response.status_code == 200, response.text
        uploaded = response.json()
        assert uploaded["filename"] == "latent-name.csv"
        assert uploaded["path"] == "uploads/latent-name.csv"
        assert uploaded["bytes"] == len(content)
        assert uploaded["sha256"] == hashlib.sha256(content).hexdigest()
        assert (tmp_path / uploaded["path"]).read_bytes() == content
        second = client.post(
            "/api/uploads", files={"file": ("latent-name.csv", content, "text/csv")}
        ).json()
        assert second["filename"] == "latent-name-1.csv"
        assert second["path"] == "uploads/latent-name-1.csv"

        inspected = client.post("/api/models/inspect", json={"path": uploaded["path"]})
        assert inspected.status_code == 200
        info = inspected.json()
        assert info["kind"] == "table" and info["header"] is True
        assert info["delimiter"] == "comma"
        assert info["columns"] == ["lon", "lat", "vs"]
        assert info["preview"][0] == ["0", "0", "1"]
        assert info["suggested_columns"] == ["longitude", "latitude", "vs"]
        # The suggested public roles can be put into a real config without reading
        # the original CSV into the UI process.
        config = client.get("/api/project").json()["config"]
        config["models"][0]["path"] = uploaded["path"]
        config["models"][0]["columns"] = info["suggested_columns"]
        config["models"][0]["header"] = True
        config["models"][0]["delimiter"] = "comma"
        config["models"][0]["units"] = {"vs": "km/s"}
        assert client.put("/api/project", json=config).status_code == 200
        assert client.post("/api/render/preview").status_code == 200

        missing = client.post("/api/models/inspect", json={"path": "uploads/nope.csv"})
        assert missing.status_code == 422
        assert missing.json()["error"]["code"] == "model_inspect_failed"
