from __future__ import annotations

import math

import numpy as np
import pytest
from tests.helpers import make_grid_model, make_scatter_model

from seiscanvas.core.coordinates import latlon_to_equal_area
from seiscanvas.core.errors import SamplingError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.core.reference import ReferenceSpec, compute_reference
from seiscanvas.core.slicing import horizontal_slice, native_levels


@pytest.fixture()
def grid2d():
    lon = np.array([0.0, 1.0, 2.0, 3.0])
    lat = np.array([0.0, 1.0, 2.0])
    values = 1.0 + 2.0 * lon[np.newaxis, :] + 3.0 * lat[:, np.newaxis]
    return make_grid_model(lon, lat, values)


def test_bilinear_linear_function_matches_analytic_truth_at_nodes_and_midpoints(grid2d) -> None:
    for lon, lat in [
        (0.0, 0.0),
        (3.0, 2.0),
        (1.0, 1.0),
        (0.5, 0.5),
        (1.25, 1.75),
        (2.999, 0.001),
    ]:
        expected = 1.0 + 2.0 * lon + 3.0 * lat
        actual = sample_points(grid2d, "vs", lon, lat)
        assert float(np.asarray(actual)) == pytest.approx(expected, abs=1e-12)


def test_bilinear_uses_actual_coordinate_values_off_the_node_grid(grid2d) -> None:
    # 2D model has no level axis; level arguments must be rejected rather than
    # silently ignored.
    with pytest.raises(SamplingError, match="without a level"):
        sample_points(grid2d, "vs", 0.5, 0.5, levels=0.0)


@pytest.fixture()
def grid3d():
    lon = np.array([-1.0, 0.0, 1.0])
    lat = np.array([0.0, 2.0, 5.0])
    depth = np.array([0.0, 10.0, 30.0])
    values = (
        10.0
        + 2.0 * lon[np.newaxis, np.newaxis, :]
        + 0.5 * lat[np.newaxis, :, np.newaxis]
        + 0.1 * depth[:, np.newaxis, np.newaxis]
    )
    return make_grid_model(lon, lat, values, depths=depth)


def test_trilinear_linear_function_exact_including_native_and_mid_levels(grid3d) -> None:
    for lon, lat, depth in [
        (-1.0, 0.0, 0.0),
        (1.0, 5.0, 30.0),
        (0.25, 1.1, 15.0),
        (0.0, 5.0, 10.0),
        (-0.5, 0.0, 20.0),
    ]:
        expected = 10.0 + 2.0 * lon + 0.5 * lat + 0.1 * depth
        assert float(
            np.asarray(sample_points(grid3d, "vs", lon, lat, levels=depth))
        ) == pytest.approx(expected, abs=1e-12)


def test_nonuniform_rectilinear_grid_is_not_resampled_and_reproduces_linear_field() -> None:
    lon = np.array([0.0, 0.5, 2.0, 5.0])
    lat = np.array([0.0, 1.0, 4.0])
    depth = np.array([0.0, 2.0, 9.0, 20.0])
    values = (
        3.0
        + 0.7 * lon[np.newaxis, np.newaxis, :]
        - 0.2 * lat[np.newaxis, :, np.newaxis]
        + 0.05 * depth[:, np.newaxis, np.newaxis]
    )
    model = make_grid_model(lon, lat, values, depths=depth)
    assert model.topology.kind == "rectilinear_grid"
    np.testing.assert_array_equal(model.dataset["longitude"].values, lon)
    np.testing.assert_array_equal(model.dataset["latitude"].values, lat)
    np.testing.assert_array_equal(model.dataset["depth"].values, depth)
    for x, y, z in [(1.25, 2.5, 5.0), (0.25, 0.5, 1.0), (4.0, 3.0, 15.0)]:
        expected = 3.0 + 0.7 * x - 0.2 * y + 0.05 * z
        actual = sample_points(model, "vs", x, y, levels=z)
        assert float(np.asarray(actual)) == pytest.approx(expected, abs=1e-12)


