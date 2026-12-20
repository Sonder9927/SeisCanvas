"""Horizontal slicing of grid and scattered models."""

from __future__ import annotations

import math

import numpy as np
import xarray as xr

from seiscanvas.core.errors import SamplingError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.core.model import SeismicModel


def native_levels(model: SeismicModel, variable: str | None = None) -> np.ndarray:
    """Return native depth/period levels (optionally only levels with valid data)."""

    levels = model.level_values
    if levels is None:
        raise SamplingError("model has no depth/period level axis")
    if variable is None:
        return np.asarray(levels, dtype=np.float64)
    if variable not in model.variable_names:
        raise SamplingError(f"unknown model variable {variable!r}")
    if not model.topology.is_grid:
        raise SamplingError("native valid levels are only defined for gridded models")
    mask = model.valid_mask(variable)
    level_axis = model.level_axis
    if level_axis is None or level_axis not in mask.dims:
        return np.asarray(levels, dtype=np.float64)
    other_dims = [dim for dim in mask.dims if dim != level_axis]
    has_any = mask.any(dim=other_dims).values.astype(bool)
    return np.asarray(levels, dtype=np.float64)[has_any]


def _validate_target_axis(values, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or array.size == 0:
        raise SamplingError(f"target {name} coordinates must be a non-empty 1-D array")
    if not np.all(np.isfinite(array)):
        raise SamplingError(f"target {name} coordinates must be finite")
    if np.any(np.diff(array) <= 0):
        raise SamplingError(f"target {name} coordinates must be strictly increasing")
    return array


def horizontal_slice(
    model: SeismicModel,
    variable: str,
    level: float | None = None,
    *,
    longitudes=None,
    latitudes=None,
    method: str = "linear",
) -> xr.DataArray:
    """Sample a horizontal slice.

    For gridded models without ``longitudes``/``latitudes`` the native
    horizontal coordinates are used, so no resampling is imposed. Scattered
    models require an explicit 1-D target grid. A non-native level is linearly
    sampled along the depth/period axis (the returned ``attrs`` record
    ``interpolated_level``); values outside the level range are NaN.
    """

    if variable not in model.variable_names:
        raise SamplingError(f"unknown model variable {variable!r}")
    level_axis = model.level_axis
    if level_axis is None:
        if level is not None:
            raise SamplingError("level was supplied for a model without a depth/period axis")
        level_value = None
        interpolated_level = None
    else:
        if level is None:
            raise SamplingError(
                f"model has a {level_axis} axis; a level must be selected "
                f"(native levels: {model.level_values.tolist()})"
            )
        level_value = float(level)
        if not math.isfinite(level_value):
            raise SamplingError("level must be finite")
        native = model.level_values
        assert native is not None
        tolerance = 1e-10 * max(1.0, float(native[-1] - native[0]))
        interpolated_level = not bool(np.any(np.abs(native - level_value) <= tolerance))
        if model.topology.is_scattered:
            raise SamplingError("scattered depth/period slices are not supported in Stage 1")

    if longitudes is None and latitudes is None:
        if not model.topology.is_grid:
            raise SamplingError(
                "scattered horizontal slices require explicit target longitudes and latitudes"
            )
        lon_values = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
        lat_values = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
    elif longitudes is not None and latitudes is not None:
        lon_values = _validate_target_axis(longitudes, "longitude")
        lat_values = _validate_target_axis(latitudes, "latitude")
    else:
        raise SamplingError("supply both target longitudes and latitudes, or neither")

    mesh_lon, mesh_lat = np.meshgrid(lon_values, lat_values)
    if level_value is None:
        values = sample_points(model, variable, mesh_lon, mesh_lat, method=method)
    else:
        values = sample_points(
            model, variable, mesh_lon, mesh_lat, levels=level_value, method=method
        )
    attrs: dict[str, object] = {
        "model_id": model.id,
        "variable": variable,
        "method": method,
        "sampling": "horizontal",
    }
    if level_axis is not None:
        attrs["level_axis"] = level_axis
        attrs["level"] = level_value
        attrs["interpolated_level"] = interpolated_level
    return xr.DataArray(
        values,
        dims=("latitude", "longitude"),
        coords={"latitude": lat_values, "longitude": lon_values},
        name=variable,
        attrs=attrs,
    )
