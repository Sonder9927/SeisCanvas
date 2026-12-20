"""WGS84-geodesic vertical-section sampling for depth models."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import xarray as xr
from pyproj import Geod

from seiscanvas.core.coordinates import align_longitude_to_interval, align_longitudes_to_interval
from seiscanvas.core.errors import SamplingError, SectionError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.core.model import SeismicModel

_GEOD = Geod(ellps="WGS84")


@dataclass(frozen=True, slots=True)
class GeodesicSamples:
    """Points and cumulative WGS84 geodesic distances along a section."""

    longitude: np.ndarray
    latitude: np.ndarray
    distance_km: np.ndarray
    total_km: float
    azimuth_deg: float
    back_azimuth_deg: float

    def to_dataarray(self) -> xr.DataArray:
        return xr.DataArray(
            self.distance_km,
            dims=("distance_km",),
            coords={
                "distance_km": self.distance_km,
                "longitude": ("distance_km", self.longitude),
                "latitude": ("distance_km", self.latitude),
            },
            name="distance_km",
        )


def geodesic_samples(
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    samples: int = 201,
    longitude_interval: tuple[float, float] | None = None,
) -> GeodesicSamples:
    """Sample the WGS84 geodesic from ``start`` to ``end`` at equal distances."""

    if samples < 2:
        raise SectionError("a section requires at least two horizontal samples")
    lon1, lat1 = (float(start[0]), float(start[1]))
    lon2, lat2 = (float(end[0]), float(end[1]))
    if not all(math.isfinite(value) for value in (lon1, lat1, lon2, lat2)):
        raise SectionError("section endpoints must be finite")
    if not (-90.0 < lat1 < 90.0 and -90.0 < lat2 < 90.0):
        raise SectionError("section endpoint latitudes must be strictly between -90 and 90")
    if longitude_interval is not None:
        lon1 = align_longitude_to_interval(lon1, longitude_interval)
        lon2 = align_longitude_to_interval(lon2, longitude_interval)
    if lon1 == lon2 and lat1 == lat2:
        raise SectionError("section start and end must be different points")
    azimuth, back_azimuth, total_m = _GEOD.inv(lon1, lat1, lon2, lat2)
    if not math.isfinite(total_m) or total_m <= 0:
        raise SectionError("geodesic distance between section endpoints is invalid")
    distances_m = np.linspace(0.0, total_m, samples)
    lons = np.empty(samples, dtype=np.float64)
    lats = np.empty(samples, dtype=np.float64)
    lons[0], lats[0] = lon1, lat1
    lons[-1], lats[-1] = lon2, lat2
    for index in range(1, samples - 1):
        lon_i, lat_i, _ = _GEOD.fwd(lon1, lat1, azimuth, float(distances_m[index]))
        lons[index] = lon_i
        lats[index] = lat_i
    if longitude_interval is not None:
        lons = align_longitudes_to_interval(lons, longitude_interval)
    return GeodesicSamples(
        longitude=lons,
        latitude=lats,
        distance_km=distances_m / 1000.0,
        total_km=float(total_m / 1000.0),
        azimuth_deg=float(azimuth),
        back_azimuth_deg=float(back_azimuth),
    )


@dataclass(frozen=True, slots=True)
class VerticalSection:
    """Vertical section values on (depth, distance) with explicit geodesic coords."""

    model_id: str
    variable: str
    start: tuple[float, float]
    end: tuple[float, float]
    depths_km: np.ndarray
    distance_km: np.ndarray
    longitude: np.ndarray
    latitude: np.ndarray
    values: np.ndarray
    sampling: str = "geodesic_equidistant"
    method: str = "linear"
    depth_range: tuple[float, float] | None = None
    total_km: float = 0.0
    azimuth_deg: float = 0.0

    def to_dataarray(self) -> xr.DataArray:
        attrs: dict[str, object] = {
            "model_id": self.model_id,
            "variable": self.variable,
            "sampling": self.sampling,
            "method": self.method,
            "start": list(self.start),
            "end": list(self.end),
            "total_km": self.total_km,
        }
        if self.depth_range is not None:
            attrs["depth_range"] = list(self.depth_range)
        return xr.DataArray(
            self.values,
            dims=("depth", "distance_km"),
            coords={
                "depth": self.depths_km,
                "distance_km": self.distance_km,
                "longitude": ("distance_km", self.longitude),
                "latitude": ("distance_km", self.latitude),
            },
            name=self.variable,
            attrs=attrs,
        )


def vertical_section(
    model: SeismicModel,
    variable: str,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    depth_range: tuple[float, float] | None = None,
    samples: int = 201,
    method: str = "linear",
) -> VerticalSection:
    """Sample a basic two-point vertical section along the WGS84 geodesic.

    Only depth models are supported (period models are not sections). Samples
    are taken at the model's native depth levels falling inside ``depth_range``
    (or all levels when no range is given); values outside the model domain
    stay NaN. Endpoint order defines the section direction and distance axis.
    """

    if variable not in model.variable_names:
        raise SectionError(f"unknown model variable {variable!r}")
    if model.level_axis != "depth":
        raise SectionError(
            "vertical sections require a depth model with a depth axis; "
            "period models are not depth sections"
        )
    native_depths = model.level_values
    if native_depths is None or native_depths.size == 0:
        raise SectionError("depth model has no native depth levels")
    if depth_range is not None:
        low, high = depth_range
        if not (math.isfinite(low) and math.isfinite(high) and low < high):
            raise SectionError("depth_range must satisfy low < high")
        depths = native_depths[(native_depths >= low) & (native_depths <= high)]
        if depths.size == 0:
            raise SectionError("no native depth levels fall within depth_range")
    else:
        depths = np.asarray(native_depths, dtype=np.float64)
    lon_coord = np.asarray(model.dataset["longitude"].values, dtype=np.float64)
    interval = (float(lon_coord[0]), float(lon_coord[-1]))
    profile = geodesic_samples(start, end, samples=samples, longitude_interval=interval)
    if profile.latitude.shape != profile.longitude.shape:
        raise SectionError("geodesic sampling returned inconsistent coordinates")

    values = np.empty((depths.size, profile.longitude.size), dtype=np.float64)
    for index, depth in enumerate(depths):
        lon_row = profile.longitude[np.newaxis, :]
        lat_row = profile.latitude[np.newaxis, :]
        levels = np.full((1, profile.longitude.size), float(depth), dtype=np.float64)
        try:
            sampled = sample_points(
                model,
                variable,
                lon_row,
                lat_row,
                levels=levels,
                method=method,
            )
            values[index] = sampled[0]
        except SamplingError as exc:
            raise SectionError(str(exc)) from exc
    effective_start = (float(profile.longitude[0]), float(profile.latitude[0]))
    effective_end = (float(profile.longitude[-1]), float(profile.latitude[-1]))
    return VerticalSection(
        model_id=model.id,
        variable=variable,
        start=effective_start,
        end=effective_end,
        depths_km=np.asarray(depths, dtype=np.float64),
        distance_km=profile.distance_km,
        longitude=profile.longitude,
        latitude=profile.latitude,
        values=values,
        method=method,
        depth_range=depth_range,
        total_km=profile.total_km,
        azimuth_deg=profile.azimuth_deg,
    )
