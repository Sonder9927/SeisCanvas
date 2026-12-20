"""Validated, explicitly authorised provider downloads for terrain and coastlines.

No function here is called at application startup or while rendering. A user
action must call :func:`download_provider`; the caller supplies the project's
map bounds for the ERDDAP terrain subset.
"""

from __future__ import annotations

import hashlib
import math
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import numpy as np

from seiscanvas.geo.cache import CacheEntry, publish_cache_bytes, region_key, valid_cache_entry
from seiscanvas.geo.errors import GeoError

USER_AGENT = "SeisCanvas/0.1.0 (+geographic provider; explicit download)"
MAX_DOWNLOAD_BYTES = 512_000_000
_ALLOWED_HOSTS = {
    "naturalearth.s3.amazonaws.com",
    "oceanwatch.pifsc.noaa.gov",
}


class HttpResponse(Protocol):
    status: int
    headers: Any

    def read(self, amount: int = -1) -> bytes: ...

    def __enter__(self): ...

    def __exit__(self, *args: object) -> None: ...


@dataclass(frozen=True, slots=True)
class GeoProvider:
    id: str
    kind: str
    dataset_version_id: str
    display_name: str
    resolution: str
    format: str
    license_id: str
    license_url: str
    attribution: str
    attribution_required: bool
    not_for_navigation: bool
    url: str | None
    expected_sha256: str | None
    size_bytes: int | None
    note: str | None = None
    erddap_dataset: str | None = None
    max_span_degrees: float = 180.0

    def as_api(self) -> dict[str, Any]:
        return asdict(self)


_COASTLINE_LICENCE_URL = "https://www.naturalearthdata.com/about/terms-of-use/"
_ETOPO_LICENCE_URL = (
    "https://www.ncei.noaa.gov/access/metadata/landing-page/bin/"
    "iso?id=gov.noaa.ngdc.mgg.dem:etopo_2022;view=xml;responseType=text/xml"
)
_ETOPO_ATTRIBUTION = (
    "NOAA National Centers for Environmental Information. 2022: ETOPO 2022 15 "
    "Arc-Second Global Relief Model. NOAA National Centers for Environmental "
    "Information. https://doi.org/10.25921/fd45-gt74. Accessed 2026-12-17."
)


def _coastline_provider(
    resolution: str,
    version_id: str,
    expected_sha256: str,
    size_bytes: int,
) -> GeoProvider:
    url = (
        f"https://naturalearth.s3.amazonaws.com/{resolution}_physical/"
        f"ne_{resolution}_coastline.zip?versionId={version_id}"
    )
    return GeoProvider(
        id=f"natural_earth_coastline_{resolution}",
        kind="coastline",
        dataset_version_id=(
            f"ne_coastline_{resolution}_sha256_{expected_sha256}"
        ),
        display_name=f"Natural Earth coastline 1:{resolution}",
        resolution=resolution,
        format="zip/shapefile",
        license_id="natural_earth_public_domain",
        license_url=_COASTLINE_LICENCE_URL,
        attribution="Made with Natural Earth.",
        attribution_required=False,
        not_for_navigation=False,
        url=url,
        expected_sha256=expected_sha256,
        size_bytes=size_bytes,
        note="bbox east may be 180.00000044°; tolerate floating overshoot",
    )


def _natural_earth_10m_provider(
    kind: str,
    asset: str,
    *,
    display_name: str,
    version_label: str,
    expected_sha256: str,
    size_bytes: int,
) -> GeoProvider:
    group = "10m_cultural" if kind.startswith("boundary_") else "10m_physical"
    filename = f"ne_10m_{asset}.zip"
    url = f"https://naturalearth.s3.amazonaws.com/{group}/{filename}"
    return GeoProvider(
        id=f"natural_earth_{kind}_10m",
        kind=kind,
        dataset_version_id=f"ne_{kind}_10m_sha256_{expected_sha256}",
        display_name=display_name,
        resolution="10m",
        format="zip/shapefile",
        license_id="natural_earth_public_domain",
        license_url=_COASTLINE_LICENCE_URL,
        attribution="Made with Natural Earth.",
        attribution_required=False,
        not_for_navigation=False,
        url=url,
        expected_sha256=expected_sha256,
        size_bytes=size_bytes,
        note=f"Natural Earth embedded topic version {version_label}; SHA-256 is the version pin.",
    )


