"""Coordinate queries for a rendered preview (Stage 0 has no physical values)."""

from __future__ import annotations

from seiscanvas.render.geometry import (
    lonlat_in_bounds,
    pixel_in_axes,
    pixel_to_projected,
)
from seiscanvas.render.geometry import lonlat_to_pixel as geometry_lonlat_to_pixel
from seiscanvas.render.projection import (
    ProjectionError,
    lonlat_to_projected_for,
    projected_to_lonlat_for,
)
from seiscanvas.server.schemas import (
    LonLatInputEcho,
    LonLatQuery,
    PixelInputEcho,
    PixelPointModel,
    PixelQuery,
    ProjectedPointModel,
    QueryRequest,
    QueryResponse,
    QueryResult,
)
from seiscanvas.server.state import RenderRecord


def _aligned_longitude(longitude: float, bounds) -> float:
    """Map an equivalent ±360° longitude into the map's consistent branch.

    A map may deliberately use a branch such as [169, 181] across the
    dateline.  WGS84 longitude -179.5 is the same meridian as 180.5 and must
    query the same map position, not be reported as outside.  The submitted
    value is retained in ``input``; only the canonical in-map longitude is
    returned in the result.
    """

    tolerance = 1e-9
    west = float(bounds.west)
    east = float(bounds.east)
    if west - tolerance <= longitude <= east + tolerance:
        return longitude
    if east - west >= 360.0 - tolerance:
        return longitude
    center = 0.5 * (west + east)
    shift = round((center - longitude) / 360.0)
    for candidate_shift in (shift - 1, shift, shift + 1):
        candidate = longitude + 360.0 * candidate_shift
        if west - tolerance <= candidate <= east + tolerance:
            return candidate
    return longitude


def _pixel_result(record: RenderRecord, query: PixelQuery) -> QueryResult:
    metadata = record.metadata
    echo = PixelInputEcho(x=query.x, y=query.y)
    if not pixel_in_axes(metadata, query.x, query.y):
        return QueryResult(
            kind="pixel",
            input=echo,
            in_map=False,
            pixel=PixelPointModel(x=query.x, y=query.y),
            longitude=None,
            latitude=None,
            projected=None,
        )
    projected = pixel_to_projected(metadata, query.x, query.y)
    try:
        longitude, latitude = projected_to_lonlat_for(metadata.projection, projected.x, projected.y)
    except ProjectionError:
        return QueryResult(
            kind="pixel",
            input=echo,
            in_map=False,
            pixel=PixelPointModel(x=query.x, y=query.y),
            longitude=None,
            latitude=None,
            projected=None,
        )
    return QueryResult(
        kind="pixel",
        input=echo,
        in_map=True,
        pixel=PixelPointModel(x=query.x, y=query.y),
        longitude=longitude,
        latitude=latitude,
        projected=ProjectedPointModel(x=projected.x, y=projected.y),
    )


def _lonlat_result(record: RenderRecord, query: LonLatQuery) -> QueryResult:
    metadata = record.metadata
    echo = LonLatInputEcho(longitude=query.longitude, latitude=query.latitude)
    longitude = _aligned_longitude(query.longitude, metadata.map_bounds)
    if not lonlat_in_bounds(metadata.map_bounds, longitude, query.latitude):
        return QueryResult(
            kind="lonlat",
            input=echo,
            in_map=False,
            pixel=None,
            longitude=query.longitude,
            latitude=query.latitude,
            projected=None,
        )
    try:
        x, y = lonlat_to_projected_for(metadata.projection, longitude, query.latitude)
        pixel = geometry_lonlat_to_pixel(metadata, longitude, query.latitude)
    except ProjectionError:
        return QueryResult(
            kind="lonlat",
            input=echo,
            in_map=False,
            pixel=None,
            longitude=query.longitude,
            latitude=query.latitude,
            projected=None,
        )
    return QueryResult(
        kind="lonlat",
        input=echo,
        in_map=True,
        pixel=PixelPointModel(x=pixel.x, y=pixel.y),
        longitude=longitude,
        latitude=query.latitude,
        projected=ProjectedPointModel(x=x, y=y),
    )


def answer_query(record: RenderRecord, request: QueryRequest) -> QueryResponse:
    results = [
        _pixel_result(record, point) if isinstance(point, PixelQuery) else _lonlat_result(record, point)
        for point in request.points
    ]
    return QueryResponse(render_id=record.render_id, revision=record.revision, results=results)
