"""Shared source validation, unit/CRS conversion and provenance helpers."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
from pyproj import CRS, Transformer

from seiscanvas.core.errors import DataValidationError, UnitError
from seiscanvas.core.model import SourceRecord
from seiscanvas.core.units import (
    UnitConversion,
    convert_angle,
    convert_depth,
    convert_period,
    convert_variable_values,
)


def resolve_data_path(base_dir: Path, raw_path: str) -> Path:
    """Resolve a project-relative data path and require an existing file."""

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise DataValidationError(f"cannot resolve data path {raw_path!r}: {exc}") from exc
    if not resolved.exists():
        raise DataValidationError(f"data file does not exist: {resolved}")
    if not resolved.is_file():
        raise DataValidationError(f"data path is not a regular file: {resolved}")
    return resolved


def source_record(
    path: Path,
    *,
    role: str = "model",
    level_axis: str | None = None,
    level_value: float | None = None,
) -> SourceRecord:
    """Hash a source file (streaming) for the provenance record."""

    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
    except OSError as exc:
        raise DataValidationError(f"cannot read source data {path}: {exc}") from exc
    return SourceRecord(
        path=str(path),
        sha256=digest.hexdigest(),
        size_bytes=size,
        role=role,
        level_axis=level_axis,
        level_value=level_value,
    )


def convert_horizontal_coordinates(
    longitude,
    latitude,
    *,
    crs_string: str,
    units: dict[str, str],
) -> tuple[np.ndarray, np.ndarray, tuple[str, ...]]:
    """Convert declared horizontal coordinates to EPSG:4326 degrees."""

    lon = np.asarray(longitude, dtype=np.float64).copy()
    lat = np.asarray(latitude, dtype=np.float64).copy()
    if not (np.all(np.isfinite(lon)) and np.all(np.isfinite(lat))):
        raise DataValidationError("longitude/latitude coordinates must be finite")
    try:
        source_crs = CRS.from_user_input(crs_string)
    except Exception as exc:
        raise DataValidationError(
            f"invalid coordinate reference system {crs_string!r}: {exc}"
        ) from exc
    wgs84 = CRS.from_epsg(4326)
    transformations: list[str] = []

    for values_name, values, canonical in (
        ("longitude", lon, "longitude"),
        ("latitude", lat, "latitude"),
    ):
        unit = units.get(values_name)
        if unit is not None:
            if not source_crs.is_geographic:
                raise DataValidationError(
                    f"units.{canonical} is only valid for a geographic CRS; the coordinate "
                    "units of a projected CRS are defined by the CRS itself"
                )
            try:
                converted, conversion = convert_angle(values, unit)
            except UnitError as exc:
                raise DataValidationError(str(exc)) from exc
            values[...] = converted
            transformations.append(conversion.conversion)
            if canonical == "longitude":
                lon = values
            else:
                lat = values

    if not source_crs.equals(wgs84, ignore_axis_order=True):
        try:
            transformer = Transformer.from_crs(source_crs, wgs84, always_xy=True)
            lon, lat = transformer.transform(lon, lat)
        except Exception as exc:
            raise DataValidationError(
                f"cannot transform coordinates from {crs_string!r} to EPSG:4326: {exc}"
            ) from exc
        transformations.append(f"crs: {crs_string} -> EPSG:4326")
        lon = np.asarray(lon, dtype=np.float64)
        lat = np.asarray(lat, dtype=np.float64)

    if not (np.all(np.isfinite(lon)) and np.all(np.isfinite(lat))):
        raise DataValidationError(
            "coordinate transformation produced non-finite longitudes/latitudes"
        )
    if np.any(lat < -90.0) or np.any(lat > 90.0):
        raise DataValidationError("latitude coordinates must be within [-90, 90] after conversion")
    return lon, lat, tuple(transformations)


def convert_depth_coordinates(
    values, *, unit: str, depth_positive: str
) -> tuple[np.ndarray, tuple[str, ...]]:
    try:
        converted, conversion = convert_depth(values, unit)
    except UnitError as exc:
        raise DataValidationError(str(exc)) from exc
    if not np.all(np.isfinite(converted)):
        raise DataValidationError("depth coordinates must be finite after unit conversion")
    transformations = [conversion.conversion]
    if depth_positive == "up":
        converted = -converted
        transformations.append("depth sign: input positive-up negated to internal positive-down")
    elif depth_positive != "down":
        raise DataValidationError(f"depth_positive must be 'down' or 'up', got {depth_positive!r}")
    return np.asarray(converted, dtype=np.float64), tuple(transformations)


def convert_period_coordinates(values, *, unit: str) -> tuple[np.ndarray, tuple[str, ...]]:
    try:
        converted, conversion = convert_period(values, unit)
    except UnitError as exc:
        raise DataValidationError(str(exc)) from exc
    if not np.all(np.isfinite(converted)) or np.any(converted <= 0):
        raise DataValidationError("period coordinates must be finite and positive after conversion")
    return np.asarray(converted, dtype=np.float64), (conversion.conversion,)


def convert_variable_array(
    values, *, unit: str, representation: str
) -> tuple[np.ndarray, UnitConversion]:
    try:
        return convert_variable_values(values, unit, representation)
    except UnitError as exc:
        raise DataValidationError(str(exc)) from exc


def axis_is_uniform(coords: np.ndarray) -> bool:
    """Whether a strictly increasing 1-D axis has equal spacing within tolerance."""

    coords = np.asarray(coords, dtype=np.float64)
    if coords.size < 2:
        return True
    differences = np.diff(coords)
    if differences[0] == 0:
        return False
    return bool(
        np.allclose(differences, differences[0], rtol=1e-9, atol=1e-12 * max(1.0, differences[0]))
    )


def nonfinite_count(values: np.ndarray) -> int:
    return int(np.count_nonzero(~np.isfinite(np.asarray(values, dtype=np.float64))))


def ensure_finite(values: np.ndarray, message: str) -> None:
    if np.any(~np.isfinite(np.asarray(values, dtype=np.float64))):
        raise DataValidationError(message)


def json_safe(value: Any) -> Any:
    """Convert NumPy/tuple containers from provenance metadata to JSON-safe values."""

    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value
