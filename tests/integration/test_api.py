from __future__ import annotations

import io
import re
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from seiscanvas import __version__
from seiscanvas.project.config import default_config_text, load_project_file, parse_project_text
from seiscanvas.server.app import WebAssetsError, create_app


@pytest.fixture()
def preview(client: TestClient) -> dict:
    response = client.post("/api/render/preview")
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_project_state_are_accurate_without_any_data(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "version": __version__}

    response = client.get("/api/project")
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == 1
    assert body["app_version"] == "0.1.0"
    assert body["revision"] == 1
    assert body["project"] == {"name": "Untitled"}
    assert body["map"] == {"region": [107.0, 117.0, 30.0, 40.0], "projection": "mercator"}
    assert body["view"] == {"type": "map"}
    assert body["source"] == {"kind": "empty", "path": None, "unsaved": True}
    geographic = body["resources"]["geographic"]
    assert geographic["available"] is True
    assert [layer["type"] for layer in geographic["layers"]] == [
        "ocean", "land", "lake", "coastline", "boundary", "boundary", "topography"
    ]
    builtin = [layer for layer in geographic["layers"] if layer["category"] == "builtin"]
    assert {layer["id"] for layer in builtin} == {
        "ocean", "land", "lake", "coastline", "boundary_country", "boundary_admin1"
    }
    assert all(layer["status"] == "available" and layer["reason"] == "bundled_50m" for layer in builtin)
    topo = next(layer for layer in geographic["layers"] if layer["id"] == "topography")
    assert topo["status"] == "unavailable" and topo["reason"] == "no_local_resource"


def test_project_state_and_preview_do_not_need_network_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_connect = socket.socket.connect

    def blocked_connect(sock: socket.socket, address) -> None:
        # Windows' asyncio ProactorEventLoop creates its self-pipe with a
        # localhost socketpair. That internal socketpair is not app network
        # access; still refuse every non-loopback connection.
        if isinstance(address, tuple) and address and address[0] in {"127.0.0.1", "::1", "localhost"}:
            real_connect(sock, address)
            return
        raise OSError("network disabled for this test")

    def blocked_create_connection(*_args, **_kwargs):
        raise OSError("network disabled for this test")

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)
    with TestClient(create_app()) as offline_client:
        assert offline_client.get("/api/health").json()["status"] == "ok"
        project = offline_client.get("/api/project").json()
        assert project["resources"]["geographic"]["available"] is True
        assert any(layer["category"] == "builtin" for layer in project["resources"]["geographic"]["layers"])
        preview = offline_client.post("/api/render/preview")
        assert preview.status_code == 200
        metadata = preview.json()["metadata"]
        assert metadata["image"]["width_px"] == 1063
        assert metadata["basemap"]["status"] == "basemap_and_coastline"
        rendered = {item["id"]: item for item in metadata["layers"]}
        assert rendered["land"]["status"] == "available"
        assert rendered["coastline"]["detail"] == "bundled_50m"
        assert rendered["topography"]["status"] == "unavailable"
        assert offline_client.get(preview.json()["image_url"]).status_code == 200


def test_built_frontend_entry_and_all_referenced_assets_are_served(client: TestClient) -> None:
    index = client.get("/")
    assert index.status_code == 200
    assert index.headers["content-type"].startswith("text/html")
    assert '<div id="root"></div>' in index.text
    assert "SeisCanvas v0.1.0" in index.text
    assert '<noscript>' in index.text

    references = re.findall(r'(?:src|href)="(/[^"]+)"', index.text)
    assert any(reference.endswith(".js") for reference in references)
    assert any(reference.endswith(".css") for reference in references)
    assert "/favicon.svg" in references
    for reference in references:
        asset = client.get(reference)
        assert asset.status_code == 200, reference
        assert asset.content, reference
        if reference.endswith(".js"):
            assert "javascript" in asset.headers["content-type"]
            assert len(asset.content) > 10_000
        elif reference.endswith(".css"):
            assert asset.headers["content-type"].startswith("text/css")
            assert len(asset.content) > 1_000
        elif reference.endswith(".svg"):
            assert asset.headers["content-type"].startswith("image/svg+xml")

    openapi = client.get("/api/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for path in (
        "/api/health",
        "/api/project",
        "/api/render/preview",
        "/api/render/{render_id}",
        "/api/render/{render_id}/image",
        "/api/query",
    ):
        assert path in paths


