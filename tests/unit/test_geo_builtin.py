from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from seiscanvas.geo.builtin import builtin_assets, builtin_manifest, verify_builtin_assets
from seiscanvas.geo.errors import GeoError
from seiscanvas.geo.providers import (
    default_topography_provider,
    erddap_urls,
    list_providers,
)
from seiscanvas.geo.resources import resolve_geographic_resources
from seiscanvas.project.config import default_project_config


def test_natural_earth_50m_archives_are_bundled_with_provenance_and_checksums() -> None:
    assert verify_builtin_assets() == []
    assets = builtin_assets()
    assert set(assets) == {"coastline", "land", "ocean", "lake", "boundary_country", "boundary_admin1"}
    manifest = builtin_manifest()
    assert manifest["dataset"] == "Natural Earth"
    assert manifest["resolution"] == "1:50m"
    assert manifest["license_id"] == "natural_earth_public_domain"
    assert "terms-of-use" in manifest["license_url"]
    for asset in assets.values():
        assert asset.path.is_file()
        assert asset.sha256 == hashlib.sha256(asset.path.read_bytes()).hexdigest()
        assert asset.bytes == asset.path.stat().st_size
        with zipfile.ZipFile(asset.path) as archive:
            assert {".shp", ".shx", ".dbf"} <= {
                Path(name).suffix.lower() for name in archive.namelist()
            }
            assert archive.testzip() is None
            versions = [name for name in archive.namelist() if name.lower().endswith(".version.txt")]
            assert len(versions) == 1
            assert archive.read(versions[0]).decode().strip() == asset.version


def test_default_map_resolves_all_six_50m_layers_to_bundled_wheel_resources() -> None:
    config = default_project_config()
    resolved = resolve_geographic_resources(config, base_dir=Path.cwd())
    for layer_id in ("ocean", "land", "lake", "coastline", "boundary_country", "boundary_admin1"):
        resource = resolved[layer_id]
        assert resource.status == "available"
        assert resource.reason == "bundled_50m"
        assert resource.category == "builtin"
        assert resource.resolution == "50m"
        assert resource.path is not None and resource.path.suffix == ".zip"
        assert resource.path.is_relative_to(Path(__file__).resolve().parents[2] / "src" / "seiscanvas" / "geo" / "data")
    assert resolved["topography"].status == "unavailable"
    assert resolved["topography"].provider_id == "etopo_2022_surface_60s"
    assert resolved["boundary_country"].version == "5.1.0"
    assert resolved["land"].license_id == "natural_earth_public_domain"


def test_explicit_local_file_and_10m_catalog_are_not_overridden_by_bundled_layer(tmp_path: Path) -> None:
    config = default_project_config()
    layers = tuple(
        layer.model_copy(update={"source": "file", "path": "custom_coast.geojson"})
        if layer.type == "coastline"
        else layer
        for layer in config.layers
    )
    config = config.model_copy(update={"layers": layers})
    custom = tmp_path / "custom_coast.geojson"
    custom.write_text('{"type":"LineString","coordinates":[[0,0],[1,1]]}', encoding="utf-8")
    resource = resolve_geographic_resources(config, base_dir=tmp_path)["coastline"]
    assert resource.status == "available"
    assert resource.category == "custom"
    assert resource.path == custom
    assert resource.reason == "local_file"

    providers = {provider.id: provider for provider in list_providers()}
    assert {
        "natural_earth_land_10m", "natural_earth_ocean_10m", "natural_earth_lake_10m",
        "natural_earth_boundary_country_10m", "natural_earth_boundary_admin1_10m",
        "natural_earth_coastline_10m", "etopo_2022_surface_60s", "etopo_2022_surface_15s",
    } <= set(providers)
    assert all("10m" in item.resolution for item in providers.values() if item.id.startswith("natural_earth_") and item.kind != "coastline")


def test_default_etopo_is_60_arc_seconds_and_60s_large_region_is_tiled() -> None:
    provider = default_topography_provider()
    assert provider.id == "etopo_2022_surface_60s"
    assert provider.resolution == "60s"
    one = erddap_urls((110.0, 111.0, 30.0, 31.0), dataset_id=provider.erddap_dataset or "", max_span_degrees=provider.max_span_degrees)
    assert len(one) == 1
    assert "ETOPO_2022_v1_60s.nc?" in one[0]
    many = erddap_urls((58.0, 119.0, 30.0, 31.0), dataset_id=provider.erddap_dataset or "", max_span_degrees=provider.max_span_degrees)
    assert len(many) == 2
    # The 60s edge guard skips the shared boundary centre, preventing duplicate coords.
    assert "[(118.016668):1:(119.000000)]" in many[1]
    # The historical 15s request limit and exact URL remain unchanged.
    with pytest.raises(GeoError, match="limited"):
        erddap_urls((-100.0, 100.0, -5.0, 5.0))