PROVIDERS: tuple[GeoProvider, ...] = (
    _coastline_provider(
        "110m",
        "bfe13oET4y5D2LgIT1XQFxya38nMaYlc",
        "664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817",
        85352,
    ),
    _coastline_provider(
        "50m",
        "JGeWjMtk0ugHfGFxdAGHgiLeEltMQ2.D",
        "640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde",
        455936,
    ),
    _coastline_provider(
        "10m",
        "Ejm2Yg2h6.L.NWzjo_620Oh1FTAlvlri",
        "bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017",
        3069451,
    ),
    _natural_earth_10m_provider(
        "land", "land", display_name="Natural Earth land 1:10m", version_label="5.1.1",
        expected_sha256="e547d749445eaa0964aba76738090ec88f5e63c4585122170f98c67a7ea922dc",
        size_bytes=3269070,
    ),
    _natural_earth_10m_provider(
        "ocean", "ocean", display_name="Natural Earth ocean 1:10m", version_label="5.1.1",
        expected_sha256="db626fcd5d50b096b156c78a2cc95011b39f32a61b4e47d147e3f7a77b8b2719",
        size_bytes=3189765,
    ),
    _natural_earth_10m_provider(
        "lake", "lakes", display_name="Natural Earth lakes 1:10m", version_label="5.0.0",
        expected_sha256="0803a06f9c3cb4671d89b68c48b142aad9366ba40f665245e12a913fbc61722a",
        size_bytes=2349685,
    ),
    _natural_earth_10m_provider(
        "boundary_country", "admin_0_boundary_lines_land",
        display_name="Natural Earth country boundaries 1:10m", version_label="5.1.0",
        expected_sha256="16ead035f539c8b6c23650c5845d86ad3556553e7456bdf9b4730210f26aacbe",
        size_bytes=1036202,
    ),
    _natural_earth_10m_provider(
        "boundary_admin1", "admin_1_states_provinces_lines",
        display_name="Natural Earth admin-1 boundaries 1:10m", version_label="5.1.0",
        expected_sha256="86acd56ce6c0e47f5fa79725591533b5766f26d6ed1437b086f2b8d4028fe456",
        size_bytes=5993148,
    ),
    GeoProvider(
        id="etopo_2022_surface_60s",
        kind="terrain",
        dataset_version_id="etopo_2022_v1_60s",
        display_name="ETOPO 2022 60 arc-second ice surface (NOAA PIFSC ERDDAP subset)",
        resolution="60s",
        format="NetCDF",
        license_id="CC0-1.0",
        license_url=_ETOPO_LICENCE_URL,
        attribution=_ETOPO_ATTRIBUTION,
        attribution_required=False,
        not_for_navigation=True,
        url=None,
        expected_sha256=None,
        size_bytes=None,
        note="regional NOAA ERDDAP subset; default terrain; tiled at <=60x60 degree requests",
        erddap_dataset="ETOPO_2022_v1_60s",
        max_span_degrees=60.0,
    ),
    GeoProvider(
        id="etopo_2022_surface_15s",
        kind="terrain",
        dataset_version_id="etopo_2022_v1_15s",
        display_name="ETOPO 2022 15 arc-second ice surface (NOAA PIFSC ERDDAP subset)",
        resolution="15s",
        format="NetCDF",
        license_id="CC0-1.0",
        license_url=_ETOPO_LICENCE_URL,
        attribution=_ETOPO_ATTRIBUTION,
        attribution_required=False,
        not_for_navigation=True,
        url=None,
        expected_sha256=None,
        size_bytes=None,
        note=(
            "regional ERDDAP subset; dynamic response metadata makes the response "
            "SHA a local file identity, not a static version pin. Longitude is requested in 0–360°."
        ),
        erddap_dataset="ETOPO_2022_v1_15s",
        max_span_degrees=180.0,
    ),
)
_PROVIDERS_BY_ID = {provider.id: provider for provider in PROVIDERS}
_COASTLINE_BY_RESOLUTION = {
    provider.resolution: provider for provider in PROVIDERS if provider.kind == "coastline"
}


