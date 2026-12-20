"""Map projection definitions shared by rendering and coordinate queries.

The coordinate arithmetic is done with PROJ (via pyproj) using the same
explicit definitions that are also usable as :class:`cartopy.crs.Projection`
objects. Cartopy is the map-projection authority for the v0.1.0 renderer; the
small wrappers here keep the pixel/axes metadata exact and linear in the
projected plane.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Literal

import numpy as np
from pyproj import CRS, Transformer

from seiscanvas.render.models import MapBounds, ProjectionInfo

MERCATOR_NAME = "mercator"
# EPSG:3395 (WGS 84 / World Mercator) with PROJ's +over option. +over keeps the
# longitude branch supplied by the project, so a dateline-adjacent region such
# as [169, 181, -44, -33] is not wrapped to -179 and torn apart.
MERCATOR_CRS = "EPSG:3395"
MERCATOR_DEFINITION = (
    "+proj=merc +lon_0=0 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +over"
)
GEOGRAPHIC_CRS = "EPSG:4326"
ProjectionName = Literal["mercator", "plate_carree", "lambert_conformal", "orthographic"]
PROJECTION_NAMES: tuple[str, ...] = (
    "mercator",
    "plate_carree",
    "lambert_conformal",
    "orthographic",
)
_EARTH_SEMIMAJOR = 6378137.0


class ProjectionError(ValueError):
    """A projection or coordinate cannot be evaluated."""


@lru_cache(maxsize=64)
def _transformer(definition: str, inverse: bool = False) -> Transformer:
    crs = CRS.from_proj4(definition)
    if inverse:
        return Transformer.from_crs(crs, GEOGRAPHIC_CRS, always_xy=True)
    return Transformer.from_crs(GEOGRAPHIC_CRS, crs, always_xy=True)


def _finite_pair(x: float, y: float) -> tuple[float, float]:
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ProjectionError("projection produced a non-finite coordinate")
    return x, y


def lonlat_to_projected(longitude: float, latitude: float) -> tuple[float, float]:
    """Project EPSG:4326 longitude/latitude to the default Mercator metres."""

    if not (math.isfinite(longitude) and math.isfinite(latitude)):
        raise ProjectionError("longitude and latitude must be finite")
    x, y = _transformer(MERCATOR_DEFINITION).transform(longitude, latitude)
    return _finite_pair(x, y)


def projected_to_lonlat(x: float, y: float) -> tuple[float, float]:
    """Inverse-project the default Mercator metres to EPSG:4326."""

    if not (math.isfinite(x) and math.isfinite(y)):
        raise ProjectionError("projected coordinates must be finite")
    longitude, latitude = _transformer(MERCATOR_DEFINITION, inverse=True).transform(x, y)
    return _finite_pair(longitude, latitude)


def _default_parallels(bounds: MapBounds) -> tuple[float, float]:
    south, north = bounds.south, bounds.north
    span = north - south
    center = (south + north) / 2.0
    if south >= 0.0 or north <= 0.0:
        first = south + span / 3.0
        second = north - span / 3.0
    elif center >= 0.0:
        first = max(0.1, north * 0.2)
        second = max(first + 0.1, north * 0.8)
    else:
        second = min(-0.1, south * 0.2)
        first = min(second - 0.1, south * 0.8)
    return float(first), float(second)


def projection_definition(
    name: str,
    bounds: MapBounds,
    *,
    central_longitude: float | None = None,
    central_latitude: float | None = None,
    standard_parallels: tuple[float, float] | None = None,
) -> tuple[str, float | None, float | None, tuple[float, float] | None]:
    """Return ``(proj4, central_lon, central_lat, standard_parallels)``."""

    if name == "mercator":
        return MERCATOR_DEFINITION, central_longitude, central_latitude, standard_parallels
    if name == "plate_carree":
        lon0 = 0.0 if central_longitude is None else float(central_longitude)
        return (
            f"+proj=eqc +lat_ts=0 +lon_0={lon0!r} +x_0=0 +y_0=0 "
            "+datum=WGS84 +units=m +no_defs +over",
            lon0,
            central_latitude,
            standard_parallels,
        )
    center_lon = (
        (bounds.west + bounds.east) / 2.0
        if central_longitude is None
        else float(central_longitude)
    )
    center_lat = (
        (bounds.south + bounds.north) / 2.0
        if central_latitude is None
        else float(central_latitude)
    )
    if name == "lambert_conformal":
        parallels = standard_parallels or _default_parallels(bounds)
        lat_1, lat_2 = float(parallels[0]), float(parallels[1])
        if not (-90.0 < lat_1 < lat_2 < 90.0):
            raise ProjectionError("Lambert conformal parallels must satisfy -90 < lat_1 < lat_2 < 90")
        if lat_1 * lat_2 < 0:
            raise ProjectionError(
                "Lambert conformal standard parallels must lie on the same side of the equator"
            )
        return (
            f"+proj=lcc +lat_1={lat_1!r} +lat_2={lat_2!r} +lat_0={center_lat!r} "
            f"+lon_0={center_lon!r} +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +over",
            center_lon,
            center_lat,
            (lat_1, lat_2),
        )
    if name == "orthographic":
        return (
            f"+proj=ortho +lat_0={center_lat!r} +lon_0={center_lon!r} "
            "+x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +over",
            center_lon,
            center_lat,
            standard_parallels,
        )
    raise ProjectionError(f"unknown projection {name!r}; supported: {PROJECTION_NAMES!r}")


def _project_extent(
    definition: str,
    bounds: MapBounds,
    name: str,
) -> tuple[float, float, float, float]:
    if name == "mercator":
        corners = (
            lonlat_to_projected(bounds.west, bounds.south),
            lonlat_to_projected(bounds.east, bounds.south),
            lonlat_to_projected(bounds.west, bounds.north),
            lonlat_to_projected(bounds.east, bounds.north),
        )
        xs = [point[0] for point in corners]
        ys = [point[1] for point in corners]
        return min(xs), max(xs), min(ys), max(ys)

    # For the other projections a lon/lat rectangle does not map to a rectangle
    # in projected coordinates. Sample the boundary densely (and a small interior
    # lattice for orthographic) and take the finite projection envelope. This is
    # the axes extent; the geographic region remains ``map_bounds``.
    lon_edges = np.linspace(bounds.west, bounds.east, 81)
    lat_edges = np.linspace(bounds.south, bounds.north, 81 if name == "orthographic" else 17)
    lon_grid = np.concatenate(
        [lon_edges, lon_edges, np.full(lat_edges.size, bounds.west), np.full(lat_edges.size, bounds.east)]
    )
    lat_grid = np.concatenate(
        [
            np.full(lon_edges.size, bounds.south),
            np.full(lon_edges.size, bounds.north),
            lat_edges,
            lat_edges,
        ]
    )
    if name == "orthographic":
        mesh_lon, mesh_lat = np.meshgrid(
            np.linspace(bounds.west, bounds.east, 81),
            np.linspace(bounds.south, bounds.north, 41),
        )
        lon_grid = np.concatenate([lon_grid, mesh_lon.ravel()])
        lat_grid = np.concatenate([lat_grid, mesh_lat.ravel()])
    x, y = _transformer(definition).transform(lon_grid, lat_grid)
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    finite = np.isfinite(x) & np.isfinite(y)
    if not np.any(finite):
        raise ProjectionError(
            "the map region is not visible in this projection (no finite projected point)"
        )
    return (
        float(x[finite].min()),
        float(x[finite].max()),
        float(y[finite].min()),
        float(y[finite].max()),
    )


def projection_info(
    bounds: MapBounds,
    name: str = MERCATOR_NAME,
    *,
    central_longitude: float | None = None,
    central_latitude: float | None = None,
    standard_parallels: tuple[float, float] | None = None,
) -> ProjectionInfo:
    """Build projection definition and exact-ish projected extent metadata."""

    if name not in PROJECTION_NAMES:
        raise ProjectionError(f"unknown projection {name!r}")
    definition, used_lon, used_lat, used_parallels = projection_definition(
        name,
        bounds,
        central_longitude=central_longitude,
        central_latitude=central_latitude,
        standard_parallels=standard_parallels,
    )
    x_min, x_max, y_min, y_max = _project_extent(definition, bounds, name)
    if not (x_min < x_max and y_min < y_max):
        raise ProjectionError("the projection produced a degenerate projected extent")
    crs = MERCATOR_CRS if name == "mercator" else definition
    return ProjectionInfo(
        name=name,
        crs=crs,
        definition=definition,
        units="m",
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        central_longitude=used_lon,
        central_latitude=used_lat,
        standard_parallels=used_parallels,
    )


def project_lonlat(
    projection: ProjectionInfo, longitude, latitude
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised forward projection for a stored projection definition."""

    x, y = _transformer(projection.definition).transform(longitude, latitude)
    return np.asarray(x, dtype=float), np.asarray(y, dtype=float)


