from __future__ import annotations

import math

import numpy as np
import pytest
from shapely.geometry import MultiPoint, Polygon, box
from tests.helpers import make_grid_model, make_scatter_model, make_station_set

from seiscanvas.core.coordinates import latlon_to_equal_area
from seiscanvas.core.errors import ReferenceError
from seiscanvas.core.reference import (
    ReferenceProfile,
    ReferenceSpec,
    absolute_to_relative,
    compute_reference,
    relative_to_absolute,
)

W = 6_371_008.8


def _rect_area(west: float, east: float, south: float, north: float) -> float:
    if not (west < east and south < north):
        return 0.0
    return (
        W**2
        * math.radians(east - west)
        * (math.sin(math.radians(north)) - math.sin(math.radians(south)))
    )


def _edges(values: np.ndarray) -> np.ndarray:
    return np.concatenate(([values[0]], (values[:-1] + values[1:]) / 2.0, [values[-1]]))


def _analytic_weights(lon, lat, hull_bounds=None):
    lon_edges, lat_edges = _edges(lon), _edges(lat)
    weights = np.zeros((lat.size, lon.size))
    for j in range(lat.size):
        for i in range(lon.size):
            west, east = lon_edges[i], lon_edges[i + 1]
            south, north = lat_edges[j], lat_edges[j + 1]
            if hull_bounds is not None:
                hw, he, hs, hn = hull_bounds
                west, east = max(west, hw), min(east, he)
                south, north = max(south, hs), min(north, hn)
            weights[j, i] = _rect_area(west, east, south, north)
    return weights


@pytest.fixture()
def reference_model():
    lon = np.array([0.0, 1.0, 2.0, 3.0])
    lat = np.array([0.0, 1.0, 2.0, 3.0])
    values = np.array(
        [
            [1.0, 2.0, 4.0, 8.0],
            [3.0, 5.0, 7.0, 11.0],
            [6.0, 9.0, 13.0, 18.0],
            [10.0, 14.0, 19.0, 25.0],
        ]
    )
    return make_grid_model(lon, lat, values)


def _hull_stations():
    return make_station_set(
        [(0.25, 0.25), (2.25, 0.25), (2.25, 2.25), (0.25, 2.25)],
        names=["A", "B", "C", "D"],
    )


def test_constant_field_area_mean_and_total_area_independent_geometry(reference_model) -> None:
    model = reference_model
    constant = 7.25 * np.ones((4, 4))
    const_model = make_grid_model(
        model.dataset["longitude"].values,
        model.dataset["latitude"].values,
        constant,
    )
    profile = compute_reference(const_model, "vs", ReferenceSpec(weighting="area_weighted"))
    assert profile.values == pytest.approx((7.25,), abs=1e-12)
    expected_area = _rect_area(0.0, 3.0, 0.0, 3.0)
    assert profile.areas_m2 == pytest.approx((expected_area,), rel=1e-12)
    assert profile.region_used == "model"

    arithmetic = compute_reference(const_model, "vs", ReferenceSpec(weighting="arithmetic"))
    assert arithmetic.values == pytest.approx((7.25,), abs=1e-12)
    assert arithmetic.areas_m2 is None
    assert arithmetic.integration_algorithm == "valid_node_arithmetic_mean_in_region"


def test_partial_cell_station_hull_weights_match_independent_geometric_baseline(
    reference_model,
) -> None:
    model = reference_model
    stations = _hull_stations()
    spec = ReferenceSpec(region="auto", stations="stations", weighting="area_weighted")
    profile = compute_reference(model, "vs", spec, stations=stations)
    assert profile.region_used == "station_hull"
    assert profile.region_requested == "auto"
    assert profile.region_reason == "auto_station_hull_available"
    assert profile.station_layer == "stations"
    assert profile.station_ids == ("SY.A", "SY.B", "SY.C", "SY.D")
    assert profile.weighting == "area_weighted"
    assert profile.integration_algorithm == "spherical_equal_area_node_cells"

    values = reference_model.dataset["vs"].values
    weights = _analytic_weights(
        model.dataset["longitude"].values,
        model.dataset["latitude"].values,
        hull_bounds=(0.25, 2.25, 0.25, 2.25),
    )
    expected_area = float(weights.sum())
    expected_mean = float(np.sum(weights * values) / expected_area)
    expected_area_truth = _rect_area(0.25, 2.25, 0.25, 2.25)
    assert expected_area == pytest.approx(expected_area_truth, rel=1e-12)
    assert profile.values == pytest.approx((expected_mean,), rel=1e-12)
    assert profile.areas_m2 == pytest.approx((expected_area_truth,), rel=1e-9)

    # Arithmetic weighting uses nodes inside the hull, not clipped cell areas.
    arithmetic = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations", weighting="arithmetic"),
        stations=stations,
    )
    expected_arith = float(np.mean(values[1:3, 1:3]))
    assert arithmetic.values == pytest.approx((expected_arith,), abs=1e-12)
    assert arithmetic.values != pytest.approx((expected_mean,), abs=1e-6)