def list_providers(kind: str | None = None) -> tuple[GeoProvider, ...]:
    return tuple(
        provider for provider in PROVIDERS if kind is None or provider.kind == kind
    )


def provider_by_id(provider_id: str) -> GeoProvider:
    try:
        return _PROVIDERS_BY_ID[provider_id]
    except KeyError as exc:
        raise GeoError("provider.unknown", f"unknown geographic provider {provider_id!r}") from exc


def coastline_provider_for(resolution: str) -> GeoProvider:
    try:
        return _COASTLINE_BY_RESOLUTION[resolution]
    except KeyError as exc:
        raise GeoError("provider.unknown", f"unknown coastline resolution {resolution!r}") from exc


def default_topography_provider() -> GeoProvider:
    return provider_by_id("etopo_2022_surface_60s")


def vector_provider_for(kind: str, resolution: str) -> GeoProvider | None:
    """Return a downloadable Natural Earth provider for a layer kind/resolution."""

    for provider in PROVIDERS:
        if provider.kind == kind and provider.resolution == resolution:
            return provider
    return None


def _intervals(low: float, high: float, width: float) -> list[tuple[float, float]]:
    parts: list[tuple[float, float]] = []
    current = low
    while high - current > 1e-12:
        stop = min(high, current + width)
        parts.append((current, stop))
        current = stop
    return parts


def erddap_urls(
    bounds: tuple[float, float, float, float],
    *,
    dataset_id: str = "ETOPO_2022_v1_15s",
    max_span_degrees: float = 180.0,
) -> tuple[str, ...]:
    """Build verified NOAA PIFSC ERDDAP regional-subset URLs.

    The default 15 arc-second dataset keeps the historical <180° request limit.
    The 60 arc-second default uses ≤60° x ≤60° tiles so a large map is fetched
    in bounded pieces rather than as a global high-resolution response.
    """

    west, east, south, north = bounds
    base = f"https://oceanwatch.pifsc.noaa.gov/erddap/griddap/{dataset_id}.nc?"
    if not all(math.isfinite(value) for value in bounds) or not (west < east and south < north):
        raise GeoError("provider.invalid_request", "terrain request bounds are invalid")
    span = east - west
    if span > 360.0 or not (0.0 < max_span_degrees <= 360.0):
        raise GeoError(
            "provider.too_large",
            f"the ERDDAP subset is limited to regions narrower than {max_span_degrees:g}° per tile",
        )
    width = min(max_span_degrees, span)
    if span > max_span_degrees + 1e-12 and dataset_id == "ETOPO_2022_v1_15s":
        raise GeoError(
            "provider.too_large",
            "the 15 arc-second ERDDAP subset is limited to regions narrower than 180°",
        )
    west_360 = west % 360.0
    unwrapped_east = west_360 + span
    # ERDDAP grid centres sit half a cell from integer degree nodes.  Advance
    # the next 60s tile just past the shared edge centre so concatenation has
    # no duplicate longitude/latitude coordinate.
    edge_guard = (1.0 / 60.0 + 1e-6) if dataset_id.endswith("_60s") else 0.0
    lon_parts: list[tuple[float, float]] = []
    current = west_360
    while current < unwrapped_east - 1e-12:
        stop = min(current + width, unwrapped_east)
        # Never let one request cross ERDDAP's 0/360 seam.
        seam = 360.0 if current < 360.0 else 720.0
        stop = min(stop, seam)
        if stop <= current:
            raise GeoError("provider.invalid_request", "cannot convert terrain request to 0–360 longitude")
        start_part = current if current < 360.0 else current - 360.0
        stop_part = stop if stop <= 360.0 else stop - 360.0
        lon_parts.append((start_part, stop_part))
        current = stop
        if edge_guard and current < unwrapped_east - 1e-12:
            current += edge_guard
    lat_parts = _intervals(south, north, max_span_degrees)
    if edge_guard:
        lat_parts = [
            (low + (edge_guard if index else 0.0), high)
            for index, (low, high) in enumerate(lat_parts)
        ]
    return tuple(
        f"{base}z[({lat_low:.6f}):1:({lat_high:.6f})][({part_west:.6f}):1:({part_east:.6f})]"
        for lat_low, lat_high in lat_parts
        for part_west, part_east in lon_parts
    )


