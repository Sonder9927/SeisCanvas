from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from seiscanvas.project.config import load_project_file
from seiscanvas.render.colormaps import ColormapError, resolve_colormap
from seiscanvas.server.app import create_app

SUITE = "tests/fixtures/synthetic"


def _project_copy(repo_root: Path, tmp_path: Path) -> Path:
    target = tmp_path / "project"
    shutil.copytree(repo_root / SUITE, target)
    return target


def _client(config, path: Path):
    return TestClient(create_app(config, source_path=path))


def test_cpt_import_survives_restart_without_original_file_and_dedupes_from_store(
    repo_root: Path, tmp_path: Path
) -> None:
    project = _project_copy(repo_root, tmp_path)
    path = project / "seiscanvas.toml"
    loaded = load_project_file(path)
    source_cpt = project / "data" / "synthetic_test.cpt"
    original_bytes = source_cpt.read_bytes()

    app = create_app(loaded.config, source_path=loaded.path)
    with TestClient(app) as client:
        imported = client.post("/api/colormaps/import", json={"path": str(source_cpt)})
        assert imported.status_code == 200, imported.text
        descriptor = imported.json()["colormap"]
        cpt_id = descriptor["cpt_id"]
        assert cpt_id == descriptor["sha256"] == hashlib.sha256(original_bytes).hexdigest()
        stored = project / ".seiscanvas" / "colormaps" / f"{cpt_id}.cpt"
        assert stored.read_bytes() == original_bytes
        assert (project / ".seiscanvas" / "colormaps" / f"{cpt_id}.json").is_file()

        cfg = client.get("/api/project").json()["config"]
        cfg["colormap"]["name"] = descriptor["name"]
        cfg["colormap"]["cpt_id"] = cpt_id
        cfg["colormap"]["cpt_path"] = None
        put = client.put("/api/project", json=cfg)
        assert put.status_code == 200, put.text
        preview = client.post("/api/render/preview")
        assert preview.status_code == 200, preview.text
        assert preview.json()["metadata"]["scientific"]["color_scale"]["colormap"] == "synthetic_test"
        assert client.post("/api/project/save", json={}).status_code == 200

    # A restart re-opens the project store; the original upload/source CPT has
    # disappeared, so the old file path alone could not reproduce the figure.
    source_cpt.unlink()
    loaded = load_project_file(path)
    assert loaded.config.colormap.cpt_id == cpt_id
    with _client(loaded.config, path) as client:
        inventory = client.get("/api/colormaps").json()["imported"]
        assert any(entry.get("cpt_id") == cpt_id for entry in inventory)
        preview = client.post("/api/render/preview")
        assert preview.status_code == 200, preview.text
        assert preview.json()["metadata"]["scientific"]["color_scale"]["colormap"] == "synthetic_test"
        assert "cpt:" in preview.json()["metadata"]["scientific"]["color_scale"]["colormap_identifier"]

        duplicate_file = tmp_path / "same_palette_copy.cpt"
        duplicate_file.write_bytes(original_bytes)
        duplicate = client.post("/api/colormaps/import", json={"path": str(duplicate_file)})
        assert duplicate.status_code == 200, duplicate.text
        body = duplicate.json()
        assert body["deduplicated"] is True
        assert body["duplicate_of"]["kind"] == "imported"
        assert body["duplicate_of"]["name"] == "synthetic_test"
        assert body["colormap"]["cpt_id"] == cpt_id
        assert [item.get("cpt_id") for item in client.get("/api/colormaps").json()["imported"]] == [cpt_id]

        # Save As copies the persistent library to the new project directory.
        target = project / "nested" / "seiscanvas.toml"
        target.parent.mkdir()
        saved = client.post("/api/project/save", json={"path": str(target)})
        assert saved.status_code == 200, saved.text
        copied = target.parent / ".seiscanvas" / "colormaps" / f"{cpt_id}.cpt"
        assert copied.read_bytes() == original_bytes

    # The old library copy is now gone; the moved project still resolves.
    stored.unlink()
    (stored.with_suffix(".json")).unlink()
    moved = load_project_file(target)
    with _client(moved.config, target) as client:
        preview = client.post("/api/render/preview")
        assert preview.status_code == 200, preview.text
        assert preview.json()["metadata"]["scientific"]["color_scale"]["colormap"] == "synthetic_test"


def test_legacy_cpt_path_is_migrated_to_content_addressed_id(repo_root: Path, tmp_path: Path) -> None:
    project = _project_copy(repo_root, tmp_path)
    path = project / "seiscanvas.toml"
    loaded = load_project_file(path)
    legacy = project / "uploads" / "legacy-demo.cpt"
    legacy.parent.mkdir()
    legacy.write_bytes((project / "data" / "synthetic_test.cpt").read_bytes())
    original = loaded.config.colormap.model_copy(
        update={"name": "legacy-demo", "cpt_path": "uploads/legacy-demo.cpt", "cpt_id": None}
    )
    old_config = loaded.config.model_copy(update={"colormap": original})

    with _client(old_config, path) as client:
        current = client.get("/api/project").json()["config"]["colormap"]
        cpt_id = current["cpt_id"]
        assert cpt_id is not None and len(cpt_id) == 64
        assert current["cpt_path"] == "uploads/legacy-demo.cpt"
        assert (project / ".seiscanvas" / "colormaps" / f"{cpt_id}.cpt").is_file()
        assert client.post("/api/render/preview").status_code == 200
        assert client.post("/api/project/save", json={}).status_code == 200

    # After migrated save the stable id is authoritative; removing the legacy
    # upload does not remove the custom palette from the restarted project.
    legacy.unlink()
    loaded = load_project_file(path)
    assert loaded.config.colormap.cpt_id == cpt_id
    with _client(loaded.config, path) as client:
        assert client.post("/api/render/preview").status_code == 200


def test_missing_cpt_id_fails_explicitly_and_never_falls_back_to_builtin(
    repo_root: Path, tmp_path: Path
) -> None:
    project = _project_copy(repo_root, tmp_path)
    path = project / "seiscanvas.toml"
    loaded = load_project_file(path)
    missing_id = "0" * 64
    colormap = loaded.config.colormap.model_copy(
        update={"name": "RdBu", "cpt_path": None, "cpt_id": missing_id}
    )
    config = loaded.config.model_copy(update={"colormap": colormap})
    with _client(config, path) as client:
        response = client.post("/api/render/preview")
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "cpt_missing"
        assert missing_id in error["message"]
        assert "automatic fallback" in error["message"]
    with pytest.raises(ColormapError) as caught:
        resolve_colormap("RdBu", cpt_id=missing_id, base_dir=project)
    assert caught.value.code == "cpt_missing"