def test_station_hull_excludes_outside_nodes_even_with_extreme_values(reference_model) -> None:
    model = reference_model
    stations = _hull_stations()
    modified = model.dataset.copy(deep=True)
    values = modified["vs"].values.copy()
    # Node cells at index 3 start at 2.5° (midpoint between 2 and 3), entirely
    # outside the station hull up to 2.25°; those nodes/cells must not enter.
    values[3, :] = 1e9
    values[:, 3] = -1e9
    modified["vs"] = (("latitude", "longitude"), values)
    model_with_outliers = model.with_dataset(modified)
    baseline = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations"),
        stations=stations,
    )
    outlier = compute_reference(
        model_with_outliers,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations"),
        stations=stations,
    )
    assert outlier.values == pytest.approx(baseline.values, abs=1e-12)
    assert outlier.region_used == "station_hull"


def test_auto_priorities_and_reported_fallbacks(reference_model) -> None:
    model = reference_model
    stations = _hull_stations()
    # auto + valid stations -> station hull
    with_stations = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="auto", stations="stations"),
        stations=stations,
    )
    assert with_stations.region_used == "station_hull"
    # A directly supplied station set is a usable "valid station collection"
    # for auto even without repeating its layer id in ReferenceSpec.stations.
    supplied_only = compute_reference(model, "vs", ReferenceSpec(region="auto"), stations=stations)
    assert supplied_only.region_used == "station_hull"
    # auto + no stations + native mask -> valid mask
    mask = np.ones((4, 4), dtype=bool)
    mask[0, 0] = False
    masked_model = make_grid_model(
        model.dataset["longitude"].values,
        model.dataset["latitude"].values,
        model.dataset["vs"].values,
        valid_mask=mask,
        add_native_mask=False,
    )
    masked = compute_reference(masked_model, "vs", ReferenceSpec(region="auto"))
    assert masked.region_used == "valid_mask"
    assert masked.region_reason == "auto_valid_mask"
    # auto + no stations + no mask -> whole valid model domain
    whole = compute_reference(model, "vs", ReferenceSpec(region="auto"))
    assert whole.region_used == "model"
    assert whole.region_reason == "auto_full_valid_domain"
    # auto + invalid (two-point) station set -> explicit fallback recorded
    weak = make_station_set([(0.0, 0.0), (1.0, 1.0)])
    fallback = compute_reference(
        masked_model,
        "vs",
        ReferenceSpec(region="auto", stations="stations"),
        stations=weak,
    )
    assert fallback.region_used == "valid_mask"
    assert fallback.notes and "falling back" in fallback.notes[0]
    assert fallback.station_ids == ()
    # Explicit invalid regions must error, not silently fall back.
    with pytest.raises(ReferenceError):
        compute_reference(
            masked_model,
            "vs",
            ReferenceSpec(region="station_hull", stations="stations"),
            stations=weak,
        )
    with pytest.raises(ReferenceError):
        compute_reference(model, "vs", ReferenceSpec(region="station_hull", stations="stations"))
    with pytest.raises(ReferenceError):
        compute_reference(model, "vs", ReferenceSpec(region="valid_mask"))
    with pytest.raises(ReferenceError):
        compute_reference(model, "vs", ReferenceSpec(region="map_region"))


def test_explicit_map_region_changes_reference_only_when_selected(reference_model) -> None:
    model = reference_model
    automatic = compute_reference(model, "vs", ReferenceSpec(region="auto"))
    automatic_other_map = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="auto"),
        map_region=(0.2, 1.1, 0.3, 1.2),
    )
    assert automatic_other_map.values == pytest.approx(automatic.values, rel=1e-14)
    assert automatic_other_map.region_used == "model"
    explicit_map = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="map_region"),
        map_region=(0.25, 2.25, 0.25, 2.25),
    )
    assert explicit_map.region_used == "map_region"
    weights = _analytic_weights(
        model.dataset["longitude"].values,
        model.dataset["latitude"].values,
        hull_bounds=(0.25, 2.25, 0.25, 2.25),
    )
    expected = float(np.sum(weights * model.dataset["vs"].values) / weights.sum())
    assert explicit_map.values == pytest.approx((expected,), rel=1e-12)


