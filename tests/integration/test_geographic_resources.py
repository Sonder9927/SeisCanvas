from __future__ import annotations

import time

from fastapi.testclient import TestClient

from seiscanvas.geo.cache import publish_cache_bytes, region_key
from seiscanvas.geo.providers import provider_by_id


def _wait_job(client: TestClient, job_id: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/geo/downloads/{job_id}")
        assert response.status_code == 200
        job = response.json()["jobs"][0]
        if job["status"] in {"done", "error"}:
            return job
        time.sleep(0.02)
    raise AssertionError("background geography job did not finish")


def test_geo_download_jobs_report_progress_and_make_cache_available(
    client: TestClient, monkeypatch
) -> None:
    provider = provider_by_id("etopo_2022_surface_60s")
    bounds = tuple(float(value) for value in client.app.state.project_state.config.map.region)

    def fake_download(provider_id, *, bounds, on_progress=None, force=False, **_kwargs):
        if on_progress is not None:
            on_progress(100, 200)
            on_progress(200, 200)
        return publish_cache_bytes(
            provider_id=provider.id,
            dataset_version_id=provider.dataset_version_id,
            region=region_key(bounds),
            filename="etopo_2022_v1_60s_subset.nc",
            data=b"fake validated terrain bytes",
            manifest_fields={
                "provider_id": provider.id,
                "provider_kind": provider.kind,
                "dataset_version_id": provider.dataset_version_id,
                "resolution": "60s",
                "region": region_key(bounds),
                "actual_bounds": list(bounds),
                "license_id": provider.license_id,
                "attribution_text": provider.attribution,
                "vertical_datum": "test datum",
            },
        )

    client.app.state.geo_downloads._downloader = fake_download
    initial_revision = client.get("/api/project").json()["revision"]
    response = client.post(
        "/api/geo/downloads",
        json={"provider_id": provider.id, "bounds": list(bounds)},
    )
    assert response.status_code == 200, response.text
    created = response.json()["jobs"][0]
    assert created["provider_id"] == provider.id
    assert created["status"] in {"queued", "downloading"}
    finished = _wait_job(client, created["id"])
    assert finished["status"] == "done"
    assert finished["bytes_received"] == finished["bytes_total"] == 200
    assert finished["error_code"] is None
    assert finished["cache"] is not None
    listed = client.get("/api/geo/downloads").json()["jobs"]
    assert any(job["id"] == created["id"] and job["status"] == "done" for job in listed)

    project = client.get("/api/project").json()
    assert project["revision"] > initial_revision
    topo = next(layer for layer in project["resources"]["geographic"]["layers"] if layer["id"] == "topography")
    assert topo["status"] == "available" and topo["category"] == "downloaded"
    assert topo["resolution"] == "60s" and topo["provider"] == provider.id
    assert topo["attribution"]
    assert topo["license_id"] == "CC0-1.0"


def test_missing_or_failed_topography_does_not_block_bundled_basemap() -> None:
    from seiscanvas.project.config import default_project_config
    from seiscanvas.server.state import ProjectState

    config = default_project_config()
    config = config.model_copy(update={
        "layers": tuple(
            layer.model_copy(update={"visible": True}) if layer.type == "topography" else layer
            for layer in config.layers
        )
    })
    rendered = ProjectState(config).render_map()
    assert rendered.metadata.basemap.status == "basemap_and_coastline"
    topo = next(layer for layer in rendered.metadata.layers if layer.id == "topography")
    assert topo.status == "unavailable" and topo.detail == "no_local_resource"
    assert rendered.metadata.warnings == []


def test_project_put_schedules_missing_terrain_on_enable_and_region_change(client) -> None:
    calls: list[tuple[str, tuple]] = []

    def fake_start(provider_id, *, bounds=None, force=False):
        calls.append((provider_id, bounds))
        return {"id": f"fake-{len(calls)}"}

    client.app.state.project_state.geo_downloads.start = fake_start
    config = client.get("/api/project").json()["config"]
    topo = next(layer for layer in config["layers"] if layer["type"] == "topography")
    assert topo["visible"] is False
    topo["visible"] = True

    enabled = client.put("/api/project", json=config)
    assert enabled.status_code == 200, enabled.text
    assert calls == [("etopo_2022_surface_60s", (107.0, 117.0, 30.0, 40.0))]

    changed = enabled.json()["config"]
    changed["map"]["region"] = [0.0, 1.0, 0.0, 1.0]
    moved = client.put("/api/project", json=changed)
    assert moved.status_code == 200, moved.text
    assert calls[-1] == ("etopo_2022_surface_60s", (0.0, 1.0, 0.0, 1.0))
    assert len(calls) == 2

    # A repeated region/config does not schedule the same missing demand again.
    client.put("/api/project", json=changed)
    assert len(calls) == 2
