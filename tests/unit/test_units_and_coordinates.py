from __future__ import annotations

import math

import numpy as np
import pytest
from shapely.geometry import box

from seiscanvas.core.coordinates import (
    EARTH_RADIUS_M,
    align_interval_to_interval,
    align_longitude_to_interval,
    align_longitudes_to_interval,
    geographic_polygon_to_equal_area,
    latlon_to_equal_area,
    spherical_rectangle_area,
    unwrap_longitudes,
)
from seiscanvas.core.errors import TopologyError, UnitError
from seiscanvas.core.units import (
    classify_unit,
    convert_angle,
    convert_depth,
    convert_period,
    convert_variable_values,
    unit_category,
)


def test_depth_units_convert_to_internal_km() -> None:
    converted, info = convert_depth([1000.0, 2500.0], "m")
    np.testing.assert_allclose(converted, [1.0, 2.5])
    assert info.canonical == "km" and info.factor == 0.001
    converted, info = convert_depth([1.0, 2.0], "km")
    np.testing.assert_allclose(converted, [1.0, 2.0])
    assert info.conversion.startswith("depth: km")


def test_period_units_and_explicit_frequency_conversion() -> None:
    converted, _ = convert_period([1000.0], "ms")
    np.testing.assert_allclose(converted, [1.0])
    converted, _ = convert_period([2.0], "min")
    np.testing.assert_allclose(converted, [120.0])
    converted, info = convert_period([2.0, 4.0], "Hz")
    np.testing.assert_allclose(converted, [0.5, 0.25])
    assert info.category == "frequency"


def test_velocity_and_relative_unit_conversion() -> None:
    converted, info = convert_variable_values([1.0, 2.0], "m/s", "absolute")
    np.testing.assert_allclose(converted, [0.001, 0.002])
    assert info.canonical == "km/s"
    converted, info = convert_variable_values([2.5], "cm/s", "absolute")
    np.testing.assert_allclose(converted, [2.5e-5])
    converted, info = convert_variable_values([0.01], "fraction", "relative")
    np.testing.assert_allclose(converted, [1.0])
    assert info.canonical == "%"
    converted, info = convert_angle([math.pi], "rad")
    np.testing.assert_allclose(converted, [180.0])


def test_unknown_units_are_preserved_but_not_silently_converted() -> None:
    converted, info = convert_variable_values([7.0], "widgets", "absolute")
    np.testing.assert_allclose(converted, [7.0])
    assert info.canonical == "widgets" and info.category is None
    assert classify_unit("widgets") is None
    assert unit_category("km/s") == "velocity"


def test_incompatible_or_unknown_units_raise_explicit_errors() -> None:
    with pytest.raises(UnitError):
        convert_depth([1.0], "s")
    with pytest.raises(UnitError):
        convert_depth([1.0], "furlong")
    with pytest.raises(UnitError):
        convert_variable_values([1.0], "km/s", "relative")
    with pytest.raises(UnitError):
        convert_variable_values([1.0], "%", "absolute")
    with pytest.raises(UnitError):
        convert_variable_values([1.0], "widgets", "relative")
    with pytest.raises(UnitError):
        convert_period([1.0], "kg")


def test_unwrap_longitudes_keeps_dateline_arc_continuous() -> None:
    values, branch = unwrap_longitudes([170.0, 175.0, -179.0, -175.0])
    np.testing.assert_allclose(values, [170.0, 175.0, 181.0, 185.0])
    assert branch == (170.0, 185.0)
    values, branch = unwrap_longitudes([-179.0, 179.0])
    np.testing.assert_allclose(sorted(values), [179.0, 181.0])
    assert branch == (179.0, 181.0)
    # A compact western-hemisphere dataset stays in its natural branch.
    values, branch = unwrap_longitudes([-120.0, -115.0, -110.0])
    np.testing.assert_allclose(values, [-120.0, -115.0, -110.0])
    assert branch == (-120.0, -110.0)
    values, branch = unwrap_longitudes([-190.0, -180.0, -170.0])
    np.testing.assert_allclose(values, [-190.0, -180.0, -170.0])
    assert branch == (-190.0, -170.0)


def test_unwrap_longitudes_rejects_equivalent_duplicate_longitudes() -> None:
    with pytest.raises(TopologyError, match="duplicates"):
        unwrap_longitudes([0.0, 360.0])
    with pytest.raises(TopologyError, match="duplicates"):
        unwrap_longitudes([180.0, -180.0])
    with pytest.raises(TopologyError, match="finite"):
        unwrap_longitudes([1.0, np.nan])


