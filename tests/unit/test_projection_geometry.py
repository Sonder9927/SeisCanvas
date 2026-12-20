from __future__ import annotations

import math

import pytest

from seiscanvas.project.config import default_project_config
from seiscanvas.project.schema import MapSettings
from seiscanvas.render.geometry import (
    lonlat_in_bounds,
    lonlat_to_pixel,
    pixel_in_axes,
    pixel_to_lonlat,
    pixel_to_projected,
    projected_to_pixel,
)
from seiscanvas.render.preview import PREVIEW_DPI, render_preview

WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563
WGS84_E = math.sqrt(WGS84_F * (2 - WGS84_F))


def independent_mercator_x(longitude: float) -> float:
    """WGS84 ellipsoidal Mercator easting from an independent formula."""

    return WGS84_A * math.radians(longitude)


def independent_mercator_y(latitude: float) -> float:
    """WGS84 ellipsoidal Mercator northing from an independent formula."""

    phi = math.radians(latitude)
    return WGS84_A * math.log(
        math.tan(math.pi / 4 + phi / 2)
        * ((1 - WGS84_E * math.sin(phi)) / (1 + WGS84_E * math.sin(phi)))
        ** (WGS84_E / 2)
    )


def independent_inverse_latitude(y: float) -> float:
    """Inverse WGS84 Mercator latitude by fixed-point iteration (not pyproj)."""

    t = math.exp(-y / WGS84_A)
    phi = math.pi / 2 - 2 * math.atan(t)
    for _ in range(30):
        next_phi = math.pi / 2 - 2 * math.atan(
            t * ((1 - WGS84_E * math.sin(phi)) / (1 + WGS84_E * math.sin(phi)))
            ** (WGS84_E / 2)
        )
        if abs(next_phi - phi) < 1e-15:
            phi = next_phi
            break
        phi = next_phi
    return math.degrees(phi)


@pytest.fixture(scope="module")
def rendered():
    return render_preview(default_project_config())


@pytest.fixture(scope="module")
def metadata(rendered):
    return rendered.metadata


def test_default_metadata_states_the_design_region_and_crs(metadata) -> None:
    bounds = metadata.map_bounds
    assert (bounds.west, bounds.east, bounds.south, bounds.north) == (107.0, 117.0, 30.0, 40.0)
    assert metadata.valid_map_bounds == bounds
    assert metadata.projection.name == "mercator"
    assert metadata.projection.crs == "EPSG:3395"
    assert "+over" in metadata.projection.definition
    assert metadata.image.pixel_origin == "top-left"
    assert metadata.image.dpi == PREVIEW_DPI
    assert metadata.basemap.status == "coordinate_frame_only"
    assert metadata.basemap.reason == "no_local_resource"


def test_projected_extent_matches_independent_wgs84_mercator_truth(metadata) -> None:
    projection = metadata.projection
    assert projection.x_min == pytest.approx(independent_mercator_x(107.0), abs=1e-6)
    assert projection.x_max == pytest.approx(independent_mercator_x(117.0), abs=1e-6)
    assert projection.y_min == pytest.approx(independent_mercator_y(30.0), abs=1e-6)
    assert projection.y_max == pytest.approx(independent_mercator_y(40.0), abs=1e-6)

    # The Map panel's centre is the geographic centre of the bounds (112, 35);
    # this is a statement about the region, not about the projected midpoint.
    assert (107 + 117) / 2 == 112
    assert (30 + 40) / 2 == 35
    assert independent_mercator_x(112.0) == pytest.approx(
        (projection.x_min + projection.x_max) / 2, abs=1e-6
    )
    assert independent_mercator_y(35.0) < (projection.y_min + projection.y_max) / 2


def test_axes_bbox_is_inside_the_original_png_and_has_true_projected_aspect(rendered) -> None:
    metadata = rendered.metadata
    image = metadata.image
    bbox = metadata.axes_bbox_px
    assert rendered.png.startswith(b"\x89PNG\r\n\x1a\n")
    assert int.from_bytes(rendered.png[16:20], "big") == image.width_px
    assert int.from_bytes(rendered.png[20:24], "big") == image.height_px
    assert 0 < bbox.left < bbox.right < image.width_px
    assert 0 < bbox.top < bbox.bottom < image.height_px

    pixel_aspect = (bbox.right - bbox.left) / (bbox.bottom - bbox.top)
    projection = metadata.projection
    data_aspect = (projection.x_max - projection.x_min) / (projection.y_max - projection.y_min)
    assert pixel_aspect == pytest.approx(data_aspect, rel=1e-10)
    assert (image.width_px, image.height_px) == (1063, 1241)


def test_pixel_corners_match_the_map_bounds_and_north_is_up(metadata) -> None:
    bbox = metadata.axes_bbox_px
    corners = {
        "north-west": ((bbox.left, bbox.top), (107.0, 40.0)),
        "north-east": ((bbox.right, bbox.top), (117.0, 40.0)),
        "south-west": ((bbox.left, bbox.bottom), (107.0, 30.0)),
        "south-east": ((bbox.right, bbox.bottom), (117.0, 30.0)),
    }
    for (pixel, expected) in corners.values():
        lon, lat = pixel_to_lonlat(metadata, *pixel)
        assert lon == pytest.approx(expected[0], abs=1e-9)
        assert lat == pytest.approx(expected[1], abs=1e-9)

    _, top_lat = pixel_to_lonlat(metadata, bbox.left + 1, bbox.top)
    _, bottom_lat = pixel_to_lonlat(metadata, bbox.left + 1, bbox.bottom)
    assert top_lat > bottom_lat
    assert top_lat == pytest.approx(40.0, abs=1e-3)
    assert bottom_lat == pytest.approx(30.0, abs=1e-3)
    west_lon, _ = pixel_to_lonlat(metadata, bbox.left, bbox.top + 1)
    east_lon, _ = pixel_to_lonlat(metadata, bbox.right, bbox.top + 1)
    assert west_lon < east_lon