def unproject_lonlat(
    projection: ProjectionInfo, x, y
) -> tuple[np.ndarray, np.ndarray]:
    lon, lat = _transformer(projection.definition, inverse=True).transform(x, y)
    return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)


def projected_to_lonlat_for(
    projection: ProjectionInfo, x: float, y: float
) -> tuple[float, float]:
    lon, lat = _transformer(projection.definition, inverse=True).transform(x, y)
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise ProjectionError("projected coordinate is outside this projection's valid domain")
    return float(lon), float(lat)


def lonlat_to_projected_for(
    projection: ProjectionInfo, longitude: float, latitude: float
) -> tuple[float, float]:
    if not (math.isfinite(longitude) and math.isfinite(latitude)):
        raise ProjectionError("longitude and latitude must be finite")
    x, y = _transformer(projection.definition).transform(longitude, latitude)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ProjectionError("coordinate is not visible in this projection")
    return float(x), float(y)


def list_projection_names() -> tuple[str, ...]:
    return PROJECTION_NAMES


__all__ = [
    "GEOGRAPHIC_CRS",
    "MERCATOR_CRS",
    "MERCATOR_DEFINITION",
    "MERCATOR_NAME",
    "PROJECTION_NAMES",
    "ProjectionError",
    "list_projection_names",
    "lonlat_to_projected",
    "lonlat_to_projected_for",
    "project_lonlat",
    "projected_to_lonlat",
    "projected_to_lonlat_for",
    "projection_definition",
    "projection_info",
    "unproject_lonlat",
]
