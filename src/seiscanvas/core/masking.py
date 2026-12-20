"""Display-mask construction. Reference regions are handled separately."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import xarray as xr
from shapely import intersects_xy
from shapely.geometry import Polygon

from seiscanvas.core.errors import MaskError
from seiscanvas.core.model import VALID_MASK_VAR, SeismicModel
from seiscanvas.core.stations import StationSet, station_convex_hull


@dataclass(frozen=True, slots=True)
class MaskResult:
    """Result of a display-mask request, including which rule actually applied."""

    mask: xr.DataArray
    method_requested: str
    method_used: str
    reason: str
    station_layer: str | None = None


def _horizontal_points(model: SeismicModel) -> tuple[np.ndarray, np.ndarray]:
    if model.topology.is_grid:
        lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
        lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
        lon2, lat2 = np.meshgrid(lon, lat)
        return lon2, lat2
    if model.topology.is_scattered:
        lon = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
        lat = np.asarray(model.dataset["latitude"].values, dtype=np.float64)
        return lon, lat
    raise MaskError(f"unsupported topology {model.topology.kind!r}")


def _geometry_horizontal_mask(model: SeismicModel, polygon_lonlat: Polygon) -> xr.DataArray:
    lon, lat = _horizontal_points(model)
    if model.topology.is_grid:
        # intersects_xy includes the boundary of the hull.
        inside = intersects_xy(polygon_lonlat, lon, lat)
        return xr.DataArray(
            inside,
            dims=("latitude", "longitude"),
            coords={
                "latitude": model.dataset["latitude"].values,
                "longitude": model.dataset["longitude"].values,
            },
        )
    return xr.DataArray(inside := intersects_xy(polygon_lonlat, lon, lat), dims=("point",))


def compute_display_mask(
    model: SeismicModel,
    variable: str,
    method: Literal["auto", "full", "station_hull", "valid_mask", "polygon"] = "auto",
    *,
    stations: StationSet | None = None,
    polygon: Polygon | None = None,
    polygon_longitude_interval: tuple[float, float] | None = None,
) -> MaskResult:
    """Build a boolean display mask intersected with the native valid domain.

    Reference speed has its own independent region policy and is never computed
    from this display mask. Explicit masks that lack their required source
    raise; they never silently fall back. ``auto`` follows the design order:
    native valid mask, then a supplied station hull, then the valid model
    domain. Native validity (finite data plus valid_mask) is always intersected.
    """

    if variable not in model.variable_names:
        raise MaskError(f"unknown model variable {variable!r}")
    base = model.valid_mask(variable)
    method_used = method
    reason = "explicit"
    station_layer: str | None = None

    if method == "auto":
        if model.has_valid_mask:
            method_used = "valid_mask"
            reason = "native_valid_mask_present"
        elif stations is not None:
            method_used = "station_hull"
            reason = "station_hull_bound"
        else:
            method_used = "full"
            reason = "model_valid_domain"

    if method_used in ("full", "valid_mask"):
        if method_used == "valid_mask" and not model.has_valid_mask:
            raise MaskError(
                "display mask method 'valid_mask' requires a native valid_mask variable"
            )
        mask = base
    elif method_used == "station_hull":
        if stations is None:
            raise MaskError("display mask method 'station_hull' requires a station set")
        interval = _longitude_interval(model)
        hull = station_convex_hull(stations, interval)
        horizontal = _geometry_horizontal_mask(model, hull)
        mask = base & horizontal
        station_layer = stations.layer_id
    elif method_used == "polygon":
        if polygon is None:
            raise MaskError("display mask method 'polygon' requires a polygon")
        if polygon_longitude_interval is not None:
            # Caller-provided polygon is expected to be in the model branch; only
            # validate geographic sanity here.
            if polygon.is_empty:
                raise MaskError("the display polygon is empty")
        horizontal = _geometry_horizontal_mask(model, polygon)
        mask = base & horizontal
        reason = "explicit_polygon"
    else:  # pragma: no cover - Pydantic/typing guards known values
        raise MaskError(f"unknown display mask method {method!r}")
    return MaskResult(
        mask=mask.transpose(*base.dims),
        method_requested=method,
        method_used=method_used,
        reason=reason,
        station_layer=station_layer,
    )


def _longitude_interval(model: SeismicModel) -> tuple[float, float]:
    longitude = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    return float(longitude.min()), float(longitude.max())


def apply_mask(values: xr.DataArray, mask: xr.DataArray) -> xr.DataArray:
    """Set invalid nodes to NaN (xarray broadcasting/alignment)."""

    if values.dims != mask.dims:
        mask = mask.broadcast_like(values).transpose(*values.dims)
    return values.where(mask, np.nan)


__all__ = [
    "MaskResult",
    "VALID_MASK_VAR",
    "apply_mask",
    "compute_display_mask",
]
