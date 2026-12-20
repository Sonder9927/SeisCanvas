from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import replace

import numpy as np
import pytest
import rasterio
import shapefile
import xarray as xr
from rasterio.transform import from_origin

from seiscanvas.geo.cache import cache_root, provider_cache_dir, valid_cache_entry
from seiscanvas.geo.errors import GeoError
from seiscanvas.geo.providers import (
    _PROVIDERS_BY_ID,
    cached_provider_entry,
    download_provider,
    erddap_urls,
    provider_by_id,
)
from seiscanvas.geo.readers import (
    read_earthquakes,
    read_line_features,
    read_terrain,
    validate_coastline_zip,
)


def _terrain_dataset_bytes(bounds=(0.0, 0.5, 0.0, 0.5)) -> bytes:
    west, east, south, north = bounds
    lon = np.linspace(west, east, 3)
    lat = np.linspace(south, north, 3)
    values = np.arange(9.0).reshape(3, 3)
    dataset = xr.Dataset(
        {"z": (("latitude", "longitude"), values)},
        coords={"latitude": lat, "longitude": lon},
    )
    return dataset.to_netcdf()


class _FakeResponse:
    def __init__(self, payload: bytes, url: str, status: int = 200) -> None:
        self._stream = io.BytesIO(payload)
        self.status = status
        self.headers = {
            "Content-Length": str(len(payload)),
            "Content-Type": "application/octet-stream",
        }
        self.url = url

    def read(self, amount: int = -1) -> bytes:
        return self._stream.read(amount)

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None


class _FakeOpener:
    def __init__(self, response: bytes | Exception) -> None:
        self.response = response
        self.requests = []

    def open(self, request, timeout=30):
        self.requests.append(request.full_url)
        if isinstance(self.response, Exception):
            raise self.response
        return _FakeResponse(self.response, request.full_url)


def test_erddap_urls_respect_zero_to_360_and_split_the_seam() -> None:
    one = erddap_urls((107.0, 117.0, 30.0, 40.0))
    assert one == (
        "https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.nc?"
        "z[(30.000000):1:(40.000000)][(107.000000):1:(117.000000)]",
    )
    nz = erddap_urls((169.0, 181.0, -44.0, -33.0))
    assert len(nz) == 1 and "[(169.000000):1:(181.000000)]" in nz[0]
    split = erddap_urls((-10.0, 10.0, -5.0, 5.0))
    assert len(split) == 2
    assert "[(350.000000):1:(360.000000)]" in split[0]
    assert "[(0.000000):1:(10.000000)]" in split[1]
    with pytest.raises(GeoError, match="limited"):
        erddap_urls((-100.0, 100.0, -5.0, 5.0))


def test_cache_requires_validated_manifest_and_matching_hash(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "cache"))
    assert cache_root() == tmp_path / "cache"
    from seiscanvas.geo.cache import publish_cache_bytes

    entry = publish_cache_bytes(
        provider_id="unit",
        dataset_version_id="v1",
        region="global",
        filename="file.bin",
        data=b"hello",
        manifest_fields={"license_id": "CC0-1.0"},
    )
    assert valid_cache_entry("unit", "v1") is not None
    assert entry.manifest["sha256"] == hashlib.sha256(b"hello").hexdigest()
    entry.path.write_bytes(b"tampered")
    assert valid_cache_entry("unit", "v1") is None
    manifest = json.loads((provider_cache_dir("unit", "v1") / "manifest.json").read_text())
    assert manifest["validated"] is True


def test_line_readers_parse_geojson_multisegment_dat_and_shapefile_zip(tmp_path) -> None:
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "MultiLineString",
                    "coordinates": [[[0, 0], [1, 1]], [[2, 2], [3, 3]]],
                },
                "properties": {},
            }
        ],
    }
    gj = tmp_path / "fault.geojson"
    gj.write_text(json.dumps(geojson), encoding="utf-8")
    lines = read_line_features(gj)
    assert len(lines) == 2 and lines[0][1].tolist() == [1.0, 1.0]

    dat = tmp_path / "fault.dat"
    dat.write_text("# header\n>segment\n0 0\n1 1\n2 2\n>seg2\n3 3\n4 4\n", encoding="utf-8")
    lines = read_line_features(dat)
    assert len(lines) == 2 and lines[1][0].tolist() == [3.0, 3.0]

    shp = tmp_path / "line.shp"
    writer = shapefile.Writer(str(shp), shapeType=shapefile.POLYLINE)
    writer.field("name", "C")
    writer.line([[[0, 0], [1, 1]], [[2, 2], [3, 3]]])
    writer.record("a")
    writer.close()
    for suffix in (".shx", ".dbf"):
        shp.with_suffix(suffix).write_bytes(shp.with_suffix(suffix).read_bytes())
    archive = tmp_path / "line.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for suffix in (".shp", ".shx", ".dbf"):
            zf.write(shp.with_suffix(suffix), arcname=f"line{suffix}")
        zf.writestr("line.prj", 'GEOGCS["GCS_WGS_1984",DATUM["WGS_1984"]]')
        zf.writestr("line.cpg", "UTF-8")
    lines = read_line_features(archive)
    assert len(lines) == 2 and lines[0].shape == (2, 2)
    with pytest.raises(GeoError, match="unsafe"):
        validate_coastline_zip(
            (lambda: (
                lambda buffer: (
                    zipfile.ZipFile(buffer, "w").writestr("../evil.shp", b"x"),
                    buffer.getvalue(),
                )[1]
            )(io.BytesIO()))()
        )