def test_auto_terrain_demand_tracks_enable_and_region_change_once() -> None:
    from seiscanvas.server.state import ProjectState

    state = ProjectState(default_project_config())
    calls: list[tuple[str, tuple]] = []

    class DummyManager:
        def start(self, provider_id, *, bounds=None, force=False):
            calls.append((provider_id, bounds))
            return {"id": f"job-{len(calls)}"}

    state.geo_downloads = DummyManager()  # type: ignore[assignment]
    original = state.config
    state.schedule_auto_terrain_downloads(None)
    assert calls == []  # default topography is hidden; startup does not fetch it.

    changed = original.model_copy(update={
        "layers": tuple(
            layer.model_copy(update={"visible": True}) if layer.type == "topography" else layer
            for layer in original.layers
        )
    })
    state.update_config(changed)
    state.schedule_auto_terrain_downloads(original)
    assert calls == [("etopo_2022_surface_60s", tuple(changed.map.region))]

    # Unrelated edits with the same visible terrain/region do not re-download.
    state.update_config(changed)
    state.schedule_auto_terrain_downloads(changed)
    assert len(calls) == 1

    # A new map region is new demand, and repeats of the same region are not.
    moved = changed.model_copy(update={
        "map": changed.map.model_copy(update={"region": (0.0, 1.0, 0.0, 1.0)})
    })
    state.update_config(moved)
    state.schedule_auto_terrain_downloads(changed)
    assert calls[-1] == ("etopo_2022_surface_60s", (0.0, 1.0, 0.0, 1.0))
    state.schedule_auto_terrain_downloads(moved)
    assert len(calls) == 2


def test_startup_schedules_enabled_missing_terrain_but_skips_valid_cache(monkeypatch) -> None:
    from seiscanvas.geo.cache import publish_cache_bytes, region_key
    from seiscanvas.geo.downloads import GeoDownloadManager
    from seiscanvas.geo.providers import provider_by_id
    from seiscanvas.server.app import create_app

    calls: list[tuple[str, tuple]] = []

    def fake_start(self, provider_id, *, bounds=None, force=False):
        calls.append((provider_id, bounds))
        return {"id": "startup-job"}

    monkeypatch.setattr(GeoDownloadManager, "start", fake_start)
    base = default_project_config()
    enabled = base.model_copy(update={
        "layers": tuple(
            layer.model_copy(update={"visible": True}) if layer.type == "topography" else layer
            for layer in base.layers
        )
    })
    create_app(enabled)
    assert calls == [("etopo_2022_surface_60s", tuple(enabled.map.region))]

    calls.clear()
    provider = provider_by_id("etopo_2022_surface_60s")
    publish_cache_bytes(
        provider_id=provider.id,
        dataset_version_id=provider.dataset_version_id,
        region=region_key(tuple(enabled.map.region)),
        filename="startup-cache.nc",
        data=b"valid test manifest bytes",
        manifest_fields={"license_id": provider.license_id},
    )
    create_app(enabled)
    assert calls == []


def test_bundled_default_map_preview_and_all_exports_use_the_same_figure() -> None:
    from seiscanvas.io.registry import load_project_data
    from seiscanvas.render.engine import render_coordinate_map, render_export_bytes

    config = default_project_config()
    data = load_project_data(config, Path.cwd())
    preview = render_coordinate_map(config, data, Path.cwd())
    assert preview.metadata.basemap.status == "basemap_and_coastline"
    png, metadata = render_export_bytes(config, data, Path.cwd(), fmt="png", dpi=150)
    assert png == preview.png
    assert metadata["image_metadata"] == preview.metadata.model_dump(mode="json")
    pdf, _ = render_export_bytes(config, data, Path.cwd(), fmt="pdf", dpi=150)
    svg, _ = render_export_bytes(config, data, Path.cwd(), fmt="svg", dpi=150)
    assert pdf.startswith(b"%PDF-")
    assert b"<svg" in svg[:500] and b"</svg>" in svg[-500:]
