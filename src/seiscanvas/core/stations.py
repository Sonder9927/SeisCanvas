"""Station collections and station-convex-hull geometry."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from shapely.geometry import MultiPoint, Polygon

from seiscanvas.core.coordinates import align_longitudes_to_interval
from seiscanvas.core.errors import MaskError


@dataclass(frozen=True, slots=True)
class Station:
    """One station record. Network/name are optional descriptive fields."""

    longitude: float
    latitude: float
    network: str | None = None
    station: str | None = None
    elevation_m: float | None = None

    @property
    def identifier(self) -> str | None:
        if self.network and self.station:
            return f"{self.network}.{self.station}"
        return self.station or self.network


@dataclass(frozen=True, slots=True)
class StationSet:
    """A station layer's interpreted records."""

    layer_id: str
    stations: tuple[Station, ...]
    source_path: str | None = None

    def identifiers(self) -> tuple[str, ...]:
        identifiers = [station.identifier for station in self.stations if station.identifier]
        if not identifiers:
            return tuple(
                f"{station.longitude:.9g},{station.latitude:.9g}" for station in self.stations
            )
        return tuple(identifiers)


def unique_station_coordinates(
    stations: StationSet, longitude_interval: tuple[float, float] | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Unique, finite station positions; duplicates are collapsed by position."""

    coordinates: list[tuple[float, float]] = []
    for station in stations.stations:
        lon, lat = station.longitude, station.latitude
        if np.isfinite(lon) and np.isfinite(lat):
            coordinates.append((float(lon), float(lat)))
    if not coordinates:
        return np.empty(0), np.empty(0)
    array = np.asarray(coordinates, dtype=np.float64)
    if longitude_interval is not None:
        array[:, 0] = align_longitudes_to_interval(array[:, 0], longitude_interval)
    # Round only for identity comparison; preserve original values in results.
    _, first_indices = np.unique(np.round(array, decimals=10), axis=0, return_index=True)
    unique = array[np.sort(first_indices)]
    return unique[:, 0], unique[:, 1]


def station_convex_hull(
    stations: StationSet, longitude_interval: tuple[float, float] | None = None
) -> Polygon:
    """Return the station convex hull in continuous lon/lat coordinates.

    At least three unique, non-collinear positions are required. No silent
    fallback is allowed here; callers choosing auto must handle this explicitly
    and report why a different region was used.
    """

    longitudes, latitudes = unique_station_coordinates(stations, longitude_interval)
    if longitudes.size < 3:
        raise MaskError(
            f"station set {stations.layer_id!r} has fewer than three unique valid stations "
            f"({longitudes.size} found)"
        )
    hull = MultiPoint(np.column_stack([longitudes, latitudes])).convex_hull
    if not isinstance(hull, Polygon) or hull.is_empty or hull.area <= 1e-14:
        raise MaskError(
            f"station set {stations.layer_id!r} is collinear; a convex hull needs "
            "three non-collinear stations"
        )
    return hull