def _allowed_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
        raise GeoError(
            "provider.permission_or_license",
            f"download host is not in the frozen provider allowlist: {parsed.hostname!r}",
        )


def _fetch_bytes(
    url: str,
    *,
    timeout: float,
    max_bytes: int,
    opener=None,
    retries: int = 2,
    on_progress: Callable[[int, int | None], None] | None = None,
) -> tuple[bytes, int, str, int | None, str | None]:
    """Fetch a URL with HTTPS/host/size checks. Returns bytes and HTTP evidence."""

    _allowed_url(url)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = (
                opener.open(request, timeout=timeout)
                if opener is not None
                else urlopen(request, timeout=timeout)
            )
            with response:
                status = int(getattr(response, "status", 200))
                if status != 200:
                    raise GeoError(f"provider.http_{status}", f"HTTP {status} from {url}", retryable=True)
                headers = getattr(response, "headers", {})
                content_length = headers.get("Content-Length") if headers else None
                length = int(content_length) if content_length is not None else None
                if length is not None and length > max_bytes:
                    raise GeoError(
                        "provider.too_large",
                        f"response Content-Length {length} exceeds the configured limit {max_bytes}",
                    )
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise GeoError(
                            "provider.too_large",
                            f"response exceeded the configured limit {max_bytes}",
                        )
                    chunks.append(chunk)
                    if on_progress is not None:
                        on_progress(total, length)
                final_url = getattr(response, "url", url) or url
                return b"".join(chunks), status, final_url, length, headers.get("Content-Type")
        except HTTPError as exc:
            last_error = GeoError(
                f"provider.http_{exc.code}", f"HTTP {exc.code} from {url}", retryable=exc.code in {408, 429} or exc.code >= 500
            )
            if not last_error.retryable:
                raise last_error from exc
        except GeoError as exc:
            if not exc.retryable:
                raise
            last_error = exc
        except (URLError, TimeoutError, OSError) as exc:
            last_error = GeoError(
                "provider.timeout" if "timed out" in str(exc).lower() else "provider.offline",
                f"download failed: {exc}",
                retryable=True,
            )
        if attempt < retries:
            time.sleep(0.25 * (2**attempt))
    if isinstance(last_error, GeoError):
        raise last_error
    raise GeoError("provider.offline", f"download failed: {last_error}")


