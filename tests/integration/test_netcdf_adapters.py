from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from seiscanvas.core.errors import DataValidationError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.io.netcdf import load_netcdf_model
from seiscanvas.io.registry import load_model
from seiscanvas.project.schema import ModelSettings


def _settings(path: str, **overrides) -> ModelSettings:
    data = {
        "id": "ncmodel",
        "name": "Synthetic NetCDF model",
        "path": path,
        "format": "netcdf",
        "representation": "absolute",
        "units": {},
    }
    data.update(overrides)
    return ModelSettings(**data)


def test_transposed_reversed_netcdf_is_equivalent_to_canonical_grid(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    depth = np.array([0.0, 10.0])
    values = (
        4.0
        + 0.01 * depth[:, np.newaxis, np.newaxis]
        + 0.2 * lon[np.newaxis, np.newaxis, :]
        + 0.1 * lat[np.newaxis, :, np.newaxis]
    )
    base = xr.Dataset(
        {
            "vs": (
                ("depth", "latitude", "longitude"),
                values,
                {"units": "km/s"},
            )
        },
        coords={
            "depth": ("depth", depth, {"units": "km"}),
            "latitude": lat,
            "longitude": lon,
        },
        attrs={"title": "synthetic transposed test", "source": "unit-test"},
    )
    reversed_transposed = base.isel(
        depth=slice(None, None, -1), longitude=slice(None, None, -1)
    ).transpose("longitude", "latitude", "depth")
    path = tmp_path / "transposed.nc"
    reversed_transposed.to_netcdf(path)
    original_bytes = path.read_bytes()
    model = load_netcdf_model(_settings(str(path)), tmp_path)
    assert model.topology.kind == "regular_grid"
    assert model.topology.dims == ("depth", "latitude", "longitude")
    np.testing.assert_array_equal(model.dataset["depth"].values, depth)
    np.testing.assert_array_equal(model.dataset["latitude"].values, lat)
    np.testing.assert_array_equal(model.dataset["longitude"].values, lon)
    np.testing.assert_allclose(model.dataset["vs"].values, values, atol=1e-12)
    assert model.dataset.attrs["title"] == "synthetic transposed test"
    assert model.provenance.source_attrs["source"] == "unit-test"
    assert model.dataset["depth"].attrs["units"] == "km"
    assert path.read_bytes() == original_bytes
    assert float(np.asarray(sample_points(model, "vs", 0.5, 0.5, levels=5.0))) == pytest.approx(
        4.0 + 0.05 + 0.1 + 0.05
    )


def test_cf_unit_attributes_are_used_when_config_units_are_absent(tmp_path: Path) -> None:
    path = tmp_path / "cf.nc"
    ds = xr.Dataset(
        {
            "vs": (
                ("depth", "latitude", "longitude"),
                np.full((2, 2, 2), 1000.0),
                {"units": "m/s"},
            )
        },
        coords={
            "depth": ("depth", np.array([1000.0, 2000.0]), {"units": "m"}),
            "latitude": np.array([0.0, 1.0]),
            "longitude": np.array([0.0, 1.0]),
        },
    )
    ds.to_netcdf(path)
    model = load_netcdf_model(_settings(str(path)), tmp_path)
    np.testing.assert_allclose(model.dataset["depth"].values, [1.0, 2.0])
    np.testing.assert_allclose(model.dataset["vs"].values, 1.0)
    assert model.variable_metadata("vs").units == "km/s"
    assert model.variable_metadata("vs").original_units == "m/s"
    assert model.dataset["vs"].attrs["units"] == "km/s"
    assert model.dataset["depth"].attrs["units"] == "km"


def test_nonstandard_netcdf_axis_and_variable_names_can_be_mapped(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    depth = np.array([0.0, 20.0])
    values = 3.0 + 0.1 * depth[:, None, None] + lat[None, :, None] + lon[None, None, :]
    ds = xr.Dataset(
        {"velocity": (("dep", "la", "lo"), values, {"units": "km/s"})},
        coords={"lo": lon, "la": lat, "dep": depth},
    )
    path = tmp_path / "weird.nc"
    ds.to_netcdf(path)
    settings = _settings(
        str(path),
        axis_map={"longitude": "lo", "latitude": "la", "depth": "dep"},
        variable_map={"vs": "velocity"},
        units={"depth": "km", "vs": "km/s"},
    )
    model = load_netcdf_model(settings, tmp_path)
    assert model.variable_names == ("vs",)
    assert model.topology.dims == ("depth", "latitude", "longitude")
    np.testing.assert_allclose(model.dataset["vs"].values, values)
    np.testing.assert_array_equal(model.dataset["longitude"].values, lon)


def test_gmt_grd_style_netcdf_is_read_as_a_2d_grid(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    values = 2.0 + lon[None, :] + 3.0 * lat[:, None]
    ds = xr.Dataset(
        {"z": (("latitude", "longitude"), values)},
        coords={"longitude": lon, "latitude": lat},
    )
    path = tmp_path / "synthetic.grd"
    ds.to_netcdf(path)
    settings = _settings(
        str(path),
        format="gmt_grd",
        units={"z": "km/s"},
        representation="absolute",
    )
    model = load_netcdf_model(settings, tmp_path)
    assert model.topology.dims == ("latitude", "longitude")
    assert model.variable_names == ("z",)
    np.testing.assert_allclose(model.dataset["z"].values, values)


def test_netcdf_valid_mask_can_have_only_horizontal_dimensions(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0, 2.0])
    lat = np.array([0.0, 1.0])
    depth = np.array([0.0, 10.0])
    values = np.broadcast_to(2.0 + 0.1 * depth[:, None, None], (2, 2, 3)).copy()
    mask = np.ones((2, 3), dtype=bool)
    mask[0, 1] = False
    ds = xr.Dataset(
        {
            "vs": (("depth", "latitude", "longitude"), values, {"units": "km/s"}),
            "valid_mask": (("latitude", "longitude"), mask),
        },
        coords={
            "depth": ("depth", depth, {"units": "km"}),
            "latitude": lat,
            "longitude": lon,
        },
    )
    path = tmp_path / "masked.nc"
    ds.to_netcdf(path)
    model = load_netcdf_model(_settings(str(path)), tmp_path)
    assert model.has_valid_mask
    assert model.valid_mask("vs").dims == ("depth", "latitude", "longitude")
    assert not bool(model.valid_mask("vs").values[0, 0, 1])
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 0.5, 0.5, levels=5.0))))
    assert float(np.asarray(sample_points(model, "vs", 2.0, 1.0, levels=10.0))) == pytest.approx(
        3.0
    )