def test_geographic_centre_maps_to_its_projected_pixel_not_the_bitmap_centre(metadata) -> None:
    bbox = metadata.axes_bbox_px
    projection = metadata.projection
    pixel = lonlat_to_pixel(metadata, 112.0, 35.0)
    expected_x = bbox.left + (independent_mercator_x(112.0) - projection.x_min) / (
        projection.x_max - projection.x_min
    ) * (bbox.right - bbox.left)
    expected_y = bbox.bottom - (independent_mercator_y(35.0) - projection.y_min) / (
        projection.y_max - projection.y_min
    ) * (bbox.bottom - bbox.top)
    assert pixel.x == pytest.approx(expected_x, abs=1e-9)
    assert pixel.y == pytest.approx(expected_y, abs=1e-9)
    assert pixel.x == pytest.approx((bbox.left + bbox.right) / 2, abs=1e-9)
    assert pixel.y > (bbox.top + bbox.bottom) / 2

    centre_pixel = (
        (bbox.left + bbox.right) / 2,
        (bbox.top + bbox.bottom) / 2,
    )
    centre_lon, centre_lat = pixel_to_lonlat(metadata, *centre_pixel)
    expected_centre_lat = independent_inverse_latitude(
        (projection.y_min + projection.y_max) / 2
    )
    assert centre_lon == pytest.approx(112.0, abs=1e-9)
    assert centre_lat == pytest.approx(expected_centre_lat, abs=1e-9)
    # Mercator is non-linear in latitude: a projected midpoint is ~35.155 N,
    # not 35 N. Treating it as 35 N would be a projection error.
    assert centre_lat - 35.0 > 0.1
    assert pixel_to_lonlat(metadata, pixel.x, pixel.y) == pytest.approx((112.0, 35.0), abs=1e-9)


def test_pixel_and_geographic_round_trip_over_the_axes_grid(metadata) -> None:
    bbox = metadata.axes_bbox_px
    for fx in (0.0, 0.13, 0.5, 0.77, 1.0):
        for fy in (0.0, 0.21, 0.5, 0.78, 1.0):
            x = bbox.left + fx * (bbox.right - bbox.left)
            y = bbox.top + fy * (bbox.bottom - bbox.top)
            longitude, latitude = pixel_to_lonlat(metadata, x, y)
            back = lonlat_to_pixel(metadata, longitude, latitude)
            assert back.x == pytest.approx(x, abs=1e-8)
            assert back.y == pytest.approx(y, abs=1e-8)
            projected = pixel_to_projected(metadata, x, y)
            assert projected_to_pixel(metadata, projected.x, projected.y).x == pytest.approx(
                x, abs=1e-8
            )


def test_validity_checks_include_axes_edges_and_exclude_outside(metadata) -> None:
    bbox = metadata.axes_bbox_px
    assert pixel_in_axes(metadata, bbox.left, bbox.top)
    assert pixel_in_axes(metadata, bbox.right, bbox.bottom)
    assert not pixel_in_axes(metadata, bbox.left - 1e-6, bbox.top)
    assert not pixel_in_axes(metadata, bbox.right + 1e-6, bbox.bottom)
    assert not pixel_in_axes(metadata, float("nan"), 1.0)
    bounds = metadata.map_bounds
    assert lonlat_in_bounds(bounds, 107.0, 30.0)
    assert lonlat_in_bounds(bounds, 117.0, 40.0)
    assert not lonlat_in_bounds(bounds, bounds.east + 1e-6, 35.0)
    assert not lonlat_in_bounds(bounds, 35.0, bounds.south - 1e-6)


def test_dateline_adjacent_region_is_projected_on_one_consistent_branch() -> None:
    config = default_project_config()
    region = (169.0, 181.0, -44.0, -33.0)
    dateline = config.model_copy(update={"map": MapSettings(region=region)})
    metadata = render_preview(dateline).metadata
    projection = metadata.projection
    assert projection.x_min > 0, "181E must stay east-positive (not wrap to -179)"
    assert projection.x_max - projection.x_min == pytest.approx(
        independent_mercator_x(181.0) - independent_mercator_x(169.0), abs=1e-5
    )
    assert all(169.0 <= value <= 181.0 for value in metadata.graticule.longitude_deg)
    assert list(metadata.graticule.longitude_deg) == sorted(metadata.graticule.longitude_deg)

    bbox = metadata.axes_bbox_px
    west, north = pixel_to_lonlat(metadata, bbox.left, bbox.top)
    east, south = pixel_to_lonlat(metadata, bbox.right, bbox.bottom)
    assert west == pytest.approx(169.0, abs=1e-9)
    assert north == pytest.approx(-33.0, abs=1e-9)
    assert east == pytest.approx(181.0, abs=1e-9)
    assert south == pytest.approx(-44.0, abs=1e-9)
    assert east > 180.0
