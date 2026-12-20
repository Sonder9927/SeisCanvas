from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pyproj import Geod

from seiscanvas.core.errors import SectionError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.core.sections import vertical_section
from seiscanvas.io.registry import load_project_data, validate_project_data
from seiscanvas.project.config import load_project_file
from seiscanvas.render.engine import evaluate_map_values, prepare_map_data
from seiscanvas.render.preview import PreviewRenderError
from seiscanvas.server.app import create_app
from seiscanvas.server.state import ProjectState

SYNTHETIC_DIR = "tests/fixtures/synthetic"
TOL = 1e-8


def _root(repo_root: Path) -> Path:
    return repo_root / SYNTHETIC_DIR


def _expected(repo_root: Path) -> dict:
    return json.loads((_root(repo_root) / "expected.json").read_text(encoding="utf-8"))


def _load(repo_root: Path, config_name: str):
    root = _root(repo_root)
    loaded = load_project_file(root / config_name)
    data = load_project_data(loaded.config, loaded.path.parent)
    validate_project_data(loaded.config, data)
    return loaded, data


def _with_view(config, **updates):
    return config.model_copy(update={"view": config.view.model_copy(update=updates)})


def _with_model(config, model_id: str, **updates):
    models = tuple(
        model.model_copy(update=updates) if model.id == model_id else model
        for model in config.models
    )
    return config.model_copy(update={"models": models})


def _bracket(axis: np.ndarray, value: float) -> list[tuple[int, float]]:
    axis = np.asarray(axis, dtype=float)
    tolerance = 1e-10 * max(1.0, abs(float(axis[-1] - axis[0])))
    if not np.isfinite(value) or value < axis[0] - tolerance or value > axis[-1] + tolerance:
        raise ValueError("outside independent interpolation axis")
    position = int(np.searchsorted(axis, value, side="left"))
    if position < axis.size and abs(axis[position] - value) <= tolerance:
        return [(position, 1.0)]
    if position > 0 and abs(axis[position - 1] - value) <= tolerance:
        return [(position - 1, 1.0)]
    if position == 0:
        return [(0, 1.0)]
    if position >= axis.size:
        return [(axis.size - 1, 1.0)]
    low = position - 1
    high = position
    high_weight = (value - axis[low]) / (axis[high] - axis[low])
    return [(low, 1.0 - high_weight), (high, high_weight)]


def _independent_grid_value(model, variable: str, longitude: float, latitude: float, level: float | None):
    """Independent trilinear/bilinear weighted sum from the loaded xarray values.

    Deliberately does not call any SeisCanvas sampler.  It returns the value and
    the min/max of the 8 (or 4) contributing native knots so the test can also
    assert that linear interpolation does not overshoot its local stencil.
    """

    data = model.dataset[variable]
    level_axis = model.level_axis
    desired = tuple(axis for axis in (level_axis, "latitude", "longitude") if axis is not None)
    array = np.asarray(data.transpose(*desired).values, dtype=float)
    points = []
    axes = []
    for name in desired:
        axes.append(np.asarray(model.dataset[name].values, dtype=float))
        if name == "longitude":
            points.append(longitude)
        elif name == "latitude":
            points.append(latitude)
        else:
            assert level is not None
            points.append(level)
    options = [_bracket(axis, point) for axis, point in zip(axes, points, strict=True)]
    total = 0.0
    weight_sum = 0.0
    corners: list[float] = []
    for combination in itertools.product(*options):
        index = tuple(item[0] for item in combination)
        weight = float(np.prod([item[1] for item in combination]))
        corners.append(float(array[index]))
        total += weight * float(array[index])
        weight_sum += weight
    assert weight_sum == pytest.approx(1.0, abs=1e-12)
    return total, min(corners), max(corners)