def test_netcdf_scattered_points_are_read_when_longitude_and_latitude_share_one_dim(
    tmp_path: Path,
) -> None:
    ds = xr.Dataset(
        {"vs": (("point",), np.array([2.0, 2.0, 2.0]), {"units": "km/s"})},
        coords={
            "longitude": ("point", np.array([0.0, 2.0, 0.0])),
            "latitude": ("point", np.array([0.0, 0.0, 2.0])),
        },
    )
    path = tmp_path / "scatter.nc"
    ds.to_netcdf(path)
    model = load_netcdf_model(_settings(str(path)), tmp_path)
    assert model.topology.kind == "scattered"
    assert model.topology.dims == ("point",)
    assert model.variable_names == ("vs",)
    assert float(np.asarray(sample_points(model, "vs", 0.5, 0.5))) == pytest.approx(2.0)
    assert math.isnan(float(np.asarray(sample_points(model, "vs", 2.0, 2.0))))


def test_netcdf_detects_duplicate_sorted_axes_and_missing_units(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.nc"
    ds = xr.Dataset(
        {"vs": (("latitude", "longitude"), np.ones((2, 2)), {"units": "km/s"})},
        coords={"latitude": [0.0, 1.0], "longitude": [0.0, 0.0]},
    )
    ds.to_netcdf(path)
    with pytest.raises(DataValidationError, match="duplicate"):
        load_netcdf_model(_settings(str(path)), tmp_path)

    path = tmp_path / "nounits.nc"
    ds = xr.Dataset(
        {"vs": (("latitude", "longitude"), np.ones((2, 2)))},
        coords={"latitude": [0.0, 1.0], "longitude": [0.0, 1.0]},
    )
    ds.to_netcdf(path)
    with pytest.raises(DataValidationError, match="no units"):
        load_netcdf_model(_settings(str(path)), tmp_path)


def test_netcdf_rejects_both_level_axes_missing_mapping_target_and_3d_scatter(
    tmp_path: Path,
) -> None:
    path = tmp_path / "both.nc"
    ds = xr.Dataset(
        {
            "vs": (
                ("depth", "period", "latitude", "longitude"),
                np.ones((1, 1, 2, 2)),
                {"units": "km/s"},
            )
        },
        coords={
            "depth": ("depth", [0.0], {"units": "km"}),
            "period": ("period", [10.0], {"units": "s"}),
            "latitude": [0.0, 1.0],
            "longitude": [0.0, 1.0],
        },
    )
    ds.to_netcdf(path)
    with pytest.raises(DataValidationError, match="both depth and period"):
        load_netcdf_model(_settings(str(path)), tmp_path)

    path = tmp_path / "plain.nc"
    ds = xr.Dataset(
        {"vs": (("latitude", "longitude"), np.ones((2, 2)), {"units": "km/s"})},
        coords={"latitude": [0.0, 1.0], "longitude": [0.0, 1.0]},
    )
    ds.to_netcdf(path)
    with pytest.raises(DataValidationError, match="axis_map.*missing"):
        load_netcdf_model(
            _settings(str(path), axis_map={"longitude": "not_a_coordinate"}),
            tmp_path,
        )
    with pytest.raises(DataValidationError, match="variable_map source"):
        load_netcdf_model(
            _settings(str(path), variable_map={"velocity": "missing"}),
            tmp_path,
        )

    scatter = xr.Dataset(
        {"vs": (("point",), np.ones(3), {"units": "km/s"})},
        coords={
            "longitude": ("point", [0.0, 1.0, 0.0]),
            "latitude": ("point", [0.0, 0.0, 1.0]),
            "depth": ("point", [0.0, 10.0, 20.0]),
        },
    )
    path = tmp_path / "scatter3d.nc"
    scatter.to_netcdf(path)
    with pytest.raises(DataValidationError, match="3-D scattered"):
        load_netcdf_model(_settings(str(path), units={"depth": "km"}), tmp_path)


def test_netcdf_period_coordinate_uses_cf_seconds_and_conversion(tmp_path: Path) -> None:
    ds = xr.Dataset(
        {
            "phase_velocity": (
                ("period", "latitude", "longitude"),
                np.stack([np.full((2, 2), 3.0), np.full((2, 2), 3.5)]),
                {"units": "km/s"},
            )
        },
        coords={
            "period": ("period", [10000.0, 20000.0], {"units": "ms"}),
            "latitude": [0.0, 1.0],
            "longitude": [0.0, 1.0],
        },
    )
    path = tmp_path / "period.nc"
    ds.to_netcdf(path)
    model = load_netcdf_model(
        _settings(str(path), variable_map={"vs": "phase_velocity"}),
        tmp_path,
    )
    assert model.topology.level_axis == "period"
    np.testing.assert_array_equal(model.dataset["period"].values, [10.0, 20.0])
    assert float(np.asarray(sample_points(model, "vs", 0.5, 0.5, levels=15.0))) == pytest.approx(
        3.25
    )


def test_multi_file_netcdf_combines_explicit_period_levels(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    for label, base in [("p10", 2.0), ("p20", 5.0)]:
        ds = xr.Dataset(
            {
                "vs": (
                    ("latitude", "longitude"),
                    np.array([[base, base + 1], [base + 2, base + 3]]),
                )
            },
            coords={"latitude": lat, "longitude": lon},
        )
        ds.to_netcdf(tmp_path / f"{label}.nc")
    settings = ModelSettings(
        id="multi",
        name="Multiple NetCDF periods",
        format="netcdf",
        representation="absolute",
        units={"period": "s", "vs": "km/s"},
        files=[
            {"path": "p10.nc", "period": 10},
            {"path": "p20.nc", "period": 20},
        ],
    )
    model = load_model(settings, tmp_path)
    assert model.topology.level_axis == "period"
    np.testing.assert_array_equal(model.dataset["period"].values, [10.0, 20.0])
    assert model.dataset["vs"].dims == ("period", "latitude", "longitude")
    np.testing.assert_allclose(model.dataset["vs"].values[0], [[2, 3], [4, 5]])
    np.testing.assert_allclose(model.dataset["vs"].values[1], [[5, 6], [7, 8]])
    assert [source.level_value for source in model.provenance.sources] == [10.0, 20.0]
    assert len(model.provenance.sources) == 2
    assert any("combined 2 NetCDF files" in note for note in model.provenance.notes)
    assert float(np.asarray(sample_points(model, "vs", 0.5, 0.5, levels=15.0))) == pytest.approx(
        5.0
    )

    # Different horizontal coordinates across files are a hard error.
    ds = xr.Dataset(
        {"vs": (("latitude", "longitude"), np.ones((2, 2)))},
        coords={"latitude": [0.0, 2.0], "longitude": lon},
    )
    ds.to_netcdf(tmp_path / "p20.nc")
    with pytest.raises(DataValidationError, match="different latitude"):
        load_model(settings, tmp_path)


def test_multi_file_netcdf_requires_single_declared_level_and_same_metadata(
    tmp_path: Path,
) -> None:
    ds = xr.Dataset(
        {"vs": (("latitude", "longitude"), np.ones((2, 2)), {"units": "km/s"})},
        coords={"latitude": [0.0, 1.0], "longitude": [0.0, 1.0]},
    )
    ds.to_netcdf(tmp_path / "a.nc")
    settings = ModelSettings(
        id="multi",
        name="multi",
        format="netcdf",
        representation="absolute",
        files=[{"path": "a.nc"}],
    )
    with pytest.raises(DataValidationError, match="no depth/period axis"):
        load_model(settings, tmp_path)
    settings = ModelSettings(
        id="multi",
        name="multi",
        format="netcdf",
        representation="absolute",
        units={"period": "s"},
        files=[{"path": "a.nc", "period": 10}],
    )
    ok = load_model(settings, tmp_path)
    assert ok.topology.level_axis == "period"