def test_no_extrapolation_and_boundaries_are_inclusive(grid2d, grid3d) -> None:
    assert float(np.asarray(sample_points(grid2d, "vs", -1e-10, 0.5))) == pytest.approx(
        2.5, abs=1e-8
    )
    assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", -1e-6, 0.5))))
    assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", 3.000001, 0.5))))
    assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", 1.0, 2.000001))))
    assert math.isnan(float(np.asarray(sample_points(grid3d, "vs", 0.0, 0.0, levels=-0.001))))
    assert math.isnan(float(np.asarray(sample_points(grid3d, "vs", 0.0, 0.0, levels=30.001))))
    # All methods are non-extrapolating.
    for method in ("linear", "nearest", "none"):
        assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", -0.01, 0.5, method=method))))
    # Upper boundary is inside the domain.
    assert float(np.asarray(sample_points(grid2d, "vs", 3.0, 2.0))) == pytest.approx(13.0)


def test_missing_node_hole_is_not_filled_and_valid_neighbour_nodes_remain_exact() -> None:
    lon = np.array([0.0, 1.0, 2.0, 3.0])
    lat = np.array([0.0, 1.0, 2.0])
    values = 1.0 + 2.0 * lon[np.newaxis, :] + 3.0 * lat[:, np.newaxis]
    values[1, 1] = np.nan
    model = make_grid_model(lon, lat, values)
    for point in [(1.0, 1.0), (0.5, 0.5), (1.0, 0.5), (1.5, 1.5), (1.25, 0.75)]:
        value = float(np.asarray(sample_points(model, "vs", point[0], point[1])))
        assert math.isnan(value), f"hole was interpolated at {point}"
    assert float(np.asarray(sample_points(model, "vs", 0.0, 0.0))) == pytest.approx(1.0)
    assert float(np.asarray(sample_points(model, "vs", 3.0, 2.0))) == pytest.approx(13.0)
    assert float(np.asarray(sample_points(model, "vs", 2.5, 0.5))) == pytest.approx(7.5)


def test_native_valid_mask_blocks_interpolation_even_when_values_are_finite() -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    values = 2.0 * lon[np.newaxis, :] + lat[:, np.newaxis]
    mask = np.ones_like(values, dtype=bool)
    mask[0, 1] = False
    model = make_grid_model(lon, lat, values, valid_mask=mask)
    assert model.has_valid_mask
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 0.5, 0.5))))
    assert float(np.asarray(sample_points(model, "vs", 0.0, 0.0))) == pytest.approx(0.0)
    assert float(np.asarray(sample_points(model, "vs", 2.0, 1.0))) == pytest.approx(5.0)


def test_nearest_and_none_methods_choose_nodes_without_extrapolation(grid2d) -> None:
    assert float(
        np.asarray(sample_points(grid2d, "vs", 0.6, 0.51, method="nearest"))
    ) == pytest.approx(1.0 + 2.0 * 1.0 + 3.0 * 1.0)
    assert float(
        np.asarray(sample_points(grid2d, "vs", 0.49, 0.4, method="nearest"))
    ) == pytest.approx(1.0)
    assert float(np.asarray(sample_points(grid2d, "vs", 2.0, 1.0, method="none"))) == pytest.approx(
        8.0
    )
    assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", 2.1, 1.0, method="none"))))
    assert math.isnan(float(np.asarray(sample_points(grid2d, "vs", 2.0, 1.1, method="none"))))


