from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.integrate import quad
from tests.helpers import make_grid_model

from seiscanvas.core.errors import SectionError
from seiscanvas.core.sections import geodesic_samples, vertical_section


def _wgs84_meridian_arc_km(lat0: float, lat1: float) -> float:
    """Independent 1-D numerical quadrature of the WGS84 meridian radius."""

    a = 6378137.0
    f = 1.0 / 298.257223563
    e2 = f * (2.0 - f)

    def meridian_radius(phi: float) -> float:
        return a * (1.0 - e2) / (1.0 - e2 * math.sin(phi) ** 2) ** 1.5

    value, _error = quad(
        meridian_radius,
        math.radians(lat0),
        math.radians(lat1),
        epsabs=1e-10,
        epsrel=1e-13,
        limit=200,
    )
    return value / 1000.0


@pytest.fixture()
def depth_model():
    lon = np.array([110.0, 111.0, 112.0, 113.0, 114.0, 115.0])
    lat = np.array([30.0, 31.0, 32.0, 33.0, 34.0, 35.0, 36.0])
    depth = np.array([0.0, 10.0, 20.0])
    values = (
        5.0
        + 0.01 * depth[:, np.newaxis, np.newaxis]
        + 0.1 * lon[np.newaxis, np.newaxis, :]
        + 0.05 * lat[np.newaxis, :, np.newaxis]
    )
    return make_grid_model(lon, lat, values, depths=depth), depth, lon, lat


def test_meridian_geodesic_distance_matches_independent_wgs84_quadrature() -> None:
    profile = geodesic_samples((0.0, 0.0), (0.0, 1.0), samples=2)
    expected = _wgs84_meridian_arc_km(0.0, 1.0)
    assert profile.total_km == pytest.approx(expected, abs=1e-6)
    assert profile.distance_km[0] == 0.0
    assert profile.distance_km[-1] == pytest.approx(expected)
    assert profile.longitude[0] == pytest.approx(0.0, abs=1e-12)
    assert profile.latitude[0] == pytest.approx(0.0, abs=1e-12)
    assert profile.latitude[-1] == pytest.approx(1.0, abs=1e-9)


def test_geodesic_is_equidistant_and_direction_matters() -> None:
    forward = geodesic_samples((110.0, 33.0), (115.0, 36.0), samples=21)
    reverse = geodesic_samples((115.0, 36.0), (110.0, 33.0), samples=21)
    assert forward.total_km == pytest.approx(reverse.total_km, abs=1e-9)
    np.testing.assert_allclose(np.diff(forward.distance_km), forward.total_km / 20, rtol=1e-12)
    assert forward.longitude[0] == pytest.approx(110.0)
    assert forward.longitude[-1] == pytest.approx(115.0)
    # The reverse path traverses the same geometric line in the opposite order.
    np.testing.assert_allclose(reverse.longitude[::-1], forward.longitude, atol=1e-9)
    np.testing.assert_allclose(reverse.latitude[::-1], forward.latitude, atol=1e-9)
    assert forward.total_km > 500.0


def test_geodesic_dateline_crossing_stays_on_the_supplied_longitude_branch() -> None:
    profile = geodesic_samples(
        (179.0, -40.0), (181.0, -40.0), samples=9, longitude_interval=(175.0, 185.0)
    )
    assert profile.distance_km[-1] == pytest.approx(
        geodesic_samples((179.0, -40.0), (181.0, -40.0), samples=2).total_km, abs=1e-9
    )
    assert np.all(np.diff(profile.longitude) > 0)
    assert np.all((profile.longitude >= 179.0) & (profile.longitude <= 181.0))
    assert profile.longitude[0] == 179.0 and profile.longitude[-1] == 181.0
    # 2° of longitude at 40°S is much shorter than 2° at the equator.
    equator = geodesic_samples((179.0, 0.0), (181.0, 0.0), samples=2).total_km
    assert profile.total_km < equator * 0.8


