"""Pixel ↔ map axes ↔ projected ↔ geographic coordinate conversion.

Pixels are measured in the original PNG grid from its top-left corner. This
follows the usual image convention and matches the frontend's `clientX` /
`clientY` after removing CSS scale and letterbox offset.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from seiscanvas.render.models import MapBounds, PreviewMetadata
from seiscanvas.render.projection import (
    lonlat_to_projected_for,
    projected_to_lonlat_for,
)


@dataclass(frozen=True, slots=True)
class ProjectedPoint:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class PixelPoint:
    x: float
    y: float


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


def pixel_in_axes(metadata: PreviewMetadata, x: float, y: float) -> bool:
    """Return whether a pixel (including the continuous axes edge) is in the map."""

    if not _finite(x, y):
        return False
    bbox = metadata.axes_bbox_px
    return bbox.left <= x <= bbox.right and bbox.top <= y <= bbox.bottom


def pixel_to_projected(metadata: PreviewMetadata, x: float, y: float) -> ProjectedPoint:
    """Convert an image pixel to projected map metres (linear in the axes)."""

    if not _finite(x, y):
        raise ValueError("pixel coordinates must be finite")
    bbox = metadata.axes_bbox_px
    projection = metadata.projection
    fx = (x - bbox.left) / (bbox.right - bbox.left)
    fy = (bbox.bottom - y) / (bbox.bottom - bbox.top)
    return ProjectedPoint(
        x=projection.x_min + fx * (projection.x_max - projection.x_min),
        y=projection.y_min + fy * (projection.y_max - projection.y_min),
    )


def projected_to_pixel(metadata: PreviewMetadata, x: float, y: float) -> PixelPoint:
    """Convert projected map metres to an image pixel (inverse of pixel_to_projected)."""

    if not _finite(x, y):
        raise ValueError("projected coordinates must be finite")
    bbox = metadata.axes_bbox_px
    projection = metadata.projection
    fx = (x - projection.x_min) / (projection.x_max - projection.x_min)
    fy = (y - projection.y_min) / (projection.y_max - projection.y_min)
    return PixelPoint(
        x=bbox.left + fx * (bbox.right - bbox.left),
        y=bbox.bottom - fy * (bbox.bottom - bbox.top),
    )


def pixel_to_lonlat(metadata: PreviewMetadata, x: float, y: float) -> tuple[float, float]:
    """Convert a pixel in the rendered axes to WGS84 longitude and latitude."""

    projected = pixel_to_projected(metadata, x, y)
    return projected_to_lonlat_for(metadata.projection, projected.x, projected.y)


def lonlat_to_pixel(metadata: PreviewMetadata, longitude: float, latitude: float) -> PixelPoint:
    """Convert WGS84 longitude and latitude to a pixel in the rendered axes."""

    x, y = lonlat_to_projected_for(metadata.projection, longitude, latitude)
    return projected_to_pixel(metadata, x, y)


def lonlat_in_bounds(bounds: MapBounds, longitude: float, latitude: float) -> bool:
    """Inclusive bounds check with a small floating-point tolerance at edges."""

    if not _finite(longitude, latitude):
        return False
    tolerance = 1e-9
    return (
        bounds.west - tolerance <= longitude <= bounds.east + tolerance
        and bounds.south - tolerance <= latitude <= bounds.north + tolerance
    )