def _terrain_validate_and_combine(parts: list[bytes], bounds: tuple[float, float, float, float], resolution: str = "15s") -> tuple[bytes, dict[str, Any]]:
    import xarray as xr

    from seiscanvas.geo.readers import read_terrain

    if not parts:
        raise GeoError("provider.invalid_format", "no terrain response was received")
    datasets: list[xr.Dataset] = []
    temporary_paths: list[Path] = []
    try:
        for index, part in enumerate(parts):
            handle = tempfile.NamedTemporaryFile(suffix=f".{index}.nc", delete=False)
            handle.write(part)
            handle.close()
            temporary_paths.append(Path(handle.name))
            try:
                grid = read_terrain(temporary_paths[-1])
            except Exception as exc:
                raise GeoError("provider.invalid_format", f"terrain response is invalid: {exc}") from exc
            if grid.longitude.size < 2 or grid.latitude.size < 2:
                raise GeoError("provider.invalid_format", "terrain response has fewer than 2 grid nodes")
            if not np.any(np.isfinite(grid.values)):
                raise GeoError("provider.invalid_format", "terrain response has no finite elevation values")
            datasets.append(
                xr.Dataset(
                    {"z": (("latitude", "longitude"), grid.values)},
                    coords={"latitude": grid.latitude, "longitude": grid.longitude},
                    attrs={"source": f"NOAA PIFSC ERDDAP ETOPO_2022_v1_{resolution}"},
                )
            )
        if len(datasets) == 1:
            combined = datasets[0]
        else:
            try:
                combined = xr.combine_by_coords(datasets, combine_attrs="override")
            except Exception as exc:
                raise GeoError(
                    "provider.invalid_format",
                    f"terrain response tiles cannot be combined: {exc}",
                ) from exc
            combined = combined.sortby("latitude").sortby("longitude")
        west, east, south, north = bounds
        if west < 0.0 and east <= 180.0:
            longitudes = combined["longitude"].values
            shifted = np.where(longitudes > 180.0, longitudes - 360.0, longitudes)
            combined = combined.assign_coords(longitude=shifted).isel(
                longitude=np.argsort(shifted)
            )
        # verify the returned centres are within the requested rectangle (with
        # the slight inward offset documented for ERDDAP), and report actual.
        actual = (
            float(combined["longitude"].values.min()),
            float(combined["longitude"].values.max()),
            float(combined["latitude"].values.min()),
            float(combined["latitude"].values.max()),
        )
        arc_seconds = int(resolution[:-1]) if resolution.endswith("s") and resolution[:-1].isdigit() else 15
        tolerance = max(1e-4, 2.0 / arc_seconds)
        for lat_value in (actual[2], actual[3]):
            if not (south - tolerance <= lat_value <= north + tolerance):
                raise GeoError("provider.invalid_format", "terrain latitude centres fall outside the request")
        if len(datasets) == 1:
            for lon_value in (actual[0], actual[1]):
                if not (west - tolerance <= lon_value <= east + tolerance):
                    raise GeoError("provider.invalid_format", "terrain longitude centres fall outside the request")
        with tempfile.NamedTemporaryFile(suffix=".nc", delete=False) as handle:
            target = Path(handle.name)
        try:
            combined.to_netcdf(target)
            bytes_out = target.read_bytes()
        finally:
            target.unlink(missing_ok=True)
        return bytes_out, {
            "requested_bounds": list(bounds),
            "actual_bounds": list(actual),
            "units": "m",
            "vertical_datum": "EGM2008 (ETOPO 2022 surface)",
            "resolution": resolution,
            "crs": "EPSG:4326 (longitudes in 0–360 for dynamic subset)",
        }
    finally:
        for path in temporary_paths:
            path.unlink(missing_ok=True)