def test_reference_values_differ_by_depth_and_period() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    depths = np.array([0.0, 10.0, 25.0])
    values = np.stack([4.0 + 0.5 * d + 0.1 * lon[np.newaxis, :] for d in depths], axis=0)
    values = np.broadcast_to(values, (3, 2, 3)).copy()
    model = make_grid_model(lon, lat, values, depths=depths)
    profile = compute_reference(model, "vs", ReferenceSpec(region="model"))
    assert profile.levels == (0.0, 10.0, 25.0)
    assert len(np.unique(np.round(profile.values, 9))) == 3
    # Area-weighted mean of (constant + 0.1*lon) is constant + 0.1*mean lon = 0.1*1.
    for depth, value in zip(profile.levels, profile.values, strict=True):
        assert value == pytest.approx(4.0 + 0.5 * depth + 0.1, abs=1e-9)
    periods = np.array([10.0, 20.0])
    pvalues = np.stack([np.full((2, 3), 3.0 + 0.02 * p) for p in periods])
    period_model = make_grid_model(lon, lat, pvalues, periods=periods)
    period_profile = compute_reference(period_model, "vs", ReferenceSpec(region="model"))
    assert period_profile.levels == (10.0, 20.0)
    assert period_profile.values == pytest.approx((3.2, 3.4), abs=1e-12)


def test_explicit_scalar_and_per_level_reference_values(reference_model) -> None:
    scalar = compute_reference(
        reference_model,
        "vs",
        ReferenceSpec(method="explicit", value=5.0),
    )
    assert scalar.levels is None and scalar.values == (5.0,)
    assert scalar.method == "explicit" and scalar.region_used == "explicit"
    assert scalar.value_at() == 5.0
    assert scalar.areas_m2 is None
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    depths = np.array([0.0, 10.0])
    values = np.stack([np.full((2, 2), 4.0), np.full((2, 2), 4.5)])
    model = make_grid_model(lon, lat, values, depths=depths)
    per_level = compute_reference(
        model,
        "vs",
        ReferenceSpec(method="explicit", values=((0.0, 4.0), (10.0, 4.5))),
    )
    assert per_level.levels == (0.0, 10.0)
    assert per_level.values == (4.0, 4.5)
    assert per_level.value_at(10.0) == 4.5
    with pytest.raises(ReferenceError, match="levels"):
        compute_reference(
            model,
            "vs",
            ReferenceSpec(method="explicit", values=((0.0, 4.0), (20.0, 4.5))),
        )
    with pytest.raises(ReferenceError, match="depth/period"):
        compute_reference(
            reference_model,
            "vs",
            ReferenceSpec(method="explicit", values=((0.0, 4.0),)),
        )


def test_reference_is_invariant_to_unrelated_map_region_and_display_settings(
    reference_model,
) -> None:
    model = reference_model
    stations = _hull_stations()
    spec = ReferenceSpec(region="auto", stations="stations")
    first = compute_reference(model, "vs", spec, stations=stations)
    for map_region in [(0.0, 0.2, 0.0, 0.2), (2.0, 3.0, 2.0, 3.0), None]:
        again = compute_reference(model, "vs", spec, stations=stations, map_region=map_region)
        assert again.values == first.values
        assert again.region_used == first.region_used
        assert again.areas_m2 == first.areas_m2
    # Changing the (non-reference) display validity boundary only through a
    # separately created model does not enter an already specified station hull.
    assert first.values[0] != 0.0


def test_absolute_relative_conversion_and_no_double_conversion(reference_model) -> None:
    model = reference_model
    spec = ReferenceSpec(region="model", weighting="area_weighted")
    reference = compute_reference(model, "vs", spec)
    vref = reference.values[0]
    relative = absolute_to_relative(model, "vs", reference)
    expected = 100.0 * (model.dataset["vs"].values - vref) / vref
    np.testing.assert_allclose(relative.dataset["vs"].values, expected, atol=1e-12)
    meta = relative.variable_metadata("vs")
    assert meta.representation == "relative" and meta.units == "%"
    assert meta.original_representation == "absolute"
    assert "absolute_to_relative" in (meta.conversion or "")
    assert "absolute_to_relative" in relative.provenance.transformations
    # Applying again to the already-relative model is a no-op (no double conversion).
    again = absolute_to_relative(relative, "vs", reference)
    assert again is relative
    np.testing.assert_allclose(again.dataset["vs"].values, expected, atol=1e-12)
    restored = relative_to_absolute(relative, "vs", reference)
    np.testing.assert_allclose(
        restored.dataset["vs"].values, model.dataset["vs"].values, atol=1e-12
    )
    assert restored.variable_metadata("vs").representation == "absolute"
    assert restored.variable_metadata("vs").units == "km/s"
    # Already-absolute inverse is also a no-op.
    assert relative_to_absolute(restored, "vs", reference) is restored
    # The original model is not mutated by either conversion.
    assert model.variable_metadata("vs").representation == "absolute"


