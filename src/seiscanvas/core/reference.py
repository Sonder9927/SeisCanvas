"""Reference-speed calculation and absolute/relative velocity transforms.

Stage 1 implements:

* per-level horizontal means from raw model values, including stations convex
  hulls and explicit map regions;
* arithmetic and default area-weighted averaging;
* a validated spherical equal-area node/cell or Delaunay integration method;
* explicit scalar/per-level reference values;
* auditable reporting of the actually used region, weighting and algorithm.

No map zoom, display mask, DPI or colormap argument enters this module. Only an
explicitly requested ``region="map_region"`` uses the map rectangle; reference
speed is never computed from rendered pixels.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

import numpy as np
import xarray as xr
from scipy.spatial import Delaunay, QhullError
from shapely import area as shapely_area
from shapely import box as shapely_box
from shapely import intersection as shapely_intersection
from shapely import intersects_xy, is_empty
from shapely.geometry import Polygon, box

from seiscanvas.core.coordinates import (
    EARTH_RADIUS_M,
    align_interval_to_interval,
    geographic_polygon_to_equal_area,
    latlon_to_equal_area,
)
from seiscanvas.core.errors import MaskError, ReferenceError
from seiscanvas.core.model import SeismicModel, VariableMetadata
from seiscanvas.core.stations import StationSet, station_convex_hull
from seiscanvas.core.units import is_relative_unit, is_velocity_unit


@dataclass(frozen=True, slots=True)
class ReferenceSpec:
    """The reference policy independent of its YAML/TOML representation."""

    method: Literal["horizontal_mean", "explicit"] = "horizontal_mean"
    region: Literal["auto", "model", "valid_mask", "station_hull", "map_region"] = "auto"
    weighting: Literal["area_weighted", "arithmetic"] = "area_weighted"
    stations: str | None = None
    value: float | None = None
    values: tuple[tuple[float, float], ...] | None = None

    @classmethod
    def from_settings(cls, settings: Any) -> ReferenceSpec:
        values = None
        if getattr(settings, "values", None) is not None:
            values = tuple((float(entry.level), float(entry.value)) for entry in settings.values)
        return cls(
            method=settings.method,
            region=settings.region,
            weighting=settings.weighting,
            stations=settings.stations,
            value=settings.value,
            values=values,
        )


@dataclass(frozen=True, slots=True)
class ReferenceProfile:
    """Reference values with their exact domain/algorithm provenance.

    ``levels is None`` means the single value applies to a 2-D model or to all
    levels (explicit scalar). Otherwise ``values`` and ``areas_m2`` are aligned
    with the ascending internal levels (km depth or s period).
    """

    model_id: str
    variable: str
    units: str
    method: str
    weighting: str
    region_requested: str
    region_used: str
    region_reason: str
    levels: tuple[float, ...] | None
    values: tuple[float, ...]
    areas_m2: tuple[float, ...] | None = None
    station_layer: str | None = None
    station_ids: tuple[str, ...] = ()
    integration_algorithm: str | None = None
    notes: tuple[str, ...] = ()

    def _level_tolerance(self, level: float) -> float:
        scale = max(1.0, max((abs(v) for v in self.levels or ()), default=1.0))
        return 1e-9 * scale

    def value_at(self, level: float | None = None) -> float:
        """Return the scalar value, or the value at one existing level."""

        if self.levels is None:
            if level is None or self.levels is None:
                return float(self.values[0])
        if level is None:
            raise ReferenceError("a level is required for a multi-level reference profile")
        tolerance = self._level_tolerance(level)
        for candidate, value in zip(self.levels, self.values, strict=True):
            if abs(candidate - level) <= tolerance:
                return float(value)
        raise ReferenceError(f"reference profile has no value at level {level!r} {self.units}")

    def values_for_levels(self, levels: Sequence[float] | None) -> np.ndarray:
        """Return values aligned with the requested model levels (or a 1-element array)."""

        if levels is None:
            if self.levels is not None:
                raise ReferenceError(
                    "a multi-level reference profile cannot be used for a model without levels"
                )
            return np.asarray(self.values, dtype=np.float64)
        requested = np.asarray(levels, dtype=np.float64)
        if self.levels is None:
            return np.full(requested.shape, float(self.values[0]), dtype=np.float64)
        if len(self.levels) != len(requested):
            raise ReferenceError(
                "reference level count does not match the model's native levels "
                f"({len(self.levels)} != {len(requested)})"
            )
        tolerance = 1e-9 * max(1.0, float(np.max(np.abs(requested))))
        if not np.allclose(self.levels, requested, rtol=0, atol=tolerance):
            raise ReferenceError("reference levels do not match the model's native levels")
        return np.asarray(self.values, dtype=np.float64)


@dataclass(frozen=True, slots=True)
class _ResolvedRegion:
    kind: str
    reason: str
    polygon_lonlat: Polygon | None = None
    polygon_equal_area: Polygon | None = None
    map_bounds: tuple[float, float, float, float] | None = None
    station_layer: str | None = None
    station_ids: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def _model_longitude_interval(model: SeismicModel) -> tuple[float, float]:
    longitude = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    return float(longitude.min()), float(longitude.max())


def _station_region(
    model: SeismicModel,
    stations: StationSet,
    *,
    maps: bool,
) -> tuple[Polygon, str]:
    hull = station_convex_hull(stations, _model_longitude_interval(model))
    return hull, "explicit_station_hull" if maps else "station_hull_available"


def _resolve_region(
    model: SeismicModel,
    spec: ReferenceSpec,
    stations: StationSet | None,
    map_region: tuple[float, float, float, float] | None,
    *,
    lon0: float,
) -> _ResolvedRegion:
    """Resolve auto/fallback or enforce an explicit reference region."""

    requested = spec.region
    lon_interval = _model_longitude_interval(model)
    notes: list[str] = []
    used: str
    reason: str
    polygon_lonlat: Polygon | None = None
    station_layer: str | None = None
    station_ids: tuple[str, ...] = ()

    def station_hull() -> None:
        nonlocal polygon_lonlat, station_layer, station_ids
        if stations is None:
            raise ReferenceError(
                f"reference.stations={spec.stations!r} was requested but no station set was supplied"
            )
        polygon_lonlat = station_convex_hull(stations, lon_interval)
        station_layer = stations.layer_id
        station_ids = tuple(sorted(set(stations.identifiers())))

    if requested == "auto":
        resolved = False
        if spec.stations is not None or stations is not None:
            if stations is None:
                raise ReferenceError(
                    f"auto reference selected stations={spec.stations!r}, but that station set "
                    "was not supplied"
                )
            try:
                station_hull()
                resolved = True
                used, reason = "station_hull", "auto_station_hull_available"
            except MaskError as exc:
                notes.append(
                    f"auto reference: station set {spec.stations!r} has no usable convex hull ({exc}); "
                    "falling back to the next available region"
                )
        if not resolved and model.has_valid_mask:
            used, reason = "valid_mask", "auto_valid_mask"
        elif not resolved:
            used, reason = "model", "auto_full_valid_domain"
    elif requested == "station_hull":
        try:
            station_hull()
        except MaskError as exc:
            raise ReferenceError(f"explicit station_hull is unavailable: {exc}") from exc
        used, reason = "station_hull", "explicit_station_hull"
    elif requested == "valid_mask":
        if not model.has_valid_mask:
            raise ReferenceError(
                "reference.region='valid_mask' requires a native valid_mask variable"
            )
        used, reason = "valid_mask", "explicit_valid_mask"
    elif requested == "model":
        used, reason = "model", "explicit_model"
    elif requested == "map_region":
        if map_region is None:
            raise ReferenceError("reference.region='map_region' requires an explicit map region")
        used, reason = "map_region", "explicit_map_region"
    else:  # pragma: no cover
        raise ReferenceError(f"unknown reference region {requested!r}")

    map_bounds: tuple[float, float, float, float] | None = None
    map_polygon_equal_area: Polygon | None = None
    if used == "map_region":
        assert map_region is not None
        west, east, south, north = map_region
        west, east = align_interval_to_interval((west, east), lon_interval)
        map_bounds = (float(west), float(east), float(south), float(north))
        x0 = EARTH_RADIUS_M * math.radians(west - lon0)
        x1 = EARTH_RADIUS_M * math.radians(east - lon0)
        y0 = EARTH_RADIUS_M * math.sin(math.radians(south))
        y1 = EARTH_RADIUS_M * math.sin(math.radians(north))
        map_polygon_equal_area = box(x0, y0, x1, y1)

    polygon_equal_area: Polygon | None = None
    if polygon_lonlat is not None:
        polygon_equal_area = geographic_polygon_to_equal_area(
            polygon_lonlat, lon0=lon0, max_segment_deg=0.05
        )
        if polygon_equal_area.is_empty or polygon_equal_area.area <= 0:
            raise ReferenceError("the station convex hull maps to an empty equal-area polygon")
    elif map_polygon_equal_area is not None:
        polygon_equal_area = map_polygon_equal_area

    return _ResolvedRegion(
        kind=used,
        reason=reason,
        polygon_lonlat=polygon_lonlat,
        polygon_equal_area=polygon_equal_area,
        map_bounds=map_bounds,
        station_layer=station_layer,
        station_ids=station_ids,
        notes=tuple(notes),
    )


def _node_cell_edges(coords: np.ndarray) -> np.ndarray:
    coords = np.asarray(coords, dtype=np.float64)
    if coords.size < 2:
        raise ReferenceError("a gridded reference requires at least two nodes per horizontal axis")
    midpoints = (coords[:-1] + coords[1:]) / 2.0
    return np.concatenate(([coords[0]], midpoints, [coords[-1]]))


def _grid_node_weights(
    model: SeismicModel,
    region: _ResolvedRegion,
    lon0: float,
) -> np.ndarray:
    """Representative-node cell areas (m²) intersected with the reference region."""

    lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
    lon_edges = _node_cell_edges(lon)
    lat_edges = _node_cell_edges(lat)
    x_edges = EARTH_RADIUS_M * np.radians(lon_edges - lon0)
    y_edges = EARTH_RADIUS_M * np.sin(np.radians(lat_edges))
    weights = np.empty((lat.size, lon.size), dtype=np.float64)
    if region.polygon_equal_area is None:
        weights[:, :] = np.outer(np.diff(y_edges), np.diff(x_edges))
        return weights
    region_geometry = region.polygon_equal_area
    # Shapely 2 ufuncs intersect all node cells in one batch.  The old Python
    # double loop created ~1k geometry objects for the 33x33 synthetic grid on
    # every map render even when only a colour setting changed; the array form
    # keeps the same equal-area cell/intersection semantics.
    x0 = np.broadcast_to(x_edges[:-1][np.newaxis, :], (lat.size, lon.size))
    x1 = np.broadcast_to(x_edges[1:][np.newaxis, :], (lat.size, lon.size))
    y0 = np.broadcast_to(y_edges[:-1][:, np.newaxis], (lat.size, lon.size))
    y1 = np.broadcast_to(y_edges[1:][:, np.newaxis], (lat.size, lon.size))
    cells = shapely_box(x0, y0, x1, y1)
    intersections = shapely_intersection(cells, region_geometry)
    weights[...] = np.where(is_empty(intersections), 0.0, shapely_area(intersections))
    return weights


def _grid_node_inside(
    model: SeismicModel,
    region: _ResolvedRegion,
) -> np.ndarray:
    lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
    mesh_lon, mesh_lat = np.meshgrid(lon, lat)
    if region.kind == "station_hull":
        assert region.polygon_lonlat is not None
        return np.asarray(intersects_xy(region.polygon_lonlat, mesh_lon, mesh_lat), dtype=bool)
    if region.kind == "map_region":
        assert region.map_bounds is not None
        west, east, south, north = region.map_bounds
        tolerance = 1e-10
        return (
            (mesh_lon >= west - tolerance)
            & (mesh_lon <= east + tolerance)
            & (mesh_lat >= south - tolerance)
            & (mesh_lat <= north + tolerance)
        )
    return np.ones((lat.size, lon.size), dtype=bool)


def _weighted_mean(
    values: np.ndarray, valid: np.ndarray, weights: np.ndarray
) -> tuple[float, float]:
    """Weighted mean over valid nodes and its denominator weight."""

    usable = valid & np.isfinite(values) & (weights > 0)
    denominator = float(np.sum(weights[usable]))
    if denominator <= 0:
        return float("nan"), 0.0
    numerator = float(np.sum(values[usable] * weights[usable]))
    return numerator / denominator, denominator


def _grid_reference(
    model: SeismicModel,
    variable: str,
    spec: ReferenceSpec,
    region: _ResolvedRegion,
    lon0: float,
) -> tuple[tuple[float, ...] | None, tuple[float, ...], tuple[float, ...] | None]:
    data = model.field(variable)
    native_mask = model.valid_mask(variable)
    level_axis = model.level_axis
    area_weights = _grid_node_weights(model, region, lon0)
    inside = _grid_node_inside(model, region)
    if spec.weighting == "area_weighted":
        weights = area_weights
    elif spec.weighting == "arithmetic":
        weights = inside.astype(np.float64)
    else:
        raise ReferenceError(f"unknown reference weighting {spec.weighting!r}")

    def layer_mean(layer: xr.DataArray, mask: xr.DataArray) -> tuple[float, float]:
        values = np.asarray(layer.transpose("latitude", "longitude").values, dtype=np.float64)
        valid = np.asarray(mask.transpose("latitude", "longitude").values, dtype=bool)
        if spec.weighting == "area_weighted":
            return _weighted_mean(values, valid, weights)
        usable = valid & np.isfinite(values) & inside
        if not np.any(usable):
            return float("nan"), 0.0
        return float(np.mean(values[usable])), float(np.sum(usable))

    if level_axis is None:
        value, denominator = layer_mean(data, native_mask)
        return (
            None,
            (value,),
            ((denominator,) if spec.weighting == "area_weighted" else None),
        )

    levels = np.asarray(model.level_values, dtype=np.float64)
    values_out: list[float] = []
    areas_out: list[float] = []
    for index in range(levels.size):
        layer = data.isel({level_axis: index})
        mask = native_mask.isel({level_axis: index})
        value, denominator = layer_mean(layer, mask)
        values_out.append(value)
        areas_out.append(denominator)
    return (
        tuple(float(v) for v in levels),
        tuple(values_out),
        tuple(areas_out) if spec.weighting == "area_weighted" else None,
    )


def _polygon_parts(geometry: Any) -> list[Polygon]:
    if geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry]
    if geometry.geom_type in ("MultiPolygon", "GeometryCollection"):
        parts: list[Polygon] = []
        for item in geometry.geoms:
            parts.extend(_polygon_parts(item))
        return parts
    return []


def _barycentric_values(
    triangle_xy: np.ndarray, triangle_values: np.ndarray, point: np.ndarray
) -> float:
    p0, p1, p2 = triangle_xy
    matrix = np.column_stack([p1 - p0, p2 - p0])
    try:
        coordinates = np.linalg.solve(matrix, point - p0)
    except np.linalg.LinAlgError as exc:  # pragma: no cover - Delaunay avoids degenerate triangles
        raise ReferenceError("degenerate scatter triangle during reference integration") from exc
    weights = np.array([1.0 - coordinates[0] - coordinates[1], coordinates[0], coordinates[1]])
    return float(np.dot(weights, triangle_values))


def _integrate_linear_over_polygon(
    polygon: Polygon, triangle_xy: np.ndarray, triangle_values: np.ndarray
) -> float:
    coordinates = np.asarray(polygon.exterior.coords, dtype=np.float64)
    if coordinates.shape[0] < 4:
        return 0.0
    values = np.array(
        [_barycentric_values(triangle_xy, triangle_values, point) for point in coordinates[:-1]]
    )
    integral = 0.0
    origin = coordinates[0]
    origin_value = values[0]
    for index in range(1, len(coordinates) - 2):
        p1 = coordinates[index]
        p2 = coordinates[index + 1]
        area = 0.5 * abs(
            (p1[0] - origin[0]) * (p2[1] - origin[1]) - (p1[1] - origin[1]) * (p2[0] - origin[0])
        )
        integral += area * (origin_value + values[index] + values[index + 1]) / 3.0
    return integral


def _scatter_reference(
    model: SeismicModel,
    variable: str,
    spec: ReferenceSpec,
    region: _ResolvedRegion,
    lon0: float,
) -> tuple[float, float | None, str]:
    data = np.asarray(model.field(variable).values, dtype=np.float64)
    valid = np.asarray(model.valid_mask(variable).values, dtype=bool)
    lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
    if not np.any(valid):
        raise ReferenceError("scattered model has no valid data nodes")
    if spec.weighting == "arithmetic":
        inside = np.ones(lat.shape, dtype=bool)
        if region.kind == "station_hull":
            assert region.polygon_lonlat is not None
            inside = np.asarray(intersects_xy(region.polygon_lonlat, lon, lat), dtype=bool)
        elif region.kind == "map_region":
            assert region.map_bounds is not None
            west, east, south, north = region.map_bounds
            inside = (
                (lon >= west - 1e-10)
                & (lon <= east + 1e-10)
                & (lat >= south - 1e-10)
                & (lat <= north + 1e-10)
            )
        usable = valid & inside & np.isfinite(data)
        if not np.any(usable):
            return float("nan"), None, "arithmetic_valid_scatter_nodes"
        return float(np.mean(data[usable])), None, "arithmetic_valid_scatter_nodes"

    all_valid = valid & np.isfinite(data)
    valid_indices = np.flatnonzero(all_valid)
    if valid_indices.size < 3:
        raise ReferenceError(
            "area-weighted scattered reference requires at least three valid points"
        )
    if not (np.all(np.isfinite(lon)) and np.all(np.isfinite(lat))):
        raise ReferenceError("scattered coordinates must be finite for reference integration")
    x, y = latlon_to_equal_area(lon, lat, lon0=lon0)
    xy = np.column_stack([x, y])
    try:
        # Triangulate all sites, not only valid ones: skipping invalid sites
        # would re-triangulate across a hole and bridge missing coverage.
        triangulation = Delaunay(xy)
    except QhullError as exc:
        raise ReferenceError(
            "area-weighted scattered reference requires non-collinear points"
        ) from exc
    region_geometry = region.polygon_equal_area
    total_area = 0.0
    total_integral = 0.0
    for simplex in triangulation.simplices:
        if not np.all(all_valid[simplex]):
            continue
        triangle_xy = xy[simplex]
        triangle_values = data[simplex]
        triangle = Polygon(triangle_xy)
        clipped = triangle if region_geometry is None else triangle.intersection(region_geometry)
        for part in _polygon_parts(clipped):
            if part.area <= 0:
                continue
            total_integral += _integrate_linear_over_polygon(part, triangle_xy, triangle_values)
            total_area += float(part.area)
    if total_area <= 0:
        return float("nan"), 0.0, "delaunay_linear_triangle_equal_area"
    return total_integral / total_area, total_area, "delaunay_linear_triangle_equal_area"


def _resolve_explicit(
    model: SeismicModel, spec: ReferenceSpec
) -> tuple[tuple[float, ...] | None, tuple[float, ...]]:
    if spec.method != "explicit":
        raise ReferenceError("internal: _resolve_explicit called for a non-explicit method")
    if spec.value is not None:
        if not math.isfinite(spec.value):
            raise ReferenceError("explicit reference value must be finite")
        return None, (float(spec.value),)
    if spec.values is None or len(spec.values) == 0:
        raise ReferenceError("explicit reference requires scalar value or per-level values")
    level_axis = model.level_axis
    if level_axis is None:
        raise ReferenceError(
            "per-level explicit reference values require a model with a depth/period axis"
        )
    native = np.asarray(model.level_values, dtype=np.float64)
    supplied = sorted(((float(level), float(value)) for level, value in spec.values))
    supplied_levels = np.array([item[0] for item in supplied], dtype=np.float64)
    if supplied_levels.size != native.size:
        raise ReferenceError(
            "explicit reference levels must match every native model level "
            f"({supplied_levels.size} supplied vs {native.size} native)"
        )
    tolerance = 1e-9 * max(1.0, float(np.max(np.abs(native))))
    if not np.allclose(supplied_levels, native, rtol=0, atol=tolerance):
        raise ReferenceError("explicit reference levels do not match the model's native levels")
    values = tuple(float(item[1]) for item in supplied)
    if not all(math.isfinite(value) for value in values):
        raise ReferenceError("explicit reference values must be finite")
    return tuple(float(v) for v in native), values


def compute_reference(
    model: SeismicModel,
    variable: str,
    spec: ReferenceSpec | None = None,
    *,
    stations: StationSet | None = None,
    map_region: tuple[float, float, float, float] | None = None,
) -> ReferenceProfile:
    """Compute a traceable reference profile for one model variable.

    The default specification is a horizontal mean with region auto and
    area-weighted averaging. Passing a non-None ``map_region`` only affects the
    result when the specification explicitly uses ``region='map_region'``.
    """

    if variable not in model.variable_names:
        raise ReferenceError(f"unknown model variable {variable!r}")
    metadata = model.variable_metadata(variable)
    if spec is None:
        spec = ReferenceSpec()
    if spec.method == "explicit":
        levels, values = _resolve_explicit(model, spec)
        return ReferenceProfile(
            model_id=model.id,
            variable=variable,
            units=metadata.units,
            method=spec.method,
            weighting="explicit",
            region_requested=spec.region,
            region_used="explicit",
            region_reason="explicit_reference_values",
            levels=levels,
            values=values,
            areas_m2=None,
            integration_algorithm=None,
            notes=("explicit scalar/level values supplied by the user",),
        )

    if spec.method != "horizontal_mean":
        raise ReferenceError(f"unknown reference method {spec.method!r}")
    if model.topology.is_scattered and model.level_axis is not None:
        raise ReferenceError("3-D scattered reference integration is not supported in Stage 1")

    lon_interval = _model_longitude_interval(model)
    lon0 = float((lon_interval[0] + lon_interval[1]) / 2.0)
    region = _resolve_region(model, spec, stations, map_region, lon0=lon0)
    if model.topology.is_grid:
        levels, values, areas = _grid_reference(model, variable, spec, region, lon0)
        algorithm = (
            "spherical_equal_area_node_cells"
            if spec.weighting == "area_weighted"
            else "valid_node_arithmetic_mean_in_region"
        )
    elif model.topology.is_scattered:
        value, area, algorithm = _scatter_reference(model, variable, spec, region, lon0)
        levels, values, areas = None, (value,), ((area,) if area is not None else None)
    else:
        raise ReferenceError(f"unsupported topology {model.topology.kind!r}")

    return ReferenceProfile(
        model_id=model.id,
        variable=variable,
        units=metadata.units,
        method=spec.method,
        weighting=spec.weighting,
        region_requested=spec.region,
        region_used=region.kind,
        region_reason=region.reason,
        levels=levels,
        values=values,
        areas_m2=areas,
        station_layer=region.station_layer,
        station_ids=region.station_ids,
        integration_algorithm=algorithm,
        notes=region.notes,
    )


def _velocity_quantity(metadata: VariableMetadata) -> bool:
    quantity = (metadata.quantity or "").lower()
    if not quantity:
        return True
    accepted = (
        "velocity",
        "速度",
        "vs",
        "vp",
        "vsv",
        "vsh",
        "phase_velocity",
        "group_velocity",
    )
    return any(token in quantity for token in accepted)


def _reference_vector(
    model: SeismicModel, variable: str, reference: ReferenceProfile
) -> tuple[np.ndarray, tuple[int, ...] | None]:
    """Validate a reference profile and return its broadcast shape description."""

    metadata = model.variable_metadata(variable)
    if reference.variable != variable:
        raise ReferenceError(
            f"reference profile is for {reference.variable!r}, not variable {variable!r}"
        )
    if reference.units != metadata.units:
        raise ReferenceError(
            f"reference units {reference.units!r} do not match variable units {metadata.units!r}"
        )
    levels = model.level_values
    if model.level_axis is None:
        values = reference.values_for_levels(None)
        return np.asarray(values, dtype=np.float64), None
    if model.topology.is_scattered:
        raise ReferenceError("3-D scattered representation conversion is not supported in Stage 1")
    assert levels is not None
    values = reference.values_for_levels(np.asarray(levels, dtype=np.float64))
    # Data are normalised with the level dimension first.
    return np.asarray(values, dtype=np.float64), (len(values), 1, 1)


def _validate_reference_positive(values: np.ndarray) -> None:
    if not np.all(np.isfinite(values)):
        raise ReferenceError("reference contains non-finite values and cannot be used")
    if np.any(values <= 0):
        raise ReferenceError("reference values must be positive for relative/absolute conversion")


def _new_metadata(
    metadata: VariableMetadata,
    *,
    units: str,
    representation: str,
    transformation: str,
) -> VariableMetadata:
    original_units = metadata.original_units or metadata.units
    original_representation = metadata.original_representation or metadata.representation
    conversion = transformation
    if metadata.conversion:
        conversion = f"{metadata.conversion}; {transformation}"
    return VariableMetadata(
        name=metadata.name,
        units=units,
        representation=representation,  # type: ignore[arg-type]
        quantity=metadata.quantity,
        original_units=original_units,
        original_representation=original_representation,
        conversion=conversion,
    )


def absolute_to_relative(
    model: SeismicModel, variable: str, reference: ReferenceProfile
) -> SeismicModel:
    """Convert an absolute velocity variable to percent relative anomaly.

    If the variable is already relative the model is returned unchanged (the
    transform is never applied twice). Unknown representations, non-velocity
    quantities and invalid/zero/non-finite reference values are rejected.
    """

    metadata = model.variable_metadata(variable)
    if metadata.representation == "relative":
        return model
    if metadata.representation != "absolute":
        raise ReferenceError(
            f"variable {variable!r} has representation {metadata.representation!r}; "
            "it must be explicitly 'absolute' before absolute-to-relative conversion"
        )
    if not is_velocity_unit(metadata.units) or not _velocity_quantity(metadata):
        raise ReferenceError(
            f"variable {variable!r} is not a velocity quantity "
            f"(units={metadata.units!r}, quantity={metadata.quantity!r}); "
            "absolute/relative conversion is only valid for velocities"
        )
    vector, shape = _reference_vector(model, variable, reference)
    _validate_reference_positive(vector)
    if shape is not None:
        vector = vector.reshape(shape)
    values = np.asarray(model.field(variable).values, dtype=np.float64)
    relative = 100.0 * (values - vector) / vector
    dataset = model.dataset.copy(deep=True)
    dataset[variable] = (model.field(variable).dims, relative)
    dataset[variable].attrs = dict(model.field(variable).attrs)
    new_metadata = _new_metadata(
        metadata,
        units="%",
        representation="relative",
        transformation="absolute_to_relative: 100*(V-Vref)/Vref",
    )
    variables = dict(model.provenance.variables)
    variables[variable] = new_metadata
    provenance = replace(
        model.provenance,
        variables=variables,
        transformations=(*model.provenance.transformations, "absolute_to_relative"),
        notes=(
            *model.provenance.notes,
            f"reference for {variable}: {reference.region_used}/{reference.weighting} "
            f"({reference.method})",
        ),
    )
    return model.with_dataset(dataset, provenance=provenance)


def relative_to_absolute(
    model: SeismicModel, variable: str, reference: ReferenceProfile
) -> SeismicModel:
    """Inverse transform using a matching, valid positive reference profile."""

    metadata = model.variable_metadata(variable)
    if metadata.representation == "absolute":
        return model
    if metadata.representation != "relative":
        raise ReferenceError(
            f"variable {variable!r} has representation {metadata.representation!r}; "
            "it must be explicitly 'relative' before relative-to-absolute conversion"
        )
    if not is_relative_unit(metadata.units) or not _velocity_quantity(metadata):
        raise ReferenceError(
            f"variable {variable!r} is not a relative velocity quantity "
            f"(units={metadata.units!r}); inverse transform is not allowed"
        )
    if reference.units != "km/s":
        raise ReferenceError(
            f"inverse transform requires a km/s velocity reference, got {reference.units!r}"
        )
    # The reference profile was normally computed from absolute data with the
    # same variable name. Permit the inverse only after validating its shape.
    vector, shape = _reference_vector(
        replace(
            model,
            provenance=replace(
                model.provenance,
                variables={
                    **dict(model.provenance.variables),
                    variable: replace(metadata, units="km/s"),
                },
            ),
        ),
        variable,
        reference,
    )
    _validate_reference_positive(vector)
    if shape is not None:
        vector = vector.reshape(shape)
    values = np.asarray(model.field(variable).values, dtype=np.float64)
    absolute = vector * (1.0 + values / 100.0)
    dataset = model.dataset.copy(deep=True)
    dataset[variable] = (model.field(variable).dims, absolute)
    dataset[variable].attrs = dict(model.field(variable).attrs)
    new_metadata = _new_metadata(
        metadata,
        units="km/s",
        representation="absolute",
        transformation="relative_to_absolute: Vref*(1+dV/100)",
    )
    variables = dict(model.provenance.variables)
    variables[variable] = new_metadata
    provenance = replace(
        model.provenance,
        variables=variables,
        transformations=(*model.provenance.transformations, "relative_to_absolute"),
        notes=(
            *model.provenance.notes,
            f"reference for {variable}: {reference.region_used}/{reference.weighting} "
            f"({reference.method})",
        ),
    )
    return model.with_dataset(dataset, provenance=provenance)


__all__ = [
    "ReferenceProfile",
    "ReferenceSpec",
    "absolute_to_relative",
    "compute_reference",
    "relative_to_absolute",
]
