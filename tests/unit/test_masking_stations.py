from __future__ import annotations

import numpy as np
import pytest
from shapely.geometry import Polygon
from tests.helpers import make_grid_model, make_station_set

from seiscanvas.core.errors import MaskError
from seiscanvas.core.masking import apply_mask, compute_display_mask
from seiscanvas.core.stations import station_convex_hull, unique_station_coordinates


def test_station_hull_requires_three_unique_noncollinear_points() -> None:
    two = make_station_set([(0.0, 0.0), (1.0, 0.0)])
    with pytest.raises(MaskError, match="fewer than three"):
        station_convex_hull(two)
    line = make_station_set([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)])
    with pytest.raises(MaskError, match="collinear"):
        station_convex_hull(line)
    duplicated = make_station_set([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (0.0, 0.0)])
    lon, lat = unique_station_coordinates(duplicated)
    assert lon.size == 3 and lat.size == 3
    hull = station_convex_hull(duplicated)
    assert isinstance(hull, Polygon)
    assert hull.area > 0
    assert hull.equals(Polygon([(0, 0), (1, 0), (0, 1)]))


def test_station_hull_is_aligned_to_the_model_longitude_branch() -> None:
    stations = make_station_set([(179.0, -41.0), (-179.0, -41.0), (179.0, -39.0)])
    hull = station_convex_hull(stations, (169.0, 181.0))
    assert hull.bounds[2] >= 179.0
    from shapely.geometry import Point

    assert hull.covers(Point(180.0, -40.0))
    assert hull.bounds[0] == pytest.approx(179.0)
    assert hull.bounds[2] == pytest.approx(181.0)


def test_display_mask_auto_precedence_and_intersection_with_native_validity() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    values = np.arange(6.0).reshape(2, 3)
    native = np.ones((2, 3), dtype=bool)
    native[0, 0] = False
    model = make_grid_model(lon, lat, values, valid_mask=native)
    stations = make_station_set([(1.0, 0.0), (2.0, 0.0), (1.0, 1.0)])

    native_result = compute_display_mask(model, "vs", "auto", stations=stations)
    assert native_result.method_used == "valid_mask"
    assert native_result.reason == "native_valid_mask_present"
    assert not bool(native_result.mask.values[0, 0])
    assert bool(native_result.mask.values[1, 2])

    no_mask_model = make_grid_model(lon, lat, values)
    station_result = compute_display_mask(no_mask_model, "vs", "auto", stations=stations)
    assert station_result.method_used == "station_hull"
    assert station_result.station_layer == "stations"
    # (0, 0) is outside the hull triangle; (1, 0) and (1, 1) are on/inside.
    assert not bool(station_result.mask.values[0, 0])
    assert bool(station_result.mask.values[0, 1])
    assert bool(station_result.mask.values[1, 1])
    assert station_result.mask.dims == ("latitude", "longitude")

    full_result = compute_display_mask(no_mask_model, "vs", "full", stations=stations)
    assert full_result.method_used == "full"
    assert bool(full_result.mask.values[0, 0])


def test_display_mask_always_intersects_native_validity_for_station_and_polygon() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    values = np.arange(6.0).reshape(2, 3)
    native = np.ones((2, 3), dtype=bool)
    native[1, 1] = False
    model = make_grid_model(lon, lat, values, valid_mask=native)
    stations = make_station_set([(0.0, 0.0), (2.0, 0.0), (0.0, 1.0)])
    result = compute_display_mask(model, "vs", "station_hull", stations=stations)
    assert result.method_used == "station_hull"
    assert not bool(result.mask.values[1, 1])
    assert bool(result.mask.values[0, 1])
    polygon = Polygon([(0.0, 0.0), (2.0, 0.0), (0.0, 1.0)])
    polygon_result = compute_display_mask(model, "vs", "polygon", polygon=polygon)
    assert polygon_result.method_used == "polygon"
    assert not bool(polygon_result.mask.values[1, 1])
    assert bool(polygon_result.mask.values[0, 1])


def test_display_mask_explicit_methods_that_lack_inputs_error_without_fallback() -> None:
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    model = make_grid_model(lon, lat, np.ones((2, 2)))
    with pytest.raises(MaskError, match="station_hull"):
        compute_display_mask(model, "vs", "station_hull")
    with pytest.raises(MaskError, match="valid_mask"):
        compute_display_mask(model, "vs", "valid_mask")
    with pytest.raises(MaskError, match="polygon"):
        compute_display_mask(model, "vs", "polygon")


def test_display_mask_broadcasts_a_horizontal_station_mask_over_depth() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    depth = np.array([0.0, 10.0])
    values = np.ones((2, 2, 3))
    model = make_grid_model(lon, lat, values, depths=depth)
    stations = make_station_set([(1.0, 0.0), (2.0, 0.0), (1.0, 1.0)])
    result = compute_display_mask(model, "vs", "station_hull", stations=stations)
    assert result.mask.dims == ("depth", "latitude", "longitude")
    assert not bool(result.mask.values[0, 0, 0])
    assert bool(result.mask.values[1, 0, 1])
    assert bool(result.mask.values[1, 1, 1])
    masked = apply_mask(model.field("vs"), result.mask)
    assert np.isnan(masked.values[0, 0, 0])
    assert np.isfinite(masked.values[1, 0, 1])
