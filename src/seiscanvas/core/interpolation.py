"""Conservative grid/scattered interpolation with no extrapolation.

Regular and non-uniform rectilinear grids use axis-wise linear (bilinear /
trilinear) weights computed from actual coordinate values. Scattered 2-D data
use a Delaunay linear triangulation; extrapolation outside its convex hull is
NaN. A missing node or native invalid mask in any contributing stencil vertex
makes the result NaN: Stage 1 does not bridge gaps or fill holes.
"""

from __future__ import annotations

import itertools
import math

import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from scipy.spatial import Delaunay, QhullError, cKDTree

from seiscanvas.core.coordinates import align_longitudes_to_interval, latlon_to_equal_area
from seiscanvas.core.errors import SamplingError, TopologyError
from seiscanvas.core.model import VALID_MASK_VAR, SeismicModel

_METHODS = {"linear", "nearest", "none"}


def _require_sorted(coords: np.ndarray, name: str) -> None:
    if coords.ndim != 1 or coords.size == 0:
        raise TopologyError(f"{name} coordinate must be a non-empty 1-D array")
    if not np.all(np.isfinite(coords)):
        raise TopologyError(f"{name} coordinate contains non-finite values")
    if np.any(np.diff(coords) <= 0):
        raise TopologyError(f"{name} coordinate must be strictly increasing with no duplicates")


def _grid_arrays(
    model: SeismicModel, variable: str
) -> tuple[np.ndarray, np.ndarray, tuple[str, ...]]:
    data = model.field(variable)
    level_axis = model.level_axis
    desired = tuple(axis for axis in (level_axis, "latitude", "longitude") if axis is not None)
    if set(data.dims) != set(desired):
        raise SamplingError(f"grid variable {variable!r} has dims {data.dims}, expected {desired}")
    values = np.asarray(data.transpose(*desired).values, dtype=np.float64)
    mask = np.asarray(model.valid_mask(variable).transpose(*desired).values, dtype=bool)
    return values, mask, desired


def _axis_weights(
    coords: np.ndarray, value: float, *, method: str, name: str
) -> list[tuple[int, float]] | None:
    """Return one/two (index, weight) options for an axis or None if unavailable."""

    if not math.isfinite(value):
        return None
    coords = np.asarray(coords, dtype=np.float64)
    _require_sorted(coords, name)
    tolerance = 1e-10 * max(1.0, abs(float(coords[-1] - coords[0])))
    if value < coords[0] - tolerance or value > coords[-1] + tolerance:
        return None
    position = int(np.searchsorted(coords, value, side="left"))
    exact = None
    if position < coords.size and abs(coords[position] - value) <= tolerance:
        exact = position
    elif position > 0 and abs(coords[position - 1] - value) <= tolerance:
        exact = position - 1
    if exact is not None:
        return [(exact, 1.0)]
    if method == "none":
        return None
    if method == "nearest":
        position = int(np.searchsorted(coords, value, side="left"))
        if position >= coords.size:
            index = coords.size - 1
        elif position == 0:
            index = 0
        else:
            left = position - 1
            index = left if value - coords[left] <= coords[position] - value else position
        return [(int(index), 1.0)]
    if position == 0:
        return [(0, 1.0)]
    if position >= coords.size:
        return [(int(coords.size - 1), 1.0)]
    low = position - 1
    high = position
    width = coords[high] - coords[low]
    high_weight = (value - coords[low]) / width
    weights: list[tuple[int, float]] = []
    if 1.0 - high_weight > 0:
        weights.append((low, 1.0 - high_weight))
    if high_weight > 0:
        weights.append((high, high_weight))
    return weights