def test_vertical_section_matches_analytic_linear_field_and_geodesic_coordinates(
    depth_model,
) -> None:
    model, depth, _lon, _lat = depth_model
    section = vertical_section(
        model,
        "vs",
        (111.0, 31.0),
        (113.0, 34.0),
        samples=31,
    )
    assert section.values.shape == (3, 31)
    assert section.depths_km.tolist() == [0.0, 10.0, 20.0]
    assert section.total_km == pytest.approx(
        geodesic_samples((111.0, 31.0), (113.0, 34.0), samples=2).total_km, abs=1e-9
    )
    expected = (
        5.0
        + 0.01 * section.depths_km[:, np.newaxis]
        + 0.1 * section.longitude[np.newaxis, :]
        + 0.05 * section.latitude[np.newaxis, :]
    )
    np.testing.assert_allclose(section.values, expected, atol=1e-9)
    assert np.all(np.diff(section.distance_km) > 0)
    data = section.to_dataarray()
    assert data.dims == ("depth", "distance_km")
    assert data.attrs["sampling"] == "geodesic_equidistant"
    assert data.attrs["variable"] == "vs"
    np.testing.assert_allclose(data.values, section.values)
    np.testing.assert_allclose(data["longitude"].values, section.longitude)


def test_vertical_section_reverses_with_endpoint_order_and_filters_depth_range(
    depth_model,
) -> None:
    model, _depth, _lon, _lat = depth_model
    forward = vertical_section(model, "vs", (111.0, 31.0), (113.0, 34.0), samples=21)
    reverse = vertical_section(model, "vs", (113.0, 34.0), (111.0, 31.0), samples=21)
    np.testing.assert_allclose(reverse.values[:, ::-1], forward.values, atol=1e-9)
    np.testing.assert_allclose(reverse.values, forward.values[:, ::-1], atol=1e-9)
    clipped = vertical_section(
        model,
        "vs",
        (111.0, 31.0),
        (113.0, 34.0),
        depth_range=(5.0, 15.0),
        samples=11,
    )
    assert clipped.depths_km.tolist() == [10.0]
    assert clipped.values.shape == (1, 11)
    with pytest.raises(SectionError, match="no native depth"):
        vertical_section(
            model,
            "vs",
            (111.0, 31.0),
            (113.0, 34.0),
            depth_range=(11.0, 19.0),
        )


def test_vertical_section_is_nan_outside_model_domain_and_rejects_bad_models() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0, 2.0])
    depth = np.array([0.0, 10.0])
    values = np.broadcast_to(4.0 + 0.01 * depth[:, None, None], (2, 3, 3)).copy()
    model = make_grid_model(lon, lat, values, depths=depth)
    outside = vertical_section(model, "vs", (-1.0, 0.5), (0.5, 0.5), samples=5)
    assert np.isnan(outside.values[:, 0]).all()
    assert np.isfinite(outside.values[:, -1]).all()

    period_model = make_grid_model(
        lon, lat, np.ones((2, 3, 3)) * 3.0, periods=np.array([10.0, 20.0])
    )
    with pytest.raises(SectionError, match="depth"):
        vertical_section(period_model, "vs", (0.0, 0.0), (1.0, 1.0))
    plane2d = make_grid_model(lon, lat, np.ones((3, 3)))
    with pytest.raises(SectionError, match="depth"):
        vertical_section(plane2d, "vs", (0.0, 0.0), (1.0, 1.0))
    with pytest.raises(SectionError, match="different"):
        vertical_section(model, "vs", (0.5, 0.5), (0.5, 0.5))
    with pytest.raises(SectionError, match="unknown model variable"):
        vertical_section(model, "nope", (0.0, 0.0), (1.0, 1.0))
    with pytest.raises(SectionError, match="at least two"):
        geodesic_samples((0.0, 0.0), (1.0, 1.0), samples=1)