def test_no_overshoot_for_peak_field_and_error_shrinks_with_refinement() -> None:
    # A smooth analytic peak. Bilinear weights are convex combinations, so
    # interpolation must not exceed the local node range (no ringing/overshoot).
    def truth(lon, lat):
        return np.exp(-((lon - 2.2) ** 2 / 0.5 + (lat - 1.4) ** 2 / 0.7))

    def errors(step: float) -> tuple[float, float]:
        lon = np.arange(0.0, 4.0 + 1e-12, step)
        lat = np.arange(0.0, 3.0 + 1e-12, step)
        values = truth(lon[np.newaxis, :], lat[:, np.newaxis])
        model = make_grid_model(lon, lat, values)
        centre_lon = lon[:-1] + step * 0.37
        centre_lat = lat[:-1] + step * 0.41
        mesh_lon, mesh_lat = np.meshgrid(centre_lon, centre_lat)
        actual = sample_points(model, "vs", mesh_lon, mesh_lat)
        expected = truth(mesh_lon, mesh_lat)
        max_error = float(np.max(np.abs(actual - expected)))
        # Local convexity bound for every cell: no value lies outside the
        # four surrounding node values.
        max_node = np.max(
            np.stack(
                [
                    values[:-1, :-1],
                    values[:-1, 1:],
                    values[1:, :-1],
                    values[1:, 1:],
                ]
            ),
            axis=0,
        )
        min_node = np.min(
            np.stack(
                [
                    values[:-1, :-1],
                    values[:-1, 1:],
                    values[1:, :-1],
                    values[1:, 1:],
                ]
            ),
            axis=0,
        )
        assert np.all(actual <= max_node + 1e-12)
        assert np.all(actual >= min_node - 1e-12)
        return max_error, float(np.mean(np.abs(actual - expected)))

    coarse_max, coarse_mean = errors(0.5)
    fine_max, fine_mean = errors(0.25)
    assert coarse_max < 0.2
    assert fine_max < coarse_max
    assert fine_mean < coarse_mean


def test_horizontal_slice_reports_native_vs_interpolated_level_and_values(grid3d) -> None:
    native = horizontal_slice(grid3d, "vs", 10.0)
    assert native.attrs["interpolated_level"] is False
    assert native.attrs["level_axis"] == "depth"
    assert native.dims == ("latitude", "longitude")
    expected = (
        10.0
        + 2.0 * native["longitude"].values[np.newaxis, :]
        + 0.5 * native["latitude"].values[:, np.newaxis]
        + 1.0
    )
    np.testing.assert_allclose(native.values, expected)

    interpolated = horizontal_slice(grid3d, "vs", 15.0)
    assert interpolated.attrs["interpolated_level"] is True
    expected = (
        10.0
        + 2.0 * interpolated["longitude"].values[np.newaxis, :]
        + 0.5 * interpolated["latitude"].values[:, np.newaxis]
        + 1.5
    )
    np.testing.assert_allclose(interpolated.values, expected)
    outside = horizontal_slice(grid3d, "vs", 30.001)
    assert np.all(np.isnan(outside.values))
    assert np.array_equal(native_levels(grid3d, "vs"), np.array([0.0, 10.0, 30.0]))
    assert np.array_equal(native_levels(grid3d), np.array([0.0, 10.0, 30.0]))


def test_horizontal_slice_can_target_a_new_grid_and_2d_has_no_level_controls(
    grid2d, grid3d
) -> None:
    target_lon = np.array([0.5, 1.5, 2.5])
    target_lat = np.array([0.25, 1.25])
    sl = horizontal_slice(grid2d, "vs", longitudes=target_lon, latitudes=target_lat)
    expected = 1.0 + 2.0 * target_lon[np.newaxis, :] + 3.0 * target_lat[:, np.newaxis]
    np.testing.assert_allclose(sl.values, expected)
    assert "level_axis" not in sl.attrs
    with pytest.raises(SamplingError, match="without a depth/period axis"):
        horizontal_slice(grid2d, "vs", 1.0)
    with pytest.raises(SamplingError, match="level"):
        horizontal_slice(grid3d, "vs")


