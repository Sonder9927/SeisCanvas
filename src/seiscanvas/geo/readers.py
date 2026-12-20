"""Readers for coastline/fault lines, terrain grids, and earthquake tables."""

from __future__ import annotations

import io
import json
import pathlib
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from xml.etree import ElementTree  # noqa: F401  (kept out of XML parsing; GeoJSON only)

import numpy as np
import shapefile
import xarray as xr
from scipy.interpolate import RegularGridInterpolator

from seiscanvas.geo.errors import GeoError
from seiscanvas.io.netcdf import _resolve_axis
from seiscanvas.io.tables import read_table_file


def _safe_zip_members(data: bytes) -> tuple[zipfile.ZipFile, set[str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise GeoError("provider.invalid_format", "file is not a valid ZIP archive") from exc
    names = {info.filename for info in archive.infolist()}
    for name in names:
        path = pathlib.PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise GeoError("provider.invalid_format", f"ZIP contains an unsafe member path {name!r}")
    return archive, names


def validate_coastline_zip(data: bytes) -> zipfile.ZipFile:
    archive, names = _safe_zip_members(data)
    if archive.testzip() is not None:
        raise GeoError("provider.checksum_mismatch", "ZIP CRC check failed")
    suffixes = {pathlib.PurePosixPath(name).suffix.lower() for name in names}
    required_suffixes = {".shp", ".shx", ".dbf"}
    if not required_suffixes <= suffixes:
        raise GeoError(
            "provider.invalid_format",
            "ZIP must contain .shp, .shx and .dbf shapefile members",
        )
    if len(names) > 12:
        raise GeoError("provider.invalid_format", "ZIP contains an unexpected number of members")
    prj_names = [name for name in names if name.lower().endswith(".prj")]
    for name in prj_names:
        text = archive.read(name).decode("utf-8", "replace").upper()
        if "WGS" not in text and "4326" not in text:
            raise GeoError("provider.unsupported_crs", "coastline shapefile CRS is not WGS84")
    return archive


def _reader_from_zip_bytes(data: bytes) -> shapefile.Reader:
    archive = validate_coastline_zip(data)
    by_suffix: dict[str, bytes] = {}
    for info in archive.infolist():
        by_suffix[pathlib.PurePosixPath(info.filename).suffix.lower()] = archive.read(info)
    return shapefile.Reader(
        shp=io.BytesIO(by_suffix[".shp"]),
        shx=io.BytesIO(by_suffix[".shx"]),
        dbf=io.BytesIO(by_suffix[".dbf"]),
        strict=False,
    )


def _lines_from_reader(reader: shapefile.Reader) -> list[np.ndarray]:
    result: list[np.ndarray] = []
    for shape in reader.shapes():
        if shape.shapeType in (3, 5, 13, 15):  # polyline/polygon family
            parts = list(shape.parts) + [len(shape.points)]
            for start, stop in zip(parts, parts[1:], strict=False):
                points = np.asarray(shape.points[start:stop], dtype=float)
                if points.shape[0] >= 2 and np.all(np.isfinite(points[:, :2])):
                    result.append(points[:, :2])
    return result


def _geojson_lines(document: Any) -> list[np.ndarray]:
    lines: list[np.ndarray] = []

    def add_geometry(geometry: Any) -> None:
        if not isinstance(geometry, dict):
            return
        kind = geometry.get("type")
        coords = geometry.get("coordinates")
        if kind == "LineString" and coords:
            lines.append(np.asarray(coords, dtype=float)[:, :2])
        elif kind == "MultiLineString" and coords:
            for item in coords:
                lines.append(np.asarray(item, dtype=float)[:, :2])
        elif kind == "Polygon" and coords:
            for ring in coords:
                lines.append(np.asarray(ring, dtype=float)[:, :2])
        elif kind == "MultiPolygon" and coords:
            for polygon in coords:
                for ring in polygon:
                    lines.append(np.asarray(ring, dtype=float)[:, :2])
        elif kind == "GeometryCollection":
            for item in geometry.get("geometries", []):
                add_geometry(item)

    features = None
    if isinstance(document, dict) and document.get("type") == "FeatureCollection":
        features = document.get("features", [])
    elif isinstance(document, dict) and document.get("type") == "Feature":
        features = [document]
    if features is not None:
        for feature in features:
            add_geometry(feature.get("geometry"))
    else:
        add_geometry(document)
    return [line for line in lines if line.shape[0] >= 2 and np.all(np.isfinite(line[:, :2]))]


def read_line_features(
    path: pathlib.Path | str,
    *,
    fmt: str = "auto",
) -> list[np.ndarray]:
    file_path = pathlib.Path(path)
    suffix = file_path.suffix.lower()
    selected = fmt
    if selected == "auto":
        if suffix == ".zip":
            selected = "shp"
        elif suffix in {".shp"}:
            selected = "shp"
        elif suffix in {".geojson", ".json"}:
            selected = "geojson"
        elif suffix in {".dat", ".dxt", ".txt"}:
            selected = "dat"
        else:
            selected = "geojson"
    if selected == "shp":
        if suffix == ".zip":
            try:
                data = file_path.read_bytes()
            except OSError as exc:
                raise GeoError("provider.invalid_format", f"cannot read {file_path}: {exc}") from exc
            reader = _reader_from_zip_bytes(data)
        else:
            if not file_path.is_file():
                raise GeoError("provider.invalid_format", f"file does not exist: {file_path}")
            reader = shapefile.Reader(str(file_path), strict=False)
        return _lines_from_reader(reader)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise GeoError("provider.invalid_format", f"cannot read {file_path}: {exc}") from exc
    if selected == "geojson":
        try:
            document = json.loads(text)
        except ValueError as exc:
            raise GeoError("provider.invalid_format", f"invalid GeoJSON: {exc}") from exc
        return _geojson_lines(document)
    if selected == "dat":
        return _read_multisegment_dat(text)
    raise GeoError("provider.invalid_format", f"unsupported line feature format {selected!r}")


def _read_multisegment_dat(text: str) -> list[np.ndarray]:
    lines: list[np.ndarray] = []
    current: list[tuple[float, float]] = []

    def flush() -> None:
        if len(current) >= 2:
            lines.append(np.asarray(current, dtype=float))

    for raw_line_number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(">"):
            flush()
            current = []
            continue
        parts = line.replace(",", " ").split()
        try:
            longitude, latitude = float(parts[0]), float(parts[1])
        except (IndexError, ValueError) as exc:
            if not current:
                # A one-line header in a DAT file is common and harmless.
                continue
            raise GeoError(
                "provider.invalid_format",
                f"cannot parse fault coordinates at line {raw_line_number}",
            ) from exc
        if not (np.isfinite(longitude) and np.isfinite(latitude)):
            raise GeoError("provider.invalid_format", "fault coordinates must be finite")
        current.append((longitude, latitude))
    flush()
    if not lines:
        raise GeoError("provider.invalid_format", "no line features were found")
    return lines


@dataclass(frozen=True, slots=True)
class EarthquakeData:
    longitude: np.ndarray
    latitude: np.ndarray
    depth: np.ndarray
    magnitude: np.ndarray


def read_earthquakes(
    path: pathlib.Path | str,
    *,
    header: bool = True,
    delimiter: str = "comma",
    columns: dict[str, str] | list[str] | None = None,
    comment: str | None = "#",
    missing_values: tuple[str, ...] = ("", "nan", "NaN", "NA", "N/A", "null"),
) -> EarthquakeData:
    table = read_table_file(
        pathlib.Path(path),
        header=header,
        delimiter=delimiter,
        columns=columns,
        comment=comment,
        missing_values=missing_values,
        allow_text=True,
    )
    cols = table.columns
    for required in ("longitude", "latitude"):
        if required not in cols:
            raise GeoError("provider.invalid_format", f"earthquake table is missing {required}")
    lon = np.asarray(cols["longitude"], dtype=float)
    lat = np.asarray(cols["latitude"], dtype=float)
    if not (np.all(np.isfinite(lon)) and np.all(np.isfinite(lat))):
        raise GeoError("provider.invalid_format", "earthquake coordinates must be finite")
    depth_name = next((name for name in ("depth", "dep", "depth_km") if name in cols), None)
    magnitude_name = next(
        (name for name in ("magnitude", "mag", "mw", "ms", "ml") if name in cols), None
    )

    def numeric_optional(name: str | None) -> np.ndarray:
        if name is None:
            return np.full(lon.shape, np.nan)
        try:
            return np.asarray(cols[name], dtype=float)
        except (TypeError, ValueError) as exc:
            raise GeoError(
                "provider.invalid_format", f"earthquake column {name!r} is not numeric"
            ) from exc

    return EarthquakeData(
        longitude=lon,
        latitude=lat,
        depth=numeric_optional(depth_name),
        magnitude=numeric_optional(magnitude_name),
    )


@dataclass(frozen=True, slots=True)
class TerrainGrid:
    longitude: np.ndarray
    latitude: np.ndarray
    values: np.ndarray
    units: str = "m"
    vertical_datum: str | None = None
    crs: str = "EPSG:4326"
    nodata: float | None = None

    def sample(self, longitude: np.ndarray, latitude: np.ndarray) -> np.ndarray:
        """Bilinear sample this gridded terrain at arbitrary lon/lat points."""

        target_lon, target_lat = np.broadcast_arrays(
            np.asarray(longitude, dtype=float), np.asarray(latitude, dtype=float)
        )
        interpolator = RegularGridInterpolator(
            (self.latitude, self.longitude),
            self.values,
            method="linear",
            bounds_error=False,
            fill_value=float("nan"),
        )
        points = np.column_stack([target_lat.ravel(), target_lon.ravel()])
        return np.asarray(interpolator(points), dtype=float).reshape(target_lon.shape)


def _netcdf_terrain(path: pathlib.Path) -> TerrainGrid:
    try:
        dataset = xr.open_dataset(path, engine="netcdf4").load()
    except Exception as exc:
        raise GeoError("provider.invalid_format", f"cannot read terrain NetCDF: {exc}") from exc
    try:
        lon_binding = _resolve_axis(dataset, "longitude", {})
        lat_binding = _resolve_axis(dataset, "latitude", {})
        if lon_binding is None or lat_binding is None:
            raise GeoError("provider.invalid_format", "terrain NetCDF is missing longitude/latitude axes")
        candidate_names = [
            name
            for name in dataset.data_vars
            if set(dataset[name].dims) == {lon_binding.dim, lat_binding.dim}
        ]
        if not candidate_names:
            raise GeoError("provider.invalid_format", "terrain NetCDF has no 2-D terrain variable")
        name = next(
            (candidate for candidate in candidate_names if candidate.lower() in {"z", "elevation", "height", "topography", "bed", "surface"}),
            candidate_names[0],
        )
        variable = dataset[name]
        variable = variable.transpose(lat_binding.dim, lon_binding.dim)
        values = np.asarray(variable.values, dtype=float)
        longitude = np.asarray(lon_binding.values, dtype=float)
        latitude = np.asarray(lat_binding.values, dtype=float)
        order_lon = np.argsort(longitude)
        order_lat = np.argsort(latitude)
        longitude = longitude[order_lon]
        latitude = latitude[order_lat]
        values = values[np.ix_(order_lat, order_lon)]
        if (
            longitude.size < 2
            or latitude.size < 2
            or not np.all(np.diff(longitude) > 0)
            or not np.all(np.diff(latitude) > 0)
        ):
            raise GeoError("provider.invalid_format", "terrain coordinates must be unique and monotonic")
        attrs = dict(variable.attrs)
        units = str(attrs.get("units") or attrs.get("long_name") or "m")
        return TerrainGrid(
            longitude=longitude,
            latitude=latitude,
            values=values,
            units=units,
            vertical_datum=str(attrs.get("vertical_datum")) if attrs.get("vertical_datum") else None,
        )
    finally:
        dataset.close()


def _geotiff_terrain(path: pathlib.Path) -> TerrainGrid:
    try:
        import rasterio
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise GeoError("provider.invalid_format", "rasterio is not installed") from exc
    try:
        with rasterio.open(path) as source:
            if source.crs is None or source.crs.to_epsg() != 4326:
                raise GeoError(
                    "provider.unsupported_crs",
                    f"terrain GeoTIFF CRS must be EPSG:4326, got {source.crs}",
                )
            if source.count < 1:
                raise GeoError("provider.invalid_format", "terrain GeoTIFF has no raster band")
            transform = source.transform
            if transform.b != 0 or transform.d != 0 or transform.a <= 0 or transform.e >= 0:
                raise GeoError(
                    "provider.invalid_format", "terrain GeoTIFF must be north-up without rotation"
                )
            values = source.read(1, masked=True).astype(float).filled(np.nan)
            cols = np.arange(source.width)
            rows = np.arange(source.height)
            longitude = transform.c + (cols + 0.5) * transform.a
            latitude = transform.f + (rows + 0.5) * transform.e
            if latitude[0] > latitude[-1]:
                latitude = latitude[::-1]
                values = values[::-1, :]
            return TerrainGrid(
                longitude=np.asarray(longitude, dtype=float),
                latitude=np.asarray(latitude, dtype=float),
                values=values,
                units="m",
                vertical_datum=str(source.tags().get("vertical_datum", "")) or None,
                nodata=source.nodata if source.nodata is not None else None,
            )
    except GeoError:
        raise
    except Exception as exc:
        raise GeoError("provider.invalid_format", f"cannot read terrain GeoTIFF: {exc}") from exc


def read_terrain(path: pathlib.Path | str) -> TerrainGrid:
    file_path = pathlib.Path(path)
    if not file_path.is_file():
        raise GeoError("provider.invalid_format", f"terrain file does not exist: {file_path}")
    suffix = file_path.suffix.lower()
    if suffix in {".tif", ".tiff"}:
        return _geotiff_terrain(file_path)
    if suffix in {".nc", ".cdf", ".nc4", ".grd"}:
        return _netcdf_terrain(file_path)
    raise GeoError(
        "provider.invalid_format",
        f"unsupported terrain file type {suffix!r}; use NetCDF or GeoTIFF",
    )


def terrain_bounds(grid: TerrainGrid) -> tuple[float, float, float, float]:
    return (
        float(grid.longitude[0]),
        float(grid.longitude[-1]),
        float(grid.latitude[0]),
        float(grid.latitude[-1]),
    )


__all__ = [
    "EarthquakeData",
    "TerrainGrid",
    "read_earthquakes",
    "read_area_features",
    "read_line_features",
    "read_terrain",
    "terrain_bounds",
    "validate_coastline_zip",
]


@lru_cache(maxsize=16)
def _read_area_features_cached(
    path_text: str, mtime_ns: int, size_bytes: int
) -> tuple[object, ...]:
    del mtime_ns, size_bytes  # they are cache-key invalidation only
    from shapely.geometry import MultiPolygon, Polygon
    from shapely.geometry import shape as shapely_shape

    file_path = pathlib.Path(path_text)
    try:
        if file_path.suffix.lower() == ".zip":
            reader = _reader_from_zip_bytes(file_path.read_bytes())
        else:
            reader = shapefile.Reader(str(file_path), strict=False)
    except (OSError, shapefile.ShapefileException) as exc:
        raise GeoError("provider.invalid_format", f"cannot read area features: {exc}") from exc
    features: list[object] = []
    try:
        for source in reader.shapes():
            if source.shapeType not in (5, 15, 25):  # polygon family
                continue
            geometry = shapely_shape(source.__geo_interface__)
            if isinstance(geometry, MultiPolygon):
                candidates = list(geometry.geoms)
            elif isinstance(geometry, Polygon):
                candidates = [geometry]
            else:
                continue
            for polygon in candidates:
                if not polygon.is_empty and polygon.is_valid and polygon.area > 0:
                    features.append(polygon)
    finally:
        reader.close()
    if not features:
        raise GeoError("provider.invalid_format", "no valid area features were found")
    return tuple(features)


def read_area_features(path: pathlib.Path | str) -> list[object]:
    """Read valid exterior/hole polygon geometry from a Natural Earth ZIP or GeoJSON.

    The returned Shapely polygons retain holes; renderers convert them to
    Matplotlib paths in the current projection.  The small read cache is keyed
    by path, size and mtime so an edited/replaced file cannot reuse old shapes.
    """

    file_path = pathlib.Path(path)
    if not file_path.is_file():
        raise GeoError("provider.invalid_format", f"area file does not exist: {file_path}")
    if file_path.suffix.lower() in {".geojson", ".json"}:
        try:
            document = json.loads(file_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise GeoError("provider.invalid_format", f"invalid area GeoJSON: {exc}") from exc
        from shapely.geometry import shape as shapely_shape

        if document.get("type") == "FeatureCollection":
            geometries = [item.get("geometry") for item in document.get("features", [])]
        elif document.get("type") == "Feature":
            geometries = [document.get("geometry")]
        else:
            geometries = [document]
        result = []
        for geometry in geometries:
            if not isinstance(geometry, dict):
                continue
            candidate = shapely_shape(geometry)
            if candidate.geom_type in {"Polygon", "MultiPolygon"} and candidate.is_valid:
                result.append(candidate)
        if not result:
            raise GeoError("provider.invalid_format", "no valid area features were found")
        return result
    stat = file_path.stat()
    return list(_read_area_features_cached(str(file_path.resolve()), stat.st_mtime_ns, stat.st_size))
