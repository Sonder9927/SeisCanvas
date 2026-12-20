"""Longitude-branch handling and spherical equal-area geometry.

Areas used by the reference-speed integration are computed on a sphere of mean
radius 6371008.8 m with the cylindrical equal-area mapping
``x = R * radians(lon), y = R * sin(radians(lat))``. This mapping has the exact
spherical area element and makes every lat/lon rectangle a rectangle, which is
useful for independent analytic verification. It is distinct from the WGS84
ellipsoidal geometry used for map rendering and geodesic sections.
"""

from __future__ import annotations

import math

import numpy as np
from shapely import segmentize
from shapely.geometry import Polygon

from seiscanvas.core.errors import TopologyError

EARTH_RADIUS_M = 6_371_008.8
_LONGITUDE_TOL = 1e-9


def unwrap_longitudes(values) -> tuple[np.ndarray, tuple[float, float]]:
    """Return a continuous branch for a set of longitude coordinates.

    The branch is the minimal circular arc covering the values, shifted by a
    multiple of 360 degrees to stay closest to the supplied numeric branch.
    Values which differ only by 360 degrees are reported as duplicate
    longitudes rather than silently merged.
    """

    original = np.asarray(values, dtype=np.float64)
    if original.ndim != 1:
        raise TopologyError("longitude coordinates must be a one-dimensional array")
    if not np.all(np.isfinite(original)):
        raise TopologyError("longitude coordinates must be finite")
    if original.size == 0:
        raise TopologyError("longitude coordinates must not be empty")
    unique = np.unique(original)
    normalized = np.unique(np.mod(unique, 360.0))
    if normalized.size == 1:
        start = float(normalized[0])
    else:
        gaps = np.diff(np.concatenate([normalized, [normalized[0] + 360.0]]))
        # Largest gap separates the covering arc's end from its start.
        start_index = int(np.argmax(gaps))
        start = float(normalized[(start_index + 1) % normalized.size])

    mapped_unique = start + np.mod(unique - start, 360.0)
    if np.unique(mapped_unique).size != unique.size:
        raise TopologyError(
            "longitude coordinates contain duplicates after branch canonicalisation "
            "(values differing by 360 degrees cannot coexist in one grid)"
        )

    center = float((mapped_unique.min() + mapped_unique.max()) / 2.0)
    median_original = float(np.median(unique))
    shift = 360.0 * round((median_original - center) / 360.0)
    mapped_unique = mapped_unique + shift

    # Map every original occurrence through the same branch and ordering.
    mapping = {float(orig): float(canon) for orig, canon in zip(unique, mapped_unique, strict=True)}
    mapped = np.array([mapping[float(value)] for value in original], dtype=np.float64)
    return mapped, (float(mapped.min()), float(mapped.max()))


def align_longitude_to_interval(
    value: float,
    interval: tuple[float, float],
    *,
    tolerance: float = _LONGITUDE_TOL,
) -> float:
    """Shift one longitude by a multiple of 360 into ``interval`` when possible.

    If the interval spans less than 360 degrees and no equivalent lies inside,
    the closest equivalent outside is returned (and is then out of range for
    sampling). This function never wraps coordinates modulo 360 blindly.
    """

    low, high = interval
    if high < low:
        raise ValueError("longitude interval must be ordered")
    center = (low + high) / 2.0
    base = float(value)
    k0 = round((center - base) / 360.0)
    candidates = [base + 360.0 * (k0 + delta) for delta in (0, -1, 1, -2, 2)]
    inside = [
        candidate for candidate in candidates if low - tolerance <= candidate <= high + tolerance
    ]
    if inside:
        return min(inside, key=lambda candidate: abs(candidate - center))
    return min(candidates, key=lambda candidate: abs(candidate - center))