def test_dateline_longitude_branch_interpolates_across_180() -> None:
    lon = np.array([178.0, 179.0, 180.0, 181.0, 182.0])
    lat = np.array([0.0, 1.0])
    values = 3.0 + 0.25 * lon[np.newaxis, :] - 0.1 * lat[:, np.newaxis]
    model = make_grid_model(lon, lat, values)
    assert float(np.asarray(sample_points(model, "vs", 180.5, 0.5))) == pytest.approx(
        3.0 + 0.25 * 180.5 - 0.05, abs=1e-12
    )
    # Equivalent -179.5 (in the 178..182 branch, 180.5) must map to the same sample.
    assert float(np.asarray(sample_points(model, "vs", -179.5, 0.5))) == pytest.approx(
        3.0 + 0.25 * 180.5 - 0.05, abs=1e-12
    )
    sl = horizontal_slice(model, "vs", longitudes=[180.5], latitudes=[0.5], method="linear")
    assert float(sl.values[0, 0]) == pytest.approx(3.0 + 0.25 * 180.5 - 0.05)


def test_scatter_linear_interpolation_is_exact_for_equal_area_linear_truth() -> None:
    lon = np.array([0.0, 2.0, 0.0, 1.0])
    lat = np.array([0.0, 0.0, 2.0, 0.4])
    lon0 = (lon.min() + lon.max()) / 2.0
    x_km, y_km = latlon_to_equal_area(lon, lat, lon0=lon0)
    x_km = x_km / 1000.0
    y_km = y_km / 1000.0
    values = 5.0 + 0.5 * x_km + 2.0 * y_km
    model = make_scatter_model(lon, lat, values)
    # The documented scattered interpolant is linear in the equal-area plane.
    query_lon = np.array([0.5, 1.0, 0.4])
    query_lat = np.array([0.5, 0.8, 1.2])
    qx, qy = latlon_to_equal_area(query_lon, query_lat, lon0=lon0)
    expected = 5.0 + 0.5 * qx / 1000.0 + 2.0 * qy / 1000.0
    actual = sample_points(model, "vs", query_lon, query_lat)
    np.testing.assert_allclose(actual, expected, atol=1e-9)
    # Outside the convex hull there is no extrapolation.
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 2.0, 2.0))))
    assert math.isnan(float(np.asarray(sample_points(model, "vs", -1.0, 0.0))))


def test_scatter_nearest_and_none_do_not_extrapolate() -> None:
    lon = np.array([0.0, 2.0, 0.0])
    lat = np.array([0.0, 0.0, 2.0])
    values = np.array([1.0, 2.0, 3.0])
    model = make_scatter_model(lon, lat, values)
    assert float(np.asarray(sample_points(model, "vs", 0.1, 0.1, method="nearest"))) == 1.0
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 2.0, 2.0, method="nearest"))))
    assert float(np.asarray(sample_points(model, "vs", 2.0, 0.0, method="none"))) == 2.0
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 1.0, 0.0, method="none"))))


def test_scatter_requires_explicit_target_grid_for_horizontal_slice() -> None:
    model = make_scatter_model([0.0, 2.0, 0.0], [0.0, 0.0, 2.0], [1.0, 2.0, 3.0])
    with pytest.raises(SamplingError, match="explicit target"):
        horizontal_slice(model, "vs")
    sl = horizontal_slice(model, "vs", longitudes=[0.2, 0.5], latitudes=[0.2, 0.4])
    assert sl.shape == (2, 2)
    assert np.isfinite(sl.values[0, 0])


def test_scatter_validity_hole_is_not_bridged_by_new_triangulation() -> None:
    lon = np.array([0.0, 2.0, 0.0, 0.7])
    lat = np.array([0.0, 0.0, 2.0, 0.7])
    values = np.array([1.0, 2.0, 3.0, np.nan])
    model = make_scatter_model(lon, lat, values)
    # The invalid interior point remains in the triangulation, so every
    # triangle touching it is excluded instead of being re-triangulated over it.
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 0.7, 0.7))))
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 0.35, 0.35))))
    assert float(np.asarray(sample_points(model, "vs", 2.0, 0.0))) == 2.0
    assert float(np.asarray(sample_points(model, "vs", 0.0, 0.0))) == 1.0
    reference = compute_reference(model, "vs", ReferenceSpec(region="model"))
    assert math.isnan(reference.values[0])
    assert reference.areas_m2 == (0.0,)