def test_unknown_api_route_uses_the_structured_error_envelope(client: TestClient) -> None:
    response = client.get("/api/definitely-not-a-route")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"]


def test_preview_metadata_and_png_are_consistent(client: TestClient, preview: dict) -> None:
    assert preview["render_id"].startswith("r-")
    assert preview["revision"] == 1
    assert preview["image_url"] == f"/api/render/{preview['render_id']}/image"
    metadata = preview["metadata"]
    assert metadata["schema_version"] == 1
    assert metadata["image"] == {
        "width_px": 1063,
        "height_px": 1268,
        "dpi": 150,
        "pixel_origin": "top-left",
    }
    assert metadata["map_bounds"] == {"west": 107.0, "east": 117.0, "south": 30.0, "north": 40.0}
    assert metadata["valid_map_bounds"] == metadata["map_bounds"]
    assert metadata["projection"]["crs"] == "EPSG:3395"
    assert metadata["projection"]["name"] == "mercator"
    assert "+over" in metadata["projection"]["definition"]
    assert metadata["graticule"]["longitude_deg"] == [108.0, 110.0, 112.0, 114.0, 116.0]
    assert metadata["graticule"]["latitude_deg"] == [30.0, 32.0, 34.0, 36.0, 38.0, 40.0]
    assert metadata["basemap"] == {
        "status": "basemap_and_coastline",
        "reason": "bundled_or_local_files_or_validated_cache",
    }
    bbox = metadata["axes_bbox_px"]
    assert 0 < bbox["left"] < bbox["right"] < metadata["image"]["width_px"]
    assert 0 < bbox["top"] < bbox["bottom"] < metadata["image"]["height_px"]

    # The same render can be looked up by id and its image is a real PNG of
    # the declared dimensions.
    fetched = client.get(f"/api/render/{preview['render_id']}")
    assert fetched.status_code == 200
    assert fetched.json() == preview
    image_response = client.get(preview["image_url"])
    assert image_response.status_code == 200
    assert image_response.headers["content-type"] == "image/png"
    assert image_response.headers["cache-control"] == "no-store"
    with Image.open(io.BytesIO(image_response.content)) as image:
        assert image.format == "PNG"
        assert image.size == (1063, 1268)
        assert image.getpixel((0, 0))[:3] == (255, 255, 255)


def test_a_new_preview_request_produces_a_fresh_render_id(client: TestClient, preview: dict) -> None:
    second = client.post("/api/render/preview").json()
    assert second["render_id"] != preview["render_id"]
    assert second["metadata"] == preview["metadata"]
    assert client.get(preview["image_url"]).status_code == 200