def test_terrain_netcdf_geotiff_and_earthquakes(tmp_path) -> None:
    nc = tmp_path / "terrain.nc"
    nc.write_bytes(_terrain_dataset_bytes((0.0, 2.0, 0.0, 2.0)))
    grid = read_terrain(nc)
    assert grid.values.shape == (3, 3)
    values = grid.sample(np.array([0.5]), np.array([0.5]))
    assert values[0] == pytest.approx(2.0)

    tif = tmp_path / "terrain.tif"
    row = np.array([[1, 2, 3], [4, 5, 6], [7, 8, 9]], dtype="float32")
    with rasterio.open(
        tif,
        "w",
        driver="GTiff",
        width=3,
        height=3,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(0.0, 2.0, 1.0, 1.0),
    ) as dataset:
        dataset.write(row, 1)
    geotiff = read_terrain(tif)
    assert geotiff.latitude[-1] == pytest.approx(1.5)  # pixel centre, ascending
    assert geotiff.sample(np.array([0.5]), np.array([0.5])).item() == pytest.approx(4.0)

    csv = tmp_path / "eq.csv"
    csv.write_text("lon,lat,depth,magnitude\n1,2,10,4.5\n2,3,20,5.0\n", encoding="utf-8")
    earthquakes = read_earthquakes(csv)
    assert earthquakes.magnitude.tolist() == [4.5, 5.0]
    assert earthquakes.depth.tolist() == [10.0, 20.0]


def test_coastline_download_publishes_only_after_full_checksum_validation(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "cache"))
    payload = b"not actually a zip"
    with pytest.raises(GeoError, match="checksum"):
        download_provider(
            "natural_earth_coastline_110m",
            timeout=1,
            opener=_FakeOpener(payload),
        )
    assert cached_provider_entry("natural_earth_coastline_110m") is None
    assert not (tmp_path / "cache" / "geo" / "natural_earth_coastline_110m").exists()

    # A structurally invalid ZIP with the correct checksum must also fail.
    fake_sha = hashlib.sha256(payload).hexdigest()
    original = provider_by_id("natural_earth_coastline_110m")
    fake_provider = replace(original, expected_sha256=fake_sha)
    _PROVIDERS_BY_ID[original.id] = fake_provider
    try:
        with pytest.raises(GeoError, match="ZIP"):
            download_provider(original.id, timeout=1, opener=_FakeOpener(payload))
    finally:
        _PROVIDERS_BY_ID[original.id] = original
    assert cached_provider_entry(original.id) is None


def test_terrain_download_validates_netcdf_and_caches_manifest(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "cache"))
    payload = _terrain_dataset_bytes((0.0, 0.5, 0.0, 0.5))
    opener = _FakeOpener(payload)
    entry = download_provider(
        "etopo_2022_surface_15s",
        bounds=(0.0, 0.5, 0.0, 0.5),
        timeout=1,
        opener=opener,
    )
    assert len(opener.requests) == 1
    assert entry.manifest["validated"] is True
    assert entry.manifest["license_id"] == "CC0-1.0"
    assert entry.manifest["actual_bounds"] == pytest.approx([0.0, 0.5, 0.0, 0.5])
    assert entry.path.suffix == ".nc"
    assert cached_provider_entry(
        "etopo_2022_surface_15s", bounds=(0.0, 0.5, 0.0, 0.5)
    ) is not None
    grid = read_terrain(entry.path)
    assert grid.sample(np.array([0.25]), np.array([0.25]))[0] == pytest.approx(4.0)


def test_etopo60_is_the_default_regional_download_and_cached_region_is_reused(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "cache"))
    bounds = (0.0, 0.5, 0.0, 0.5)
    opener = _FakeOpener(_terrain_dataset_bytes(bounds))
    first = download_provider("etopo_2022_surface_60s", bounds=bounds, timeout=1, opener=opener)
    assert len(opener.requests) == 1
    assert "ETOPO_2022_v1_60s.nc?" in opener.requests[0]
    assert first.manifest["resolution"] == "60s"
    assert first.manifest["requested_bounds"] == pytest.approx(list(bounds))
    # A second call for the same provider+region must return the validated cache
    # without opening any network response (the raising opener would fail it).
    second = download_provider(
        "etopo_2022_surface_60s", bounds=bounds, timeout=1,
        opener=_FakeOpener(RuntimeError("cache should prevent a second request")),
    )
    assert second.path == first.path
    assert second.manifest["resolution"] == "60s"


def _tiny_area_shapefile_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for suffix in (".shp", ".shx", ".dbf"):
            archive.writestr(f"ne_10m_land{suffix}", b"not-a-real-shapefile")
        archive.writestr("ne_10m_land.prj", "GEOGCS[\"WGS 84\"]")
    return buffer.getvalue()


def test_generic_land_10m_vector_download_uses_expected_sha_and_global_region(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "cache"))
    payload = _tiny_area_shapefile_zip()
    original = provider_by_id("natural_earth_land_10m")
    fake = replace(original, expected_sha256=hashlib.sha256(payload).hexdigest())
    _PROVIDERS_BY_ID[original.id] = fake
    try:
        opener = _FakeOpener(payload)
        entry = download_provider("natural_earth_land_10m", timeout=1, opener=opener)
    finally:
        _PROVIDERS_BY_ID[original.id] = original
    assert opener.requests == [original.url]
    assert entry.path.name == "ne_10m_land.zip"
    assert entry.manifest["provider_kind"] == "land"
    assert entry.manifest["resolution"] == "10m"
    assert cached_provider_entry("natural_earth_land_10m") is not None