def test_relative_conversion_refuses_unknown_representation_wrong_quantity_and_bad_reference() -> (
    None
):
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    values = np.array([[4.0, 4.2], [4.4, 4.6]])
    unknown = make_grid_model(lon, lat, values, representation="unknown")
    ref = compute_reference(unknown, "vs", ReferenceSpec(region="model"))
    with pytest.raises(ReferenceError, match="representation"):
        absolute_to_relative(unknown, "vs", ref)
    anisotropic = make_grid_model(
        lon, lat, values, representation="relative", units="%", quantity="anisotropy"
    )
    ref_aniso = compute_reference(anisotropic, "vs", ReferenceSpec(region="model"))
    with pytest.raises(ReferenceError, match="not a relative velocity"):
        relative_to_absolute(anisotropic, "vs", ref_aniso)
    zero_ref = compute_reference(
        make_grid_model(lon, lat, values), "vs", ReferenceSpec(method="explicit", value=0.0)
    )
    with pytest.raises(ReferenceError, match="positive"):
        absolute_to_relative(make_grid_model(lon, lat, values), "vs", zero_ref)
    negative_ref = ReferenceProfile(
        model_id="synthetic",
        variable="vs",
        units="km/s",
        method="horizontal_mean",
        weighting="area_weighted",
        region_requested="model",
        region_used="model",
        region_reason="test",
        levels=None,
        values=(-3.0,),
    )
    with pytest.raises(ReferenceError, match="positive"):
        absolute_to_relative(make_grid_model(lon, lat, values), "vs", negative_ref)
    wrong_variable = compute_reference(
        make_grid_model(lon, lat, values, variable="vp"),
        "vp",
        ReferenceSpec(region="model"),
    )
    with pytest.raises(ReferenceError, match="not variable"):
        absolute_to_relative(make_grid_model(lon, lat, values), "vs", wrong_variable)


def test_depth_dependent_conversion_uses_the_matching_vref_per_level() -> None:
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    depths = np.array([0.0, 10.0])
    values = np.stack([np.full((2, 2), 4.0), np.full((2, 2), 5.0)])
    model = make_grid_model(lon, lat, values, depths=depths)
    reference = compute_reference(
        model,
        "vs",
        ReferenceSpec(method="explicit", values=((0.0, 4.0), (10.0, 5.0))),
    )
    relative = absolute_to_relative(model, "vs", reference)
    np.testing.assert_allclose(relative.dataset["vs"].values[0], 0.0, atol=1e-12)
    np.testing.assert_allclose(relative.dataset["vs"].values[1], 0.0, atol=1e-12)
    # A model value offset from each depth's own Vref maps correctly.
    modified = model.dataset.copy(deep=True)
    modified["vs"].values[0] = 4.4
    modified["vs"].values[1] = 6.0
    shifted = model.with_dataset(modified)
    rel = absolute_to_relative(shifted, "vs", reference)
    np.testing.assert_allclose(rel.dataset["vs"].values[0], 10.0, atol=1e-12)
    np.testing.assert_allclose(rel.dataset["vs"].values[1], 20.0, atol=1e-12)


