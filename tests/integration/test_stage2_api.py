from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from seiscanvas.project.config import default_config_text, load_project_file
from seiscanvas.server.app import create_app


def _write_stage2_project(
    tmp_path: Path,
    *,
    depth: bool = False,
    mode: str = "absolute",
    section: bool = False,
    projection: str = "mercator",
    region: tuple[float, float, float, float] = (0.0, 10.0, 0.0, 10.0),
) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    if depth:
        lines = ["lon,lat,depth,vs"]
        for z in (0.0, 10.0, 20.0):
            for y in range(11):
                for x in range(11):
                    lines.append(f"{x},{y},{z},{2 + 0.3 * x + 0.7 * y + 0.05 * z}")
    else:
        lines = ["lon,lat,vs"]
        for y in range(11):
            for x in range(11):
                lines.append(f"{x},{y},{2 + 0.3 * x + 0.7 * y}")
    (tmp_path / "model.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    text = default_config_text()
    text = text.replace(
        "region = [107, 117, 30, 40]", f"region = [{region[0]}, {region[1]}, {region[2]}, {region[3]}]"
    ).replace('projection = "mercator"', f'projection = "{projection}"')
    view_lines = "model = \"synthetic\"\nparameter = \"vs\"\n"
    if depth:
        view_lines += "depth = 10.0\n"
    view_lines += f'mode = "{mode}"\n'
    text = text.replace('[view]\ntype = "map"\n', '[view]\ntype = "map"\n' + view_lines)
    units = "{ depth = \"km\", vs = \"km/s\" }" if depth else "{ vs = \"km/s\" }"
    model = (
        "\n[[models]]\nid = \"synthetic\"\nname = \"Synthetic\"\npath = \"model.csv\"\n"
        "format = \"table\"\nheader = true\ndelimiter = \"comma\"\n"
        f"units = {units}\nrepresentation = \"absolute\"\n"
    )
    if mode == "relative":
        model += (
            "\n[models.reference]\nmethod = \"horizontal_mean\"\n"
            "region = \"model\"\nweighting = \"arithmetic\"\n"
        )
    text += model
    if section:
        text += "\n[section]\nstart = [1.0, 1.0]\nend = [9.0, 9.0]\ndepth_range = [0.0, 20.0]\nsamples = 21\n"
    path = tmp_path / "seiscanvas.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _app(tmp_path: Path, **kwargs):
    path = _write_stage2_project(tmp_path, **kwargs)
    loaded = load_project_file(path)
    return create_app(loaded.config, source_path=loaded.path), path


def test_map_preview_renders_model_and_query_values_with_provenance(tmp_path: Path) -> None:
    app, _ = _app(tmp_path, depth=True)
    with TestClient(app) as client:
        project = client.get("/api/project").json()
        assert project["config"]["view"]["model"] == "synthetic"
        assert project["config"]["view"]["depth"] == 10.0
        preview = client.post("/api/render/preview")
        assert preview.status_code == 200
        metadata = preview.json()["metadata"]
        assert metadata["scientific"]["model_id"] == "synthetic"
        assert metadata["scientific"]["variable"] == "vs"
        assert metadata["scientific"]["level"] == 10.0
        assert metadata["scientific"]["level_interpolated"] is False
        assert metadata["scientific"]["color_scale"]["colormap"] == "RdBu"
        assert metadata["scientific"]["color_scale"]["valid_values"] > 0
        assert metadata["basemap"]["status"] in {"basemap_and_coastline", "terrain_and_basemap"}
        assert metadata["layers"]
        with Image.open(io.BytesIO(client.get(preview.json()["image_url"]).content)) as image:
            assert image.size == (
                metadata["image"]["width_px"],
                metadata["image"]["height_px"],
            )
        # Exact native node (5, 5, 10): 2 + 1.5 + 3.5 + 0.5 = 7.5.
        response = client.post(
            "/api/query",
            json={
                "render_id": preview.json()["render_id"],
                "points": [
                    {"kind": "lonlat", "longitude": 5.0, "latitude": 5.0},
                    {"kind": "lonlat", "longitude": 5.5, "latitude": 5.5},
                    {"kind": "lonlat", "longitude": 100.0, "latitude": 5.0},
                ],
            },
        ).json()["results"]
        assert response[0]["value_status"] == "ok"
        assert response[0]["value_source"] == "node"
        assert response[0]["value"] == pytest.approx(7.5)
        assert response[1]["value_status"] == "ok"
        assert response[1]["value_source"] == "interpolated"
        assert response[1]["value"] == pytest.approx(2 + 0.3 * 5.5 + 0.7 * 5.5 + 0.05 * 10)
        assert response[2]["in_map"] is False
        assert response[2]["value"] is None
        assert response[2]["value_status"] == "outside"


def test_relative_view_preview_and_query_are_consistent(tmp_path: Path) -> None:
    app, _ = _app(tmp_path, mode="relative")
    with TestClient(app) as client:
        preview = client.post("/api/render/preview").json()["metadata"]
        scientific = preview["scientific"]
        assert scientific["representation"] == "relative"
        assert scientific["units"] == "%"
        assert scientific["reference"]["region_used"] == "model"
        scale = scientific["color_scale"]
        assert scale["symmetric"] is True
        assert scale["vmin"] == pytest.approx(-scale["vmax"])
        result = client.post(
            "/api/query",
            json={
                "render_id": client.post("/api/render/preview").json()["render_id"],
                "points": [{"kind": "lonlat", "longitude": 5.0, "latitude": 5.0}],
            },
        ).json()["results"][0]
        mean = float(np.mean([2 + 0.3 * x + 0.7 * y for y in range(11) for x in range(11)]))
        expected = 100 * ((2 + 0.3 * 5 + 0.7 * 5) - mean) / mean
        assert result["value_status"] == "ok"
        assert result["value"] == pytest.approx(expected, abs=1e-10)


def test_section_preview_endpoint_and_export_download_roundtrip(tmp_path: Path) -> None:
    app, config_path = _app(tmp_path, depth=True, section=True)
    with TestClient(app) as client:
        section_response = client.post("/api/render/section")
        assert section_response.status_code == 200
        section = section_response.json()
        assert section["metadata"]["section"]["model_id"] == "synthetic"
        assert section["metadata"]["section"]["depths_km"] == [0.0, 10.0, 20.0]
        assert section["metadata"]["section"]["samples"] == 21
        assert section["metadata"]["image"]["width_px"] > 0
        assert client.get(section["image_url"]).status_code == 200
        fetched = client.get(f"/api/render/section/{section['render_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["render_id"] == section["render_id"]

        export = client.post(
            "/api/export",
            json={"format": "png", "dpi": 150, "target": "map"},
        )
        assert export.status_code == 200, export.text
        payload = export.json()
        assert payload["target"] == "map"
        assert payload["format"] == "png" and payload["dpi"] == 150
        file_path = Path(payload["path"])
        assert file_path.is_file() and file_path.parent == tmp_path / "figures"
        assert file_path.read_bytes().startswith(b"\x89PNG")
        assert Path(payload["sidecar_path"]).is_file()
        sidecar = json.loads(Path(payload["sidecar_path"]).read_text(encoding="utf-8"))
        assert sidecar["image_metadata"]["scientific"]["variable"] == "vs"
        downloaded = client.get(payload["download_url"])
        assert downloaded.status_code == 200
        assert downloaded.content == file_path.read_bytes()
        second = client.post("/api/export", json={"format": "png", "target": "map"}).json()
        assert second["filename"] != payload["filename"]
        section_export = client.post(
            "/api/export", json={"format": "pdf", "target": "section"}
        ).json()
        assert Path(section_export["path"]).read_bytes().startswith(b"%PDF-")


def test_colormap_inventory_cpt_import_and_resource_catalog(tmp_path: Path) -> None:
    app, _ = _app(tmp_path)
    with TestClient(app) as client:
        colormaps = client.get("/api/colormaps").json()
        names = {item["name"] for item in colormaps["colormaps"]}
        assert {"RdBu", "RdYlBu", "coolwarm", "vik", "roma", "CET_D1", "Spectral"} <= names
        assert "seis" not in names
        imported = client.post(
            "/api/colormaps/import", json={"text": "0 0 0 255 1 255 0 0\n"}
        )
        assert imported.status_code == 200
        descriptor = imported.json()["colormap"]
        assert descriptor["identifier"] == "cpt:imported"
        assert descriptor["swatch"][0] == "#0000ff"
        providers = client.get("/api/geo/providers").json()
        assert providers["downloads_automatic"] is True
        assert any(item["kind"] == "land" and item["resolution"] == "10m" for item in providers["providers"])
        assert any(item["id"] == "etopo_2022_surface_60s" for item in providers["providers"])
        assert any(item["resolution"] == "50m" for item in providers["bundled"])
        assert any(item["id"] == "etopo_2022_surface_15s" for item in providers["providers"])
        assert all("cached" in item for item in providers["providers"])
        invalid = client.post("/api/geo/download", json={"provider_id": "not-a-provider"})
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "provider.unknown"


def test_plate_carree_and_lambert_preview_use_declared_projection_and_query_roundtrip(
    tmp_path: Path,
) -> None:
    for projection in ("plate_carree", "lambert_conformal"):
        app, _ = _app(tmp_path / projection, depth=False, projection=projection)
        with TestClient(app) as client:
            preview = client.post("/api/render/preview").json()
            metadata = preview["metadata"]
            assert metadata["projection"]["name"] == projection
            bbox = metadata["axes_bbox_px"]
            ratio = (bbox["right"] - bbox["left"]) / (bbox["bottom"] - bbox["top"])
            ratio_expected = (metadata["projection"]["x_max"] - metadata["projection"]["x_min"]) / (
                metadata["projection"]["y_max"] - metadata["projection"]["y_min"]
            )
            assert ratio == pytest.approx(ratio_expected, rel=1e-6)
            result = client.post(
                "/api/query",
                json={
                    "render_id": preview["render_id"],
                    "points": [{"kind": "lonlat", "longitude": 5.0, "latitude": 5.0}],
                },
            ).json()["results"][0]
            assert result["in_map"] is True
            assert result["value_status"] == "ok"
            assert result["value"] == pytest.approx(2 + 0.3 * 5 + 0.7 * 5)