def _sample_grid_point(
    values: np.ndarray,
    mask: np.ndarray,
    axes: tuple[np.ndarray, ...],
    point: tuple[float, ...],
    *,
    method: str,
) -> float:
    options: list[list[tuple[int, float]]] = []
    for coords, coordinate in zip(axes, point, strict=True):
        weights = _axis_weights(coords, coordinate, method=method, name="axis")
        if weights is None:
            return float("nan")
        options.append(weights)

    total = 0.0
    weight_sum = 0.0
    for combination in itertools.product(*options):
        index = tuple(item[0] for item in combination)
        weight = 1.0
        for item in combination:
            weight *= item[1]
        if weight == 0.0:
            continue
        if not bool(mask[index]):
            return float("nan")
        value = float(values[index])
        if not math.isfinite(value):
            return float("nan")
        total += weight * value
        weight_sum += weight
    if weight_sum == 0.0:
        return float("nan")
    return total / weight_sum


def _vector_axis_weights(
    coords: np.ndarray, query_values: np.ndarray, *, method: str, name: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Vectorised equivalent of :func:`_axis_weights`.

    The map renderer samples a regular target grid: its longitude and latitude
    arrays contain only a few hundred distinct values each.  Computing the
    scalar axis helpers for every grid intersection was the dominant cost for
    an otherwise unchanged slice.  Evaluating the same helper once per unique
    coordinate and broadcasting the resulting index/weight pairs preserves
    the exact linear/nearest/none semantics (including tolerance handling and
    invalid-node stencils) while avoiding hundreds of thousands of Python
    calls.  ``np.unique`` also sorts NaNs to the end; ``_axis_weights`` returns
    ``None`` for them exactly as in the scalar path.
    """

    flat = np.asarray(query_values, dtype=np.float64).ravel()
    unique, inverse = np.unique(flat, return_inverse=True)
    low_index = np.zeros(unique.size, dtype=np.intp)
    high_index = np.zeros(unique.size, dtype=np.intp)
    low_weight = np.zeros(unique.size, dtype=np.float64)
    high_weight = np.zeros(unique.size, dtype=np.float64)
    valid = np.zeros(unique.size, dtype=bool)
    for unique_index, value in enumerate(unique):
        options = _axis_weights(coords, float(value), method=method, name=name)
        if options is None:
            continue
        low_index[unique_index] = options[0][0]
        low_weight[unique_index] = options[0][1]
        if len(options) > 1:
            high_index[unique_index] = options[1][0]
            high_weight[unique_index] = options[1][1]
        else:
            high_index[unique_index] = options[0][0]
        valid[unique_index] = True
    return (
        low_index[inverse],
        high_index[inverse],
        low_weight[inverse],
        high_weight[inverse],
        valid[inverse],
    )


def _grid_sample(
    model: SeismicModel,
    variable: str,
    longitudes: np.ndarray,
    latitudes: np.ndarray,
    levels: np.ndarray | None,
    *,
    method: str,
) -> np.ndarray:
    values, mask, dims = _grid_arrays(model, variable)
    axis_names = list(dims)
    axes = tuple(np.asarray(model.dataset[name].values, dtype=np.float64) for name in axis_names)
    lon_coords = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    lon_interval = (float(lon_coords[0]), float(lon_coords[-1]))
    aligned_lons = align_longitudes_to_interval(longitudes, lon_interval)

    output = np.full(longitudes.shape, np.nan, dtype=np.float64)
    flat_lon = np.asarray(aligned_lons, dtype=np.float64).ravel()
    flat_lat = np.asarray(latitudes, dtype=np.float64).ravel()
    flat_levels: np.ndarray | None = None
    if model.level_axis is not None:
        if levels is None:
            raise SamplingError(f"model has a {model.level_axis} axis; level values are required")
        flat_levels = np.asarray(levels, dtype=np.float64).ravel()
    coordinates = ([flat_levels] if flat_levels is not None else []) + [flat_lat, flat_lon]
    if len(coordinates) != len(axes):
        # Should be impossible because axis_names is the same desired dims.
        raise SamplingError("internal sampling dimension mismatch")

    axis_data = []
    all_valid = np.ones(flat_lon.size, dtype=bool)
    for coords, coordinate_values in zip(axes, coordinates, strict=True):
        assert coordinate_values is not None
        low_index, high_index, low_weight, high_weight, valid = _vector_axis_weights(
            coords, coordinate_values, method=method, name="axis"
        )
        axis_data.append((low_index, high_index, low_weight, high_weight))
        all_valid &= valid

    total = np.zeros(flat_lon.size, dtype=np.float64)
    weight_sum = np.zeros(flat_lon.size, dtype=np.float64)
    bad = ~all_valid
    # The scalar path visits ``itertools.product(*options)`` in exactly this
    # order and skips zero weights before checking masks.  Keep that order so
    # results, including NaN propagation from invalid stencil vertices, match.
    for choices in itertools.product((0, 1), repeat=len(axes)):
        weight = np.ones(flat_lon.size, dtype=np.float64)
        indices: list[np.ndarray] = []
        for axis_index, choice in enumerate(choices):
            low_index, high_index, low_weight, high_weight = axis_data[axis_index]
            if choice == 0:
                indices.append(low_index)
                weight *= low_weight
            else:
                indices.append(high_index)
                weight *= high_weight
        active = weight != 0.0
        corner_values = values[tuple(indices)]
        good = active & mask[tuple(indices)] & np.isfinite(corner_values)
        bad |= active & ~good
        total += np.where(good, weight * corner_values, 0.0)
        weight_sum += np.where(good, weight, 0.0)
    result = np.full(flat_lon.size, np.nan, dtype=np.float64)
    np.divide(total, weight_sum, out=result, where=weight_sum != 0.0)
    result[bad | (weight_sum == 0.0)] = np.nan
    output[...] = result.reshape(output.shape)
    return output


def _scatter_arrays(
    model: SeismicModel, variable: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    data = model.field(variable)
    if data.dims != ("point",):
        raise SamplingError(
            f"scattered variable {variable!r} must have exactly the 'point' dimension"
        )
    lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
    values = np.asarray(data.values, dtype=np.float64)
    valid = np.asarray(model.valid_mask(variable).values, dtype=bool)
    if np.any(valid) and (np.any(~np.isfinite(lon[valid])) or np.any(~np.isfinite(lat[valid]))):
        raise TopologyError("scattered coordinates contain non-finite values")
    return np.column_stack([lon, lat]), values, valid


def _scatter_sample(
    model: SeismicModel,
    variable: str,
    longitudes: np.ndarray,
    latitudes: np.ndarray,
    *,
    method: str,
) -> np.ndarray:
    flat_lon = np.asarray(longitudes, dtype=np.float64).ravel()
    flat_lat = np.asarray(latitudes, dtype=np.float64).ravel()
    points, values, valid = _scatter_arrays(model, variable)
    output = np.full(flat_lon.shape, np.nan, dtype=np.float64)
    if flat_lon.size == 0:
        return output.reshape(longitudes.shape)
    coord_ok = np.all(np.isfinite(points), axis=1)
    if not np.all(coord_ok):
        points = points[coord_ok]
        values = values[coord_ok]
        valid = valid[coord_ok]
    all_valid = valid & np.isfinite(values)
    if not np.any(all_valid):
        return output.reshape(longitudes.shape)
    all_lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    interval = (float(all_lon.min()), float(all_lon.max()))
    lon0 = float((interval[0] + interval[1]) / 2.0)
    aligned = align_longitudes_to_interval(flat_lon, interval)

    all_x, all_y = latlon_to_equal_area(points[:, 0], points[:, 1], lon0=lon0)
    all_xy = np.column_stack([all_x, all_y])
    query_x, query_y = latlon_to_equal_area(aligned, flat_lat, lon0=lon0)
    query = np.column_stack([query_x, query_y])
    usable = np.all(np.isfinite(query), axis=1)

    # Exact valid nodes are returned directly even if a neighbouring triangle
    # touches an invalid node. Exact invalid nodes are never filled.
    tree = cKDTree(all_xy)
    nearest_distance, nearest_index = tree.query(query, k=1)
    exact_any = usable & (nearest_distance <= 1e-6)
    exact_valid = exact_any & all_valid[nearest_index]
    output[exact_valid] = values[nearest_index[exact_valid]]
    if method == "none":
        return output.reshape(longitudes.shape)
    remaining = usable & ~exact_any
    if not np.any(remaining):
        return output.reshape(longitudes.shape)

    if all_xy.shape[0] < 3:
        raise SamplingError("scattered interpolation requires at least three non-collinear points")
    try:
        triangulation = Delaunay(all_xy)
    except QhullError as exc:
        raise SamplingError("scattered interpolation requires non-collinear points") from exc
    simplex = triangulation.find_simplex(query, tol=1e-12)
    inside = simplex >= 0
    valid_simplex = np.zeros(query.shape[0], dtype=bool)
    valid_simplex[inside] = np.all(all_valid[triangulation.simplices[simplex[inside]]], axis=1)

    if method == "linear":
        interpolator = LinearNDInterpolator(triangulation, np.where(all_valid, values, np.nan))
        sampled = interpolator(query)
        take = remaining & valid_simplex
        output[take] = sampled[take]
    elif method == "nearest":
        interpolator = NearestNDInterpolator(all_xy[all_valid], values[all_valid])
        sampled = interpolator(query)
        take = remaining & valid_simplex
        output[take] = sampled[take]
    else:  # pragma: no cover - guarded by sample_points
        raise SamplingError(f"unknown interpolation method {method!r}")
    return output.reshape(longitudes.shape)


def sample_points(
    model: SeismicModel,
    variable: str,
    longitudes,
    latitudes,
    levels=None,
    *,
    method: str = "linear",
) -> np.ndarray:
    """Sample a model variable at arbitrary points without extrapolation.

    Parameters
    ----------
    model:
        A :class:`SeismicModel` from the data engine.
    variable:
        Model variable name (not coordinate/mask).
    longitudes, latitudes:
        Scalars or arrays broadcastable to one another; degree, east/north
        positive in the model's longitude branch (equivalent ±360 values are
        aligned internally).
    levels:
        Depth (km) or period (s) values for a 3-D model; required for a level
        model and forbidden for a 2-D model.
    method:
        ``linear`` (default), ``nearest`` or ``none``. Extrapolation is never
        performed: outside the coordinate/hull support the result is NaN.
    """

    if method not in _METHODS:
        raise SamplingError(f"unknown interpolation method {method!r}")
    if variable not in model.variable_names:
        raise SamplingError(f"unknown model variable {variable!r}")
    lon_array = np.asarray(longitudes, dtype=np.float64)
    lat_array = np.asarray(latitudes, dtype=np.float64)
    has_levels = model.level_axis is not None
    if has_levels:
        if levels is None:
            raise SamplingError(f"model has a {model.level_axis} axis; level values are required")
        level_array = np.asarray(levels, dtype=np.float64)
        lon_b, lat_b, level_b = np.broadcast_arrays(lon_array, lat_array, level_array)
    else:
        if levels is not None:
            raise SamplingError("level values were supplied for a model without a level axis")
        lon_b, lat_b = np.broadcast_arrays(lon_array, lat_array)
        level_b = None
    lon_b = np.array(lon_b, dtype=np.float64, copy=True)
    lat_b = np.array(lat_b, dtype=np.float64, copy=True)
    if level_b is not None:
        level_b = np.array(level_b, dtype=np.float64, copy=True)

    if model.topology.is_scattered:
        if level_b is not None:
            raise SamplingError(
                "scattered depth/period interpolation is not supported in Stage 1; "
                "use gridded 3-D models for level sampling"
            )
        return _scatter_sample(model, variable, lon_b, lat_b, method=method)
    if not model.topology.is_grid:
        raise SamplingError(f"unsupported topology {model.topology.kind!r}")
    return _grid_sample(model, variable, lon_b, lat_b, level_b, method=method)


def valid_points_in_region_mask(model: SeismicModel, variable: str) -> np.ndarray:
    """Convenience helper returning the node-level validity mask as a NumPy array."""

    mask = model.valid_mask(variable)
    return np.asarray(mask.values, dtype=bool)


__all__ = ["sample_points", "VALID_MASK_VAR"]