def test_scatter_reference_area_weighting_reproduces_linear_integral_and_constant_area() -> None:
    lon = np.array([0.0, 2.0, 0.0, 1.0])
    lat = np.array([0.0, 0.0, 2.0, 0.4])
    lon0 = (lon.min() + lon.max()) / 2.0
    x_m, y_m = latlon_to_equal_area(lon, lat, lon0=lon0)
    values = 5.0 + 0.5 * (x_m / 1000.0) + 2.0 * (y_m / 1000.0)
    model = make_scatter_model(lon, lat, values)
    profile = compute_reference(model, "vs", ReferenceSpec(weighting="area_weighted"))
    # Linear field over a triangulated convex hull: integral mean equals the
    # value of the linear function at the centroid of the polygon-weighted
    # triangle union. For an unclipped Delaunay mesh the mean of a linear field
    # is its vertex mean weighted by integrated triangle areas (not simply the
    # arithmetic mean of all nodes).
    from scipy.spatial import Delaunay

    xy = np.column_stack([x_m, y_m])
    tri = Delaunay(xy)
    total_area = 0.0
    total_integral = 0.0
    for simplex in tri.simplices:
        triangle = Polygon(xy[simplex])
        total_area += triangle.area
        total_integral += triangle.area * float(np.mean(values[simplex]))
    assert profile.values == pytest.approx((total_integral / total_area,), rel=1e-12)
    assert profile.areas_m2 == pytest.approx((total_area,), rel=1e-12)
    assert profile.integration_algorithm == "delaunay_linear_triangle_equal_area"

    constant = make_scatter_model(lon, lat, np.full(lon.size, 6.5))
    cp = compute_reference(constant, "vs", ReferenceSpec(weighting="area_weighted"))
    assert cp.values == pytest.approx((6.5,), abs=1e-12)
    assert cp.areas_m2 == pytest.approx((total_area,), rel=1e-12)

    arithmetic = compute_reference(model, "vs", ReferenceSpec(weighting="arithmetic"))
    assert arithmetic.values[0] == pytest.approx(float(np.mean(values)), abs=1e-12)
    assert arithmetic.integration_algorithm == "arithmetic_valid_scatter_nodes"


def test_scatter_station_hull_clips_triangles_and_uses_only_inside_nodes_for_arithmetic() -> None:
    lon = np.array([0.0, 4.0, 0.0, 1.0])
    lat = np.array([0.0, 0.0, 4.0, 1.0])
    values = np.array([6.0, 6.0, 6.0, 6.0])
    model = make_scatter_model(lon, lat, values)
    stations = make_station_set([(0.25, 0.25), (1.75, 0.25), (1.75, 1.75), (0.25, 1.75)])
    clipped = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations"),
        stations=stations,
    )
    assert clipped.region_used == "station_hull"
    assert clipped.values == pytest.approx((6.0,), abs=1e-12)
    # A lon/lat rectangle maps exactly to a rectangle in the equal-area plane,
    # so its clipped area is an independent, exact geometry baseline.
    lon0 = (lon.min() + lon.max()) / 2.0
    x, y = latlon_to_equal_area(lon, lat, lon0=lon0)
    triangle = MultiPoint(np.column_stack([x, y])).convex_hull
    x0, y0 = latlon_to_equal_area(0.25, 0.25, lon0=lon0)
    x1, y1 = latlon_to_equal_area(1.75, 1.75, lon0=lon0)
    hull = box(float(x0), float(y0), float(x1), float(y1))
    assert clipped.areas_m2 == pytest.approx((triangle.intersection(hull).area,), rel=1e-9)
    arithmetic = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations", weighting="arithmetic"),
        stations=stations,
    )
    assert arithmetic.values == pytest.approx((6.0,), abs=1e-12)


def test_reference_profile_validation_for_scatter_and_invalid_area_region() -> None:
    model = make_scatter_model([0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [2.0, 2.0, 2.0])
    tiny_hull = make_station_set([(0.9, 0.9), (0.95, 0.9), (0.9, 0.95)])
    # The station hull lies outside the scatter triangle → no intersection area.
    profile = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations"),
        stations=tiny_hull,
    )
    assert math.isnan(profile.values[0])


def test_dateline_station_hull_reference_uses_one_continuous_branch() -> None:
    lon = np.array([178.0, 179.0, 180.0, 181.0, 182.0])
    lat = np.array([-1.0, 0.0, 1.0])
    values = np.full((3, 5), 7.0)
    model = make_grid_model(lon, lat, values)
    # Eastern-side stations are deliberately written with negative longitudes.
    stations = make_station_set(
        [(179.25, -0.25), (-178.25, -0.25), (-178.25, 0.25), (179.25, 0.25)],
        names=["A", "B", "C", "D"],
    )
    profile = compute_reference(
        model,
        "vs",
        ReferenceSpec(region="station_hull", stations="stations", weighting="area_weighted"),
        stations=stations,
    )
    assert profile.region_used == "station_hull"
    assert profile.values == pytest.approx((7.0,), abs=1e-12)
    expected_area = _rect_area(179.25, 181.75, -0.25, 0.25)
    assert profile.areas_m2 == pytest.approx((expected_area,), rel=1e-9)