def test_longitude_queries_are_aligned_to_the_model_branch_not_modulo_sorted() -> None:
    assert align_longitude_to_interval(-179.0, (169.0, 181.0)) == pytest.approx(181.0)
    assert align_longitude_to_interval(181.0, (169.0, 181.0)) == pytest.approx(181.0)
    assert align_longitude_to_interval(180.0, (169.0, 181.0)) == pytest.approx(180.0)
    aligned = align_longitudes_to_interval([-179.0, 175.0, -175.0], (170.0, 185.0))
    np.testing.assert_allclose(aligned, [181.0, 175.0, 185.0])
    assert align_interval_to_interval((-179.0, -175.0), (169.0, 181.0)) == (181.0, 185.0)
    assert align_interval_to_interval((170.0, 180.0), (169.0, 181.0)) == (170.0, 180.0)
    assert align_interval_to_interval((240.0, 250.0), (-120.0, -110.0)) == (-120.0, -110.0)


def test_vectorized_longitude_alignment_matches_scalar_truth_for_random_inputs() -> None:
    rng = np.random.default_rng(20261218)
    values = rng.uniform(-900.0, 900.0, 1000)
    for interval in ((169.0, 181.0), (107.0, 117.0), (0.0, 360.0), (-180.0, 180.0)):
        vectorized = align_longitudes_to_interval(values, interval)
        scalar = np.array([align_longitude_to_interval(float(v), interval) for v in values])
        np.testing.assert_array_equal(vectorized, scalar)


def test_equal_area_rectangle_matches_analytic_sphere_truth_and_numerical_quadrature() -> None:
    west, east, south, north = 107.0, 117.0, 30.0, 40.0
    expected = spherical_rectangle_area(west, east, south, north)
    x0, y0 = latlon_to_equal_area(west, south)
    x1, y1 = latlon_to_equal_area(east, north)
    assert box(float(x0), float(y0), float(x1), float(y1)).area == pytest.approx(
        expected, rel=1e-14
    )
    # Independent midpoint quadrature of R² cos(lat) dlon dlat.
    n = 2000
    lat_step = math.radians(north - south) / n
    integral = 0.0
    for i in range(n):
        lat = math.radians(south) + (i + 0.5) * lat_step
        integral += math.cos(lat) * lat_step * (math.radians(east - west))
    assert expected == pytest.approx(EARTH_RADIUS_M**2 * integral, rel=1e-8)


def test_densified_geographic_polygon_area_approaches_spherical_polygon_area() -> None:
    # A lon/lat triangle has a curved image in the equal-area plane; densify
    # before transforming. Compare against the exact line integral of
    # 1/2 ∮ (x dy - y dx) in the equal-area plane along straight lon/lat edges.
    from shapely.geometry import Polygon

    polygon_lonlat = Polygon([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)])
    mapped = geographic_polygon_to_equal_area(polygon_lonlat, max_segment_deg=0.01)

    def segment_integral(lon0, lat0, lon1, lat1):
        lam0, phi0 = math.radians(lon0), math.radians(lat0)
        lam1, phi1 = math.radians(lon1), math.radians(lat1)
        dlam, dphi = lam1 - lam0, phi1 - phi0
        if abs(dphi) > 1e-15:
            xdy = lam0 * (math.sin(phi1) - math.sin(phi0)) + (dlam / dphi) * (
                (phi1 - phi0) * math.sin(phi1) + math.cos(phi1) - math.cos(phi0)
            )
            ydx = (dlam / dphi) * (math.cos(phi0) - math.cos(phi1))
        else:
            xdy = lam0 * (math.sin(phi1) - math.sin(phi0))
            ydx = dlam * math.sin(phi0)
        return xdy - ydx

    vertices = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
    closed = vertices + [vertices[0]]
    exact = (
        0.5
        * abs(
            sum(
                segment_integral(*left, *right)
                for left, right in zip(closed, closed[1:], strict=False)
            )
        )
        * EARTH_RADIUS_M**2
    )
    assert mapped.area == pytest.approx(exact, rel=2e-6)
    refined = geographic_polygon_to_equal_area(polygon_lonlat, max_segment_deg=0.002)
    assert refined.area == pytest.approx(mapped.area, rel=5e-5)
    assert refined.area == pytest.approx(exact, rel=2e-7)
    assert mapped.area > 0