def test_synthetic_assets_keep_checksums_and_all_repaired_configs_validate(repo_root: Path) -> None:
    root = _root(repo_root)
    checksum_lines = (root / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
    checked = 0
    for line in checksum_lines:
        digest, relative = line.split(maxsplit=1)
        assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest
        checked += 1
    assert checked == 24

    expected_warnings = {
        "seiscanvas.toml": 2,
        "tpwt.toml": 0,
        "fft-netcdf.toml": 0,
        "hole.toml": 0,
    }
    for name, warning_count in expected_warnings.items():
        loaded, data = _load(repo_root, name)
        warnings = validate_project_data(loaded.config, data)
        assert len(warnings) == warning_count
    # Config-only repairs: default whitespace semantics are not silently guessed.
    main = load_project_file(root / "seiscanvas.toml").config
    assert all(model.delimiter == "comma" for model in main.models)
    assert main.mask.stations == "stations"
    assert any(layer.id == "topography" and layer.source == "file" for layer in main.layers)
    mcmc = next(model for model in main.models if model.id == "mcmc")
    assert mcmc.variables["anisotropy"].representation == "unknown"
    assert mcmc.variables["uncertainty"].representation == "unknown"
    tpwt = load_project_file(root / "tpwt.toml").config
    assert tpwt.mask.stations == "stations"
    nc = load_project_file(root / "fft-netcdf.toml").config
    assert any(layer.id == "topography" and layer.source == "file" for layer in nc.layers)
    hole = load_project_file(root / "hole.toml").config
    assert hole.models[0].delimiter == "comma"


def test_fft_csv_netcdf_equivalence_and_expected_node_values(repo_root: Path) -> None:
    expected = _expected(repo_root)["fft"]
    main, main_data = _load(repo_root, "seiscanvas.toml")
    nc, nc_data = _load(repo_root, "fft-netcdf.toml")
    csv_model = main_data.models["fft"]
    nc_model = nc_data.models["fft"]

    assert list(csv_model.dataset["vs"].values.shape) == expected["shape_depth_lat_lon"]
    for axis in ("longitude", "latitude", "depth"):
        assert np.array_equal(csv_model.dataset[axis].values, nc_model.dataset[axis].values)
    assert csv_model.level_values.tolist() == expected["depths_km"]
    assert nc_model.level_values.tolist() == expected["depths_km"]
    assert csv_model.variable_names == ("vp", "vs")
    assert nc_model.variable_names == ("vp", "vs")
    for variable in ("vp", "vs"):
        csv_values = csv_model.dataset[variable].transpose("depth", "latitude", "longitude").values
        nc_values = nc_model.dataset[variable].transpose("depth", "latitude", "longitude").values
        assert np.allclose(csv_values, nc_values, rtol=0.0, atol=1e-10)
        csv_node = csv_model.dataset[variable].sel(
            longitude=112.0, latitude=35.0, depth=300.0
        ).item()
        nc_node = nc_model.dataset[variable].sel(
            longitude=112.0, latitude=35.0, depth=300.0
        ).item()
        assert abs(csv_node - expected["node_112E_35N_300km"][variable]) <= TOL
        assert abs(nc_node - expected["node_112E_35N_300km"][variable]) <= TOL


def test_fft_trilinear_sampling_is_independently_checked_and_has_no_overshoot(
    repo_root: Path,
) -> None:
    _, data = _load(repo_root, "seiscanvas.toml")
    model = data.models["fft"]
    rng = np.random.default_rng(20261218)
    longitudes = rng.uniform(107.0 + 1e-4, 117.0 - 1e-4, 180)
    latitudes = rng.uniform(30.0 + 1e-4, 40.0 - 1e-4, 180)
    levels = rng.uniform(100.1, 499.9, 180)
    sampled = sample_points(model, "vs", longitudes, latitudes, levels=levels, method="linear")
    errors = []
    for lon, lat, level, actual in zip(longitudes, latitudes, levels, sampled, strict=True):
        independent, lower, upper = _independent_grid_value(model, "vs", lon, lat, float(level))
        errors.append(abs(float(actual) - independent))
        assert lower - 1e-12 <= float(actual) <= upper + 1e-12

    # Native node and depth interpolation against the README's analytic probes.
    assert float(sample_points(model, "vs", np.array([112.0]), np.array([35.0]), levels=300.0)[0]) == pytest.approx(
        4.738106900723411, abs=TOL
    )
    actual = sample_points(
        model, "vs", np.array([112.31]), np.array([35.27]), levels=np.array([275.0])
    )[0]
    independent, _, _ = _independent_grid_value(model, "vs", 112.31, 35.27, 275.0)
    assert float(actual) == pytest.approx(independent, abs=1e-12)
    assert max(errors) < 1e-12

    # Extrapolation is forbidden: outside each coordinate support is NaN.
    for lon, lat, level in (
        (106.0, 35.0, 300.0),
        (112.0, 41.0, 300.0),
        (112.0, 35.0, 550.0),
    ):
        result = sample_points(
            model, "vs", np.array([lon]), np.array([lat]), levels=np.array([level])
        )
        assert np.isnan(result[0])

    # The rendered target grid itself is an independent check of interpolation:
    # sample some finite target cells and compare with the native trilinear sum.
    config = _with_view(
        load_project_file(_root(repo_root) / "seiscanvas.toml").config,
        mode="absolute",
        depth=300.0,
    )
    prep = prepare_map_data(config, data, _root(repo_root))
    finite = np.argwhere(np.isfinite(prep.values))
    assert finite.size > 1000
    chosen = finite[:: max(1, finite.shape[0] // 24)][:24]
    grid_errors = []
    for lat_index, lon_index in chosen:
        lon_value = float(prep.longitude_centers[lon_index])
        lat_value = float(prep.latitude_centers[lat_index])
        independent, _, _ = _independent_grid_value(model, "vs", lon_value, lat_value, 300.0)
        grid_errors.append(abs(float(prep.values[lat_index, lon_index]) - independent))
    assert max(grid_errors) < 1e-12


def test_mcmc_variable_metadata_relationships_and_transform_gate(repo_root: Path) -> None:
    expected = _expected(repo_root)["mcmc"]
    loaded, data = _load(repo_root, "seiscanvas.toml")
    model = data.models["mcmc"]
    assert list(model.dataset["vs"].values.shape) == expected["shape_depth_lat_lon"]
    assert model.level_values.tolist() == expected["depths_km"]
    for variable in ("vsv", "vsh", "vs", "anisotropy", "uncertainty"):
        value = model.dataset[variable].sel(
            longitude=112.0, latitude=35.0, depth=100.0
        ).item()
        assert abs(value - expected["node_112E_35N_100km"][variable]) <= TOL

    vsv = np.asarray(model.dataset["vsv"].values)
    vsh = np.asarray(model.dataset["vsh"].values)
    vs = np.asarray(model.dataset["vs"].values)
    anisotropy = np.asarray(model.dataset["anisotropy"].values)
    assert np.max(np.abs(vs - np.sqrt((2.0 * vsv**2 + vsh**2) / 3.0))) <= TOL
    assert np.max(np.abs(anisotropy - 100.0 * (vsh - vsv) / vs)) <= TOL
    assert np.all(np.isfinite(anisotropy))
    assert np.all(np.asarray(model.dataset["uncertainty"].values) > 0)
    meta = {name: model.variable_metadata(name) for name in model.variable_names}
    assert meta["vsv"].units == "km/s" and meta["vsv"].representation == "absolute"
    assert meta["vsh"].units == "km/s" and meta["vsh"].representation == "absolute"
    assert meta["vs"].units == "km/s" and meta["vs"].representation == "absolute"
    assert meta["anisotropy"].units == "%" and meta["anisotropy"].representation == "unknown"
    assert meta["uncertainty"].units == "km/s" and meta["uncertainty"].representation == "unknown"

    config = loaded.config
    anisotropy_config = _with_view(
        config, model="mcmc", parameter="anisotropy", depth=100.0, mode="absolute"
    )
    prep = prepare_map_data(anisotropy_config, data, loaded.path.parent)
    assert prep.representation == "unknown"
    assert prep.reference is None
    values, statuses, _sources = evaluate_map_values(
        prep, anisotropy_config, data, np.array([112.0]), np.array([35.0])
    )
    assert statuses == ["ok"]
    assert float(values[0]) == pytest.approx(expected["node_112E_35N_100km"]["anisotropy"], abs=TOL)
    with pytest.raises(PreviewRenderError, match="unknown representation") as exc:
        prepare_map_data(
            _with_view(config, model="mcmc", parameter="anisotropy", depth=100.0, mode="relative"),
            data,
            loaded.path.parent,
        )
    assert exc.value.code == "unknown_representation"
    # A velocity field still supports absolute->relative and has a real reference.
    relative_prep = prepare_map_data(
        _with_view(config, model="mcmc", parameter="vsv", depth=100.0, mode="relative"),
        data,
        loaded.path.parent,
    )
    assert relative_prep.representation == "relative"
    assert relative_prep.reference is not None
    assert relative_prep.reference.region_used == "station_hull"


def test_tpwt_mixed_axes_multifile_combined_and_wrapped_sources_agree(repo_root: Path) -> None:
    expected = _expected(repo_root)["tpwt"]
    loaded, data = _load(repo_root, "tpwt.toml")
    model = data.models["rayleigh"]
    assert list(model.dataset["phase_velocity"].shape) == expected["shape_period_lat_lon"]
    assert model.level_axis == "period"
    assert model.topology.kind == "rectilinear_grid"
    assert model.level_values.tolist() == expected["periods_s"]
    assert np.array_equal(model.dataset["longitude"].values, np.asarray(expected["lon"]))
    assert np.array_equal(model.dataset["latitude"].values, np.asarray(expected["lat"]))
    assert sorted(set(np.round(np.diff(model.dataset["longitude"].values), 6))) == [0.5, 0.75]
    assert sorted(set(np.round(np.diff(model.dataset["latitude"].values), 6))) == [0.5, 0.75]
    node = model.dataset["phase_velocity"].sel(
        longitude=175.0, latitude=-38.0, period=40.0
    ).item()
    assert abs(node - expected["node_175E_38S_40s"]) <= TOL

    variants = {"multi": (loaded.config, data)}
    for label, filename in (("combined", "data/tpwt/combined.csv"), ("wrapped", "data/tpwt/wrapped.csv")):
        variant = _with_model(
            loaded.config,
            "rayleigh",
            files=(),
            path=filename,
            format="table",
            header=True,
            delimiter="comma",
            columns=None,
        )
        variants[label] = (variant, load_project_data(variant, loaded.path.parent))

    reference_arrays = {}
    for label, (config, variant_data) in variants.items():
        variant_model = variant_data.models["rayleigh"]
        assert list(variant_model.dataset["phase_velocity"].shape) == expected["shape_period_lat_lon"]
        assert variant_model.topology.kind == "rectilinear_grid"
        assert variant_model.provenance.longitude_branch == (169.0, 181.0)
        assert np.array_equal(variant_model.dataset["longitude"].values, model.dataset["longitude"].values)
        assert np.array_equal(variant_model.dataset["latitude"].values, model.dataset["latitude"].values)
        assert np.array_equal(variant_model.dataset["period"].values, model.dataset["period"].values)
        assert np.allclose(
            variant_model.dataset["phase_velocity"].values,
            model.dataset["phase_velocity"].values,
            rtol=0.0,
            atol=1e-12,
        )
        prep = prepare_map_data(config, variant_data, loaded.path.parent)
        assert prep.reference is not None
        assert prep.reference.region_used == "station_hull"
        assert prep.reference.weighting == "area_weighted"
        reference_arrays[label] = prep.reference.values
    for label in ("combined", "wrapped"):
        assert np.allclose(reference_arrays[label], reference_arrays["multi"], rtol=0.0, atol=1e-10)

    # Equivalent longitudes across the dateline branch must sample identically.
    wrapped_model = variants["wrapped"][1].models["rayleigh"]
    left = sample_points(
        wrapped_model, "phase_velocity", np.array([180.5]), np.array([-38.0]), levels=np.array([40.0])
    )[0]
    right = sample_points(
        wrapped_model, "phase_velocity", np.array([-179.5]), np.array([-38.0]), levels=np.array([40.0])
    )[0]
    assert float(left) == pytest.approx(float(right), abs=1e-10)
    assert float(left) == pytest.approx(
        float(
            sample_points(model, "phase_velocity", np.array([180.5]), np.array([-38.0]), levels=np.array([40.0]))[0]
        ),
        abs=1e-12,
    )

    # Period models have no depth sections: reject clearly instead of inventing one.
    with pytest.raises(SectionError, match="depth"):
        vertical_section(model, "phase_velocity", (170.0, -40.0), (179.0, -36.0))


def test_analytic_control_references_queries_and_mask_region_invariance(repo_root: Path) -> None:
    expected = _expected(repo_root)["linear_control"]
    loaded, data = _load(repo_root, "seiscanvas.toml")
    config = loaded.config
    base = _with_view(
        config, model="linear-control", parameter="vs", depth=100.0, mode="relative"
    )
    prep = prepare_map_data(base, data, loaded.path.parent)
    assert prep.reference is not None
    assert prep.reference.region_used == "station_hull"
    assert prep.reference.weighting == "area_weighted"
    assert list(prep.reference.values) == pytest.approx([4.45, 4.5, 4.55], abs=1e-12)

    queries = [(114.0, 35.0, 100.0, "absolute", 4.54), (114.0, 35.0, 100.0, "relative", 0.8888888888888888)]
    for lon, lat, depth, mode, expected_value in queries:
        c = _with_view(config, model="linear-control", parameter="vs", depth=depth, mode=mode)
        p = prepare_map_data(c, data, loaded.path.parent)
        values, statuses, _ = evaluate_map_values(p, c, data, np.array([lon]), np.array([lat]))
        assert statuses == ["ok"]
        assert float(values[0]) == pytest.approx(expected_value, abs=1e-10)

    # Fractional coordinate/depth interpolation (not the continuous analytic formula):
    # this is the independent trilinear weighted sum of four depth knots/corners.
    c = _with_view(config, model="linear-control", parameter="vs", depth=125.0, mode="absolute")
    p = prepare_map_data(c, data, loaded.path.parent)
    values, statuses, sources = evaluate_map_values(p, c, data, np.array([113.25]), np.array([35.25]))
    assert statuses == ["ok"] and sources == ["interpolated"]
    assert float(values[0]) == pytest.approx(expected["interpolated_113.25E_35.25N_125km"], abs=1e-10)

    # Reference must not follow unrelated map extent or display mask changes.
    map_config = config.model_copy(
        update={"map": config.map.model_copy(update={"region": (110.0, 114.0, 32.0, 38.0)})}
    )
    mask_config = config.model_copy(
        update={"mask": config.mask.model_copy(update={"method": "full", "stations": None})}
    )
    for label, original in (("map", map_config), ("mask", mask_config)):
        changed = _with_view(original, model="linear-control", parameter="vs", depth=100.0, mode="relative")
        changed_prep = prepare_map_data(changed, data, loaded.path.parent)
        assert changed_prep.reference is not None
        assert changed_prep.reference.region_used == "station_hull", label
        assert list(changed_prep.reference.values) == pytest.approx([4.45, 4.5, 4.55], abs=1e-12)
        assert list(changed_prep.reference.values) == pytest.approx(list(prep.reference.values), abs=1e-12)


def test_hole_nodes_stay_missing_and_no_stencil_fills_across_them(repo_root: Path) -> None:
    expected = _expected(repo_root)["hole"]
    loaded, data = _load(repo_root, "hole.toml")
    model = data.models["hole"]
    assert np.isnan(np.asarray(model.dataset["value"].values)).sum() == expected["nan_nodes"]
    assert np.isnan(model.dataset["value"].sel(longitude=112.0, latitude=35.0).item())
    c = loaded.config
    prep = prepare_map_data(c, data, loaded.path.parent)
    assert np.isnan(prep.values).any() and np.isfinite(prep.values).any()

    # Exact missing node and an adjacent cell (with a missing corner in its
    # conservative linear stencil) must both be unavailable.
    for lon, lat, expected_status in (
        (112.0, 35.0, "unavailable"),
        (112.75, 35.25, "unavailable"),
        (111.25, 34.25, "unavailable"),
        (110.75, 35.25, "ok"),
        (110.0, 35.0, "ok"),
        (106.0, 35.0, "unavailable"),
        (112.0, 41.0, "unavailable"),
    ):
        values, statuses, _ = evaluate_map_values(prep, c, data, np.array([lon]), np.array([lat]))
        assert statuses == [expected_status], (lon, lat, values)
        if expected_status == "unavailable":
            assert np.isnan(values[0])
    # Non-finite model values never become a color range sample.
    assert prep.color_scale.info.valid_values > 0


def test_fft_section_distance_matches_wgs84_and_values_use_the_same_interpolation(
    repo_root: Path,
) -> None:
    loaded, data = _load(repo_root, "seiscanvas.toml")
    config = loaded.config
    assert config.section is not None
    absolute = _with_view(config, mode="absolute")
    state = ProjectState(absolute, source_path=loaded.path)
    rendered = state.render_section()
    section = rendered.metadata.section
    geod = Geod(ellps="WGS84")
    _azimuth, _back_azimuth, distance_m = geod.inv(
        section.start[0], section.start[1], section.end[0], section.end[1]
    )
    assert section.total_km == pytest.approx(distance_m / 1000.0, abs=1e-8)
    assert section.samples == 201
    assert len(section.distance_km) == 201
    assert section.distance_km[0] == 0.0
    assert section.distance_km[-1] == pytest.approx(section.total_km, abs=1e-9)
    assert np.all(np.diff(section.distance_km) > 0)
    assert section.depths_km == [100.0, 150.0, 200.0, 250.0, 300.0, 350.0, 400.0, 450.0, 500.0]
    assert section.depths_km == sorted(section.depths_km)

    profile = vertical_section(
        data.models["fft"],
        "vs",
        section.start,
        section.end,
        depth_range=config.section.depth_range,
        samples=config.section.samples,
    )
    assert profile.values.shape == (9, 201)
    assert np.isfinite(profile.values).all()
    assert profile.total_km == pytest.approx(section.total_km, abs=1e-10)
    # Independent trilinear sum at an interior section sample.
    row = 4
    column = 71
    independent, lower, upper = _independent_grid_value(
        data.models["fft"],
        "vs",
        float(profile.longitude[column]),
        float(profile.latitude[column]),
        float(profile.depths_km[row]),
    )
    actual = float(profile.values[row, column])
    assert actual == pytest.approx(independent, abs=1e-12)
    assert lower - 1e-12 <= actual <= upper + 1e-12

    # Sample reverse order must produce the same total distance and mirrored profile.
    reversed_profile = vertical_section(
        data.models["fft"],
        "vs",
        section.end,
        section.start,
        depth_range=config.section.depth_range,
        samples=config.section.samples,
    )
    assert reversed_profile.total_km == pytest.approx(profile.total_km, abs=1e-10)
    assert np.allclose(reversed_profile.values, profile.values[:, ::-1], rtol=0, atol=1e-12)
    assert reversed_profile.longitude[0] == pytest.approx(section.end[0], abs=1e-8)


def test_tpwt_equivalent_longitudes_query_the_same_branch_position(repo_root: Path) -> None:
    loaded, _ = _load(repo_root, "tpwt.toml")
    for projection in ("mercator", "plate_carree"):
        config = loaded.config.model_copy(
            update={"map": loaded.config.map.model_copy(update={"projection": projection})}
        )
        with TestClient(create_app(config, source_path=loaded.path)) as client:
            preview = client.post("/api/render/preview")
            assert preview.status_code == 200
            render_id = preview.json()["render_id"]
            response = client.post(
                "/api/query",
                json={
                    "render_id": render_id,
                    "points": [
                        {"kind": "lonlat", "longitude": 178.0, "latitude": -38.0},
                        {"kind": "lonlat", "longitude": -182.0, "latitude": -38.0},
                    ],
                },
            )
            assert response.status_code == 200
            first, second = response.json()["results"]
            assert first["in_map"] and second["in_map"]
            assert first["value_status"] == "ok" and second["value_status"] == "ok"
            assert first["longitude"] == pytest.approx(178.0, abs=1e-12)
            assert second["longitude"] == pytest.approx(178.0, abs=1e-12)
            assert first["pixel"] == second["pixel"]
            assert first["value"] == pytest.approx(second["value"], abs=1e-12)
            assert first["input"]["longitude"] == 178.0
            assert second["input"]["longitude"] == -182.0