def test_pixel_queries_return_exact_boundaries_centre_and_inverse_results(
    client: TestClient, preview: dict
) -> None:
    metadata = preview["metadata"]
    bbox = metadata["axes_bbox_px"]
    points = [
        {"kind": "pixel", "x": bbox["left"], "y": bbox["top"]},
        {"kind": "pixel", "x": bbox["right"], "y": bbox["top"]},
        {"kind": "pixel", "x": bbox["left"], "y": bbox["bottom"]},
        {"kind": "pixel", "x": bbox["right"], "y": bbox["bottom"]},
        {"kind": "lonlat", "longitude": 112.0, "latitude": 35.0},
        {"kind": "lonlat", "longitude": 117.0, "latitude": 40.0},
        {"kind": "pixel", "x": 0.0, "y": 0.0},
        {"kind": "lonlat", "longitude": 100.0, "latitude": 35.0},
    ]
    response = client.post(
        "/api/query", json={"render_id": preview["render_id"], "points": points}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["render_id"] == preview["render_id"]
    assert body["revision"] == 1
    results = body["results"]
    assert len(results) == len(points)
    for result, point in zip(results, points, strict=True):
        assert result["kind"] == point["kind"]
        assert result["value"] is None
        assert result["value_status"] == "no_model"

    expected_corners = [
        (107.0, 40.0),
        (117.0, 40.0),
        (107.0, 30.0),
        (117.0, 30.0),
    ]
    for result, expected in zip(results[:4], expected_corners, strict=True):
        assert result["in_map"] is True
        assert result["longitude"] == pytest.approx(expected[0], abs=1e-9)
        assert result["latitude"] == pytest.approx(expected[1], abs=1e-9)
        assert result["projected"] is not None

    centre = results[4]
    assert centre["in_map"] is True
    assert centre["longitude"] == pytest.approx(112.0, abs=1e-9)
    assert centre["latitude"] == pytest.approx(35.0, abs=1e-9)
    assert centre["pixel"]["x"] == pytest.approx((bbox["left"] + bbox["right"]) / 2, abs=1e-9)
    # Mercator: the geographic midpoint is below the bitmap centre.
    assert centre["pixel"]["y"] > (bbox["top"] + bbox["bottom"]) / 2

    assert results[5]["in_map"] is True
    assert results[5]["pixel"]["x"] == pytest.approx(bbox["right"], abs=1e-9)
    assert results[5]["pixel"]["y"] == pytest.approx(bbox["top"], abs=1e-9)

    assert results[6]["in_map"] is False
    assert results[6]["pixel"] == {"x": 0.0, "y": 0.0}
    assert results[6]["longitude"] is None
    assert results[6]["latitude"] is None
    assert results[6]["projected"] is None
    assert results[7]["in_map"] is False
    assert results[7]["pixel"] is None
    assert results[7]["projected"] is None
    assert results[7]["longitude"] == 100.0
    assert results[7]["latitude"] == 35.0

    # Round-trip the geographic centre through a second API call.
    centre_pixel = centre["pixel"]
    again = client.post(
        "/api/query",
        json={
            "render_id": preview["render_id"],
            "points": [{"kind": "pixel", "x": centre_pixel["x"], "y": centre_pixel["y"]}],
        },
    ).json()["results"][0]
    assert again["longitude"] == pytest.approx(112.0, abs=1e-9)
    assert again["latitude"] == pytest.approx(35.0, abs=1e-9)


def test_bitmap_centre_is_not_forced_to_35n_in_mercator(client: TestClient, preview: dict) -> None:
    metadata = preview["metadata"]
    bbox = metadata["axes_bbox_px"]
    response = client.post(
        "/api/query",
        json={
            "render_id": preview["render_id"],
            "points": [
                {
                    "kind": "pixel",
                    "x": (bbox["left"] + bbox["right"]) / 2,
                    "y": (bbox["top"] + bbox["bottom"]) / 2,
                }
            ],
        },
    )
    result = response.json()["results"][0]
    assert result["longitude"] == pytest.approx(112.0, abs=1e-9)
    # Independent WGS84 inverse Mercator expectation, not a linear lat scale.
    assert result["latitude"] == pytest.approx(35.15476639379122, abs=1e-9)
    assert result["latitude"] != pytest.approx(35.0, abs=0.1)


def test_query_validation_and_missing_or_stale_renders_are_reported(
    client: TestClient, preview: dict
) -> None:
    missing = client.post(
        "/api/query",
        json={"render_id": "r-does-not-exist", "points": [{"kind": "pixel", "x": 1, "y": 1}]},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "render_not_found"
    assert client.get("/api/render/r-does-not-exist").status_code == 404
    assert client.get("/api/render/r-does-not-exist/image").status_code == 404

    empty = client.post("/api/query", json={"render_id": preview["render_id"], "points": []})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "invalid_request"
    assert isinstance(empty.json()["error"]["details"], list)

    bad_kind = client.post(
        "/api/query",
        json={"render_id": preview["render_id"], "points": [{"kind": "bogus", "x": 1, "y": 2}]},
    )
    assert bad_kind.status_code == 422
    assert bad_kind.json()["error"]["code"] == "invalid_request"

    too_many = client.post(
        "/api/query",
        json={
            "render_id": preview["render_id"],
            "points": [{"kind": "pixel", "x": 1, "y": 1}] * 513,
        },
    )
    assert too_many.status_code == 422
    assert too_many.json()["error"]["code"] == "invalid_request"

    bad_latitude = client.post(
        "/api/query",
        json={
            "render_id": preview["render_id"],
            "points": [{"kind": "lonlat", "longitude": 0, "latitude": 91}],
        },
    )
    assert bad_latitude.status_code == 422

    # Simulate a stale render: the state revision has advanced beyond the
    # preview's revision. The API must not let the old image answer new state.
    client.app.state.project_state.revision = 2
    stale = client.post(
        "/api/query",
        json={
            "render_id": preview["render_id"],
            "points": [{"kind": "pixel", "x": 573, "y": 586.8}],
        },
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale_render"


def test_preview_store_is_bounded_and_evicts_only_old_renders(client: TestClient) -> None:
    store = client.app.state.render_store
    records = [client.post("/api/render/preview").json() for _ in range(9)]
    assert len({record["render_id"] for record in records}) == 9
    assert client.get(records[0]["image_url"]).status_code == 404
    assert client.get(records[-1]["image_url"]).status_code == 200
    assert store is not None


def test_loaded_project_file_is_reflected_in_project_and_preview(tmp_path: Path) -> None:
    text = default_config_text().replace('name = "Untitled"', 'name = "My project"').replace(
        "region = [107, 117, 30, 40]", "region = [10, 20, -5, 5]"
    )
    path = tmp_path / "custom.toml"
    path.write_text(text, encoding="utf-8")
    loaded = load_project_file(path)
    with TestClient(create_app(loaded.config, source_path=loaded.path)) as custom_client:
        project = custom_client.get("/api/project").json()
        assert project["project"]["name"] == "My project"
        assert project["map"]["region"] == [10.0, 20.0, -5.0, 5.0]
        assert project["source"] == {
            "kind": "file",
            "path": str(path.resolve()),
            "unsaved": False,
        }
        preview = custom_client.post("/api/render/preview").json()
        assert preview["metadata"]["map_bounds"] == {
            "west": 10.0,
            "east": 20.0,
            "south": -5.0,
            "north": 5.0,
        }
        # A different region changes the projected aspect and therefore the
        # automatic height, while the bitmap width still follows layout.width_cm.
        assert preview["metadata"]["image"]["width_px"] == 1063
        assert preview["metadata"]["image"]["height_px"] < 1268
        bbox = preview["metadata"]["axes_bbox_px"]
        response = custom_client.post(
            "/api/query",
            json={
                "render_id": preview["render_id"],
                "points": [
                    {"kind": "pixel", "x": bbox["left"], "y": bbox["top"]},
                    {"kind": "lonlat", "longitude": 10, "latitude": -5},
                ],
            },
        ).json()["results"]
        assert response[0]["longitude"] == pytest.approx(10.0, abs=1e-9)
        assert response[0]["latitude"] == pytest.approx(5.0, abs=1e-9)
        assert response[1]["pixel"]["x"] == pytest.approx(bbox["left"], abs=1e-9)
        assert response[1]["pixel"]["y"] == pytest.approx(bbox["bottom"], abs=1e-9)


def test_missing_web_assets_fail_with_a_recoverable_installation_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import seiscanvas.server.app as server_app

    monkeypatch.setattr(server_app, "web_dist_dir", lambda: tmp_path)
    with pytest.raises(WebAssetsError) as caught:
        create_app()
    message = str(caught.value)
    assert "web assets are missing" in message
    assert "npm ci && npm run build" in message


def test_invalid_project_text_is_never_silently_accepted() -> None:
    with pytest.raises(ValueError):
        parse_project_text("version = 1\n[map]\nregion = [1, 2, 3, 2]\n")