def align_longitudes_to_interval(values, interval: tuple[float, float]) -> np.ndarray:
    """Vectorised version of ``align_longitude_to_interval``.

    The map target grid contains ~58k coordinates but only a few hundred distinct
    values; vectorising the five-candidate shift search removes a Python loop
    that previously dominated render time.  Candidate order and first-min
    tie-breaking mirror the scalar helper exactly.
    """

    array = np.asarray(values, dtype=np.float64)
    flat = array.ravel()
    if flat.size == 0:
        return flat.reshape(array.shape).copy()
    low, high = (float(interval[0]), float(interval[1]))
    if high < low:
        raise ValueError("longitude interval must be ordered")
    center = (low + high) / 2.0
    k0 = np.rint((center - flat) / 360.0)
    deltas = np.asarray([0.0, -1.0, 1.0, -2.0, 2.0], dtype=np.float64)
    candidates = flat[:, np.newaxis] + 360.0 * (k0[:, np.newaxis] + deltas[np.newaxis, :])
    inside = (candidates >= low - _LONGITUDE_TOL) & (candidates <= high + _LONGITUDE_TOL)
    distance = np.abs(candidates - center)
    inside_choice = np.argmin(np.where(inside, distance, np.inf), axis=1)
    outside_choice = np.argmin(distance, axis=1)
    choice = np.where(inside.any(axis=1), inside_choice, outside_choice)
    aligned = candidates[np.arange(flat.size), choice]
    return aligned.reshape(array.shape)


def align_interval_to_interval(
    interval: tuple[float, float], target: tuple[float, float]
) -> tuple[float, float]:
    """Shift an ordered longitude interval by 360*k to maximise target overlap."""

    low, high = interval
    target_low, target_high = target
    if high < low:
        raise ValueError("longitude interval must be ordered")
    best: tuple[float, float, float, float] | None = None
    for k in (-2, -1, 0, 1, 2):
        shifted = (low + 360.0 * k, high + 360.0 * k)
        overlap = max(0.0, min(shifted[1], target_high) - max(shifted[0], target_low))
        gap = max(0.0, max(shifted[0] - target_high, target_low - shifted[1]))
        score = (overlap, -gap, -abs(k))
        if best is None or score > best[:3]:
            best = (overlap, -gap, -abs(k), k)  # type: ignore[assignment]
    assert best is not None
    k = int(best[3])
    return (low + 360.0 * k, high + 360.0 * k)


def latlon_to_equal_area(
    longitude, latitude, *, lon0: float = 0.0
) -> tuple[np.ndarray, np.ndarray]:
    """Spherical cylindrical equal-area coordinates in metres."""

    lon = np.asarray(longitude, dtype=np.float64)
    lat = np.asarray(latitude, dtype=np.float64)
    x = EARTH_RADIUS_M * np.radians(lon - lon0)
    y = EARTH_RADIUS_M * np.sin(np.radians(lat))
    return x, y


def spherical_rectangle_area(west: float, east: float, south: float, north: float) -> float:
    """Exact spherical area (m²) of a lat/lon rectangle."""

    return float(
        EARTH_RADIUS_M**2
        * math.radians(east - west)
        * (math.sin(math.radians(north)) - math.sin(math.radians(south)))
    )


def densify_geographic_polygon(polygon: Polygon, *, max_segment_deg: float = 0.05) -> Polygon:
    """Densify straight lon/lat edges before the nonlinear equal-area mapping."""

    if polygon.is_empty:
        return polygon
    return segmentize(polygon, max_segment_deg)


def geographic_polygon_to_equal_area(
    polygon: Polygon,
    *,
    lon0: float = 0.0,
    max_segment_deg: float = 0.05,
) -> Polygon:
    """Map a lon/lat polygon into the spherical equal-area plane.

    Edges are densified in geographic coordinates so that straight lon/lat
    segments (not straight segments in the equal-area plane) are represented.
    """

    if polygon.is_empty:
        return Polygon()
    dense = densify_geographic_polygon(polygon, max_segment_deg=max_segment_deg)
    if dense.geom_type != "Polygon":
        # Convex station hulls are polygons; guard against degenerate inputs.
        polygons = list(getattr(dense, "geoms", []))
        if len(polygons) != 1:
            return Polygon()
        dense = polygons[0]

    def convert_ring(ring) -> list[tuple[float, float]]:
        coordinates = np.asarray(ring.coords, dtype=np.float64)
        x, y = latlon_to_equal_area(coordinates[:, 0], coordinates[:, 1], lon0=lon0)
        return [(float(xi), float(yi)) for xi, yi in zip(x, y, strict=True)]

    holes = [convert_ring(interior) for interior in dense.interiors]
    return Polygon(convert_ring(dense.exterior), holes).buffer(0)