def download_provider(
    provider_id: str,
    *,
    bounds: tuple[float, float, float, float] | None = None,
    timeout: float = 30.0,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    opener=None,
    force: bool = False,
    on_progress: Callable[[int, int | None], None] | None = None,
) -> CacheEntry:
    """Download, verify, and atomically publish one provider response.

    An existing validated cache entry for the same provider and region is
    reused unless ``force`` is set.  ``on_progress`` receives cumulative bytes
    received and the total Content-Length when the server supplied it.
    """

    provider = provider_by_id(provider_id)
    if not force:
        existing = cached_provider_entry(provider_id, bounds=bounds)
        if existing is not None:
            if on_progress is not None:
                size = existing.path.stat().st_size
                on_progress(size, size)
            return existing
    retrieved_at = datetime.now(UTC).isoformat()
    if provider.kind != "terrain":
        assert provider.url is not None and provider.expected_sha256 is not None
        data, status, final_url, content_length, content_type = _fetch_bytes(
            provider.url, timeout=timeout, max_bytes=max_bytes, opener=opener,
            on_progress=on_progress,
        )
        digest = hashlib.sha256(data).hexdigest()
        if digest != provider.expected_sha256:
            raise GeoError(
                "provider.checksum_mismatch",
                f"checksum mismatch (SHA-256) for {provider.id}: expected "
                f"{provider.expected_sha256}, got {digest}",
            )
        from seiscanvas.geo.readers import validate_coastline_zip

        validate_coastline_zip(data)
        vector_filename = Path(urlparse(provider.url).path).name
        entry = publish_cache_bytes(
            provider_id=provider.id,
            dataset_version_id=provider.dataset_version_id,
            region="global",
            filename=vector_filename,
            data=data,
            manifest_fields={
                "provider_id": provider.id,
                "provider_kind": provider.kind,
                "dataset_version_id": provider.dataset_version_id,
                "display_name": provider.display_name,
                "resolution": provider.resolution,
                "format": provider.format,
                "source_url": provider.url,
                "final_url": final_url,
                "retrieved_at": retrieved_at,
                "http_status": status,
                "content_length": content_length,
                "content_type": content_type,
                "license_id": provider.license_id,
                "license_url": provider.license_url,
                "attribution_text": provider.attribution,
                "attribution_required": provider.attribution_required,
                "not_for_navigation": provider.not_for_navigation,
                "crs": "EPSG:4326",
                "actual_bounds": [-180.0, 180.0, -85.6, 83.6],
            },
        )
        return entry
    if provider.kind == "terrain":
        if bounds is None:
            raise GeoError("provider.invalid_request", "terrain download requires map bounds")
        urls = erddap_urls(
            bounds,
            dataset_id=provider.erddap_dataset or "ETOPO_2022_v1_15s",
            max_span_degrees=provider.max_span_degrees,
        )
        parts: list[bytes] = []
        metadata: list[dict[str, Any]] = []
        prior_bytes = 0
        prior_total: int | None = 0
        for url in urls:
            if on_progress is not None:
                def progress_local(got: int, total: int | None, *, _base=prior_bytes, _total=prior_total) -> None:
                    assert on_progress is not None
                    on_progress(_base + got, None if _total is None or total is None else _total + total)

                local_callback = progress_local
            else:
                local_callback = None
            data, status, final_url, content_length, content_type = _fetch_bytes(
                url, timeout=timeout, max_bytes=max_bytes, opener=opener,
                on_progress=local_callback,
            )
            prior_bytes += len(data)
            prior_total = None if prior_total is None else prior_total + (content_length or 0)
            parts.append(data)
            metadata.append(
                {
                    "source_url": url,
                    "final_url": final_url,
                    "http_status": status,
                    "content_length": content_length,
                    "content_type": content_type,
                }
            )
        data, extra = _terrain_validate_and_combine(parts, bounds, provider.resolution)
        digest = hashlib.sha256(data).hexdigest()
        entry = publish_cache_bytes(
            provider_id=provider.id,
            dataset_version_id=provider.dataset_version_id,
            region=region_key(bounds),
            filename=f"etopo_2022_v1_{provider.resolution}_subset.nc",
            data=data,
            manifest_fields={
                "provider_id": provider.id,
                "provider_kind": provider.kind,
                "dataset_version_id": provider.dataset_version_id,
                "display_name": provider.display_name,
                "resolution": provider.resolution,
                "format": provider.format,
                "region": region_key(bounds),
                "requests": metadata,
                "source_url": metadata[0]["source_url"],
                "final_url": metadata[-1]["final_url"],
                "final_urls": [item["final_url"] for item in metadata],
                "retrieved_at": retrieved_at,
                "http_status": metadata[-1]["http_status"],
                "content_length": metadata[-1]["content_length"],
                "content_type": metadata[-1]["content_type"],
                "license_id": provider.license_id,
                "license_url": provider.license_url,
                "attribution_text": provider.attribution,
                "attribution_required": provider.attribution_required,
                "not_for_navigation": provider.not_for_navigation,
                "note": provider.note,
                **extra,
            },
        )
        return entry
    raise GeoError("provider.unknown", f"provider kind {provider.kind!r} is not downloadable")


def cached_provider_entry(
    provider_id: str,
    *,
    bounds: tuple[float, float, float, float] | None = None,
) -> CacheEntry | None:
    provider = provider_by_id(provider_id)
    region = region_key(bounds) if provider.kind == "terrain" else "global"
    if provider.kind == "terrain" and bounds is None:
        return None
    return valid_cache_entry(provider.id, provider.dataset_version_id, region)


__all__ = [
    "MAX_DOWNLOAD_BYTES",
    "PROVIDERS",
    "GeoProvider",
    "cached_provider_entry",
    "coastline_provider_for",
    "default_topography_provider",
    "download_provider",
    "erddap_urls",
    "list_providers",
    "provider_by_id",
    "vector_provider_for",
]
