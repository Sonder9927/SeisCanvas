"""MC-1/MC-2: path-first configuration, safe defaults and reproducible saving."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import pytest
import xarray as xr
from fastapi.testclient import TestClient

from seiscanvas.core.errors import DataValidationError
from seiscanvas.io.registry import load_project_data
from seiscanvas.project.config import ConfigError, load_project_file, project_config_text
from seiscanvas.server.app import create_app
from seiscanvas.server.state import ProjectState

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "ai" / "minimal-configuration"


def _copy_example(tmp_path: Path, name: str) -> Path:
    target = tmp_path / name
    shutil.copytree(EXAMPLES, target)
    return target


def _write_netcdf(path: Path, *, include_crs: bool = True) -> None:
    ds = xr.open_dataset(EXAMPLES / "data" / "self-described-vs.nc").load()
    if not include_crs:
        ds.attrs.pop("crs", None)
    ds.to_netcdf(path)
    ds.close()


def test_path_only_self_described_netcdf_gets_safe_view_level_region_and_metadata() -> None:
    path = EXAMPLES / "seiscanvas-netcdf.toml"
    loaded = load_project_file(path)
    config = loaded.config
    assert config.version == 1
    assert config.project.name == "seiscanvas-netcdf"
    model = config.models[0]
    assert (model.id, model.name, model.format) == ("self-described-vs", "self-described-vs", "netcdf")
    assert (model.crs, model.depth_positive, model.depth_datum) == (
        "EPSG:4326",
        "down",
        "sea_level",
    )
    assert model.units == {
        "longitude": "degree",
        "latitude": "degree",
        "depth": "km",
        "vs": "km/s",
    }
    assert model.variables["vs"].representation == "absolute"
    assert config.view.model == model.id
    assert config.view.parameter == "vs"
    assert config.view.depth == 100.0
    assert config.view.period is None
    assert config.view.mode == "absolute"
    assert config.map.region == (109.0, 113.0, 29.0, 33.0)
    assert any("auto view" in note for note in loaded.resolution_notes)
    assert not model.resolution_errors

    data = load_project_data(config, path.parent)
    assert data.models[model.id].level_axis == "depth"
    assert data.models[model.id].level_values.tolist() == [0.0, 100.0, 200.0]


def test_period_model_selects_a_native_middle_period_and_keeps_period_semantics() -> None:
    path = EXAMPLES / "seiscanvas-period.toml"
    config = load_project_file(path).config
    assert config.view.model == "phase-period"
    assert config.view.parameter == "phase_velocity"
    assert config.view.depth is None
    assert config.view.period == 20.0
    assert config.models[0].depth_positive == "down"  # default not used for a non-depth model
    model = load_project_data(config, path.parent).models["phase-period"]
    assert model.level_axis == "period"
    assert model.level_values.tolist() == [10.0, 20.0, 30.0]


def test_standard_csv_needs_only_declared_science_and_auto_maps_standard_headers() -> None:
    path = EXAMPLES / "seiscanvas-table.toml"
    loaded = load_project_file(path)
    config = loaded.config
    model = config.models[0]
    assert model.format == "table"
    assert model.header is True and model.delimiter == "comma"
    assert model.columns == {
        "longitude": "longitude",
        "latitude": "latitude",
        "depth": "depth",
        "vs": "vs",
    }
    assert model.units["depth"] == "km" and model.units["vs"] == "km/s"
    assert model.representation == "absolute"
    assert config.view.parameter == "vs" and config.view.depth == 100.0
    assert load_project_data(config, path.parent).models[model.id].level_axis == "depth"


def test_nonstandard_columns_are_not_guessed_without_explicit_mapping(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    text = (examples / "seiscanvas-table-mapped.toml").read_text(encoding="utf-8")
    without_mapping = "\n".join(
        line for line in text.splitlines() if not line.startswith("columns =")
    )
    with pytest.raises(DataValidationError) as caught:
        loaded = load_project_file(_write_text(examples, "_unmapped.toml", without_mapping))
        load_project_data(loaded.config, examples)
    message = str(caught.value)
    assert "stlo" in message and "not auto-mapped" in message
    assert "columns =" in message

    mapped = load_project_file(examples / "seiscanvas-table-mapped.toml")
    assert mapped.config.view.parameter == "vs"
    assert mapped.config.models[0].columns["stlo"] == "longitude"
    assert mapped.config.models[0].columns["z"] == "depth"
    load_project_data(mapped.config, examples)


def _write_text(directory: Path, name: str, text: str) -> Path:
    path = directory / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("missing-units.toml", "units.depth is required"),
        ("missing-crs.toml", "crs is not declared"),
        ("ambiguous.toml", "non-standard coordinate columns"),
        ("conflict.toml", "conflicts with NetCDF attribute"),
    ],
)
def test_missing_or_conflicting_science_metadata_fails_with_a_specific_diagnostic(
    tmp_path: Path, filename: str, expected: str
) -> None:
    examples = _copy_example(tmp_path, "examples")
    texts = {
        "missing-units.toml": '''[[models]]
path = "data/velocity-table.csv"
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
''',
        "missing-crs.toml": '''[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
depth_positive = "down"
''',
        "ambiguous.toml": '''[[models]]
path = "data/velocity-table-nonstandard.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
''',
        "conflict.toml": '''[[models]]
path = "data/self-described-vs.nc"
representation = "relative"
''',
    }
    config_path = _write_text(examples, filename, texts[filename])
    loaded = load_project_file(config_path)
    assert loaded.config.models[0].resolution_errors
    with pytest.raises(DataValidationError, match=expected):
        load_project_data(loaded.config, examples)


def test_missing_view_means_auto_but_an_explicit_view_table_preserves_cleared_selection(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    explicit = _write_text(
        examples,
        "cleared.toml",
        'version = 1\n\n[view]\ntype = "map"\n\n[[models]]\npath = "data/self-described-vs.nc"\n',
    )
    config = load_project_file(explicit).config
    assert config.view.model is None and config.view.parameter is None
    assert config.map.region == (109.0, 113.0, 29.0, 33.0)
    load_project_data(config, examples)


def test_explicit_region_is_not_replaced_and_model_switch_keeps_it(tmp_path: Path) -> None:
    examples = _copy_example(tmp_path, "examples")
    path = _write_text(
        examples,
        "explicit-region.toml",
        '''[[models]]
path = "data/self-described-vs.nc"
[[models]]
path = "data/phase-period.nc"
[map]
region = [0, 5, 0, 5]
''',
    )
    loaded = load_project_file(path)
    assert loaded.config.map.region == (0.0, 5.0, 0.0, 5.0)
    state = ProjectState(loaded.config, source_path=path)
    assert state.config.map.region == (0.0, 5.0, 0.0, 5.0)
    switched = state.config.model_copy(
        update={
            "view": state.config.view.model_copy(
                update={
                    "model": "phase-period",
                    "parameter": "phase_velocity",
                    "depth": None,
                    "period": 20.0,
                    "mode": "absolute",
                }
            )
        }
    )
    state.update_config(switched)
    assert state.config.map.region == (0.0, 5.0, 0.0, 5.0)
    assert state.data.models[state.config.view.model or ""].level_axis == "period"


def test_same_basename_models_get_deterministic_unique_ids(tmp_path: Path) -> None:
    examples = _copy_example(tmp_path, "examples")
    for directory in ("a", "b"):
        (examples / "data" / directory).mkdir()
        _write_netcdf(examples / "data" / directory / "vs.nc")
    path = _write_text(
        examples,
        "same-name.toml",
        '[[models]]\npath = "data/a/vs.nc"\n\n[[models]]\npath = "data/b/vs.nc"\n',
    )
    first = load_project_file(path).config
    second = load_project_file(path).config
    ids = [model.id for model in first.models]
    assert len(ids) == len(set(ids)) == 2
    assert ids == [model.id for model in second.models]
    assert all(model.name == "vs" for model in first.models)
    assert {model.path for model in first.models} == {"data/a/vs.nc", "data/b/vs.nc"}


def test_multi_model_uses_first_loadable_and_keeps_unresolved_model_as_warning(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    _write_netcdf(examples / "data" / "bad.nc", include_crs=False)
    path = _write_text(
        examples,
        "partial.toml",
        '[[models]]\npath = "data/bad.nc"\n\n[[models]]\npath = "data/good.nc"\n',
    )
    # The second file does not exist yet; copy the valid example under that name.
    shutil.copyfile(examples / "data" / "self-described-vs.nc", examples / "data" / "good.nc")
    loaded = load_project_file(path)
    assert loaded.config.view.model == "good"
    assert loaded.config.models[0].resolution_errors
    assert any("bad" in note for note in loaded.resolution_notes)
    with pytest.raises(DataValidationError, match="bad"):
        load_project_data(loaded.config, examples)
    with TestClient(create_app(loaded.config, source_path=loaded.path)) as client:
        project = client.get("/api/project").json()
        assert [model["id"] for model in project["models"]] == ["good"]
        assert any("bad" in warning for warning in project["warnings"])
        preview = client.post("/api/render/preview")
        assert preview.status_code == 200
        assert preview.json()["metadata"]["scientific"]["model_id"] == "good"
        blocked = client.post(
            "/api/project/save",
            json={"path": str(examples / "must-not-be-written.toml"), "overwrite": True},
        )
        assert blocked.status_code == 422
        assert "unresolved" in blocked.json()["error"]["message"]
        assert not (examples / "must-not-be-written.toml").exists()


def test_explicit_save_then_restart_reproduces_pixels_and_full_effective_config(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    source = examples / "minimal-save.toml"
    shutil.copyfile(EXAMPLES / "seiscanvas-netcdf.toml", source)
    before = source.read_bytes()
    loaded = load_project_file(source)
    first_state = ProjectState(loaded.config, source_path=source)
    first_png = first_state.render_map().png
    # Loading/auto-resolution alone must never rewrite the user's source TOML.
    assert source.read_bytes() == before
    first_state.save_project(None, overwrite=False)
    saved_text = source.read_text(encoding="utf-8")
    assert source.read_bytes() != before
    assert "[[models]]" in saved_text and "model = \"self-described-vs\"" in saved_text
    assert tomllib.loads(saved_text)["map"]["region"] == [109.0, 113.0, 29.0, 33.0]
    assert "resolution_errors" not in saved_text
    # A fresh parse must not need auto-init because the saved file is complete.
    reopened = load_project_file(source)
    assert reopened.config.view == loaded.config.view
    assert reopened.config.map.region == loaded.config.map.region
    assert reopened.config.models[0].units == loaded.config.models[0].units
    assert reopened.resolution_notes == ()
    second_state = ProjectState(reopened.config, source_path=source)
    assert second_state.render_map().png == first_png
    assert project_config_text(reopened.config).strip() == saved_text.strip()


def test_explicit_empty_selection_roundtrip_without_auto_reselect(tmp_path: Path) -> None:
    examples = _copy_example(tmp_path, "examples")
    source = examples / "cleared-saved.toml"
    _write_text(
        examples,
        "cleared-saved.toml",
        'version = 1\n\n[view]\ntype = "map"\n\n[[models]]\npath = "data/self-described-vs.nc"\n',
    )
    loaded = load_project_file(source)
    assert loaded.config.view.model is None
    state = ProjectState(loaded.config, source_path=source)
    state.save_project(None, overwrite=True)
    reopened = load_project_file(source).config
    assert reopened.view.model is None and reopened.view.parameter is None


def test_unknown_field_still_fails_even_in_a_minimal_project(tmp_path: Path) -> None:
    examples = _copy_example(tmp_path, "examples")
    path = _write_text(
        examples,
        "unknown.toml",
        '[[models]]\npath = "data/self-described-vs.nc"\nformt = "netcdf"\n',
    )
    with pytest.raises(ConfigError, match="formt"):
        load_project_file(path)


def test_auto_region_crosses_the_dateline_as_a_continuous_integer_box(tmp_path: Path) -> None:
    examples = _copy_example(tmp_path, "examples")
    lon = [178.0, 179.0, -179.0, -178.0]
    lat = [0.0, 1.0]
    dataset = xr.Dataset(
        {"vs": (("latitude", "longitude"), [[2.5, 2.6, 2.7, 2.8], [2.6, 2.7, 2.8, 2.9]])},
        {"longitude": lon, "latitude": lat},
    )
    dataset["longitude"].attrs = {"standard_name": "longitude", "units": "degrees_east"}
    dataset["latitude"].attrs = {"standard_name": "latitude", "units": "degrees_north"}
    dataset["vs"].attrs = {"units": "km/s", "representation": "absolute"}
    dataset.attrs["crs"] = "EPSG:4326"
    dataset.to_netcdf(examples / "data" / "dateline.nc")
    path = _write_text(examples, "dateline.toml", '[[models]]\npath = "data/dateline.nc"\n')
    config = load_project_file(path).config
    assert config.view.model == "dateline"
    assert config.map.region == (177.0, 183.0, -1.0, 2.0)
    data = load_project_data(config, examples)
    assert data.models["dateline"].provenance.longitude_branch == (178.0, 182.0)


def test_missing_depth_sign_is_unresolved_but_missing_datum_allows_plain_map(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    dataset = xr.open_dataset(examples / "data" / "self-described-vs.nc").load()
    dataset["depth"].attrs.pop("positive")
    dataset.to_netcdf(examples / "data" / "missing-positive.nc")
    path = _write_text(
        examples,
        "missing-positive.toml",
        '[[models]]\npath = "data/missing-positive.nc"\n',
    )
    loaded = load_project_file(path)
    assert any("depth_positive" in error for error in loaded.config.models[0].resolution_errors)
    with pytest.raises(DataValidationError, match="depth_positive"):
        load_project_data(loaded.config, examples)

    dataset = xr.open_dataset(examples / "data" / "self-described-vs.nc").load()
    dataset["depth"].attrs.pop("depth_datum")
    dataset.to_netcdf(examples / "data" / "no-datum.nc")
    path = _write_text(examples, "no-datum.toml", '[[models]]\npath = "data/no-datum.nc"\n')
    loaded = load_project_file(path)
    assert loaded.config.models[0].depth_datum == "unspecified"
    assert not loaded.config.models[0].resolution_errors
    assert ProjectState(loaded.config, source_path=path).render_map().png


def test_explicit_station_hull_binds_the_sole_station_layer_but_not_ambiguous_ones(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    base = (examples / "seiscanvas-multi.toml").read_text(encoding="utf-8")
    path = _write_text(examples, "station-hull.toml", base + '\n[mask]\nmethod = "station_hull"\n')
    loaded = load_project_file(path)
    assert loaded.config.mask.stations == "station-stations"
    assert any("sole station layer" in note for note in loaded.resolution_notes)
    assert ProjectState(loaded.config, source_path=path).render_map().png

    two = base.replace(
        '[[layers]]\ntype = "station"\npath = "data/stations.csv"',
        '[[layers]]\ntype = "station"\npath = "data/stations.csv"\n\n'
        '[[layers]]\ntype = "station"\npath = "data/stations.csv"',
    )
    twin = _write_text(examples, "station-hull-two.toml", two + '\n[mask]\nmethod = "station_hull"\n')
    loaded_twin = load_project_file(twin)
    assert loaded_twin.config.mask.stations is None
    assert len({layer.id for layer in loaded_twin.config.layers if layer.type == "station"}) == 2


def test_legacy_full_table_model_without_delimiter_detects_comma_without_other_resolution(
    tmp_path: Path,
) -> None:
    examples = _copy_example(tmp_path, "examples")
    path = _write_text(
        examples,
        "legacy-table.toml",
        'version = 1\n\n[map]\nregion = [109, 113, 29, 33]\n\n'
        '[view]\ntype = "map"\nmodel = "vt"\nparameter = "vs"\ndepth = 100\n'
        'mode = "absolute"\n\n[[models]]\nid = "vt"\nname = "VT"\n'
        'path = "data/velocity-table.csv"\nformat = "table"\nheader = true\n'
        'units = { depth = "km", vs = "km/s" }\nrepresentation = "absolute"\n',
    )
    config = load_project_file(path).config
    assert config.models[0].delimiter == "comma"
    assert config.models[0].header is True
    assert config.models[0].columns is None
    # Legacy-complete shape keeps the old explicit-schema defaults.  This is
    # specifically a full document (version + view + region), not id/name-based.
    assert config.models[0].crs == "EPSG:4326"
    assert config.models[0].depth_positive == "down"
    assert load_project_data(config, examples)


@pytest.mark.parametrize("missing", ["units", "crs", "depth_positive", "representation"])
def test_explicit_ids_names_and_version_cannot_bypass_required_science_metadata(
    tmp_path: Path, missing: str
) -> None:
    examples = _copy_example(tmp_path, "examples")
    fields = {
        "units": 'units = { depth = "km", vs = "km/s" }',
        "representation": 'representation = "absolute"',
        "crs": 'crs = "EPSG:4326"',
        "depth_positive": 'depth_positive = "down"',
    }
    lines = [
        "version = 1",
        "[[models]]",
        'id = "explicit-name"',
        'name = "Explicit id and name"',
        'path = "data/velocity-table.csv"',
        'format = "table"',
        "header = true",
        fields["units"],
        fields["representation"],
        fields["crs"],
        fields["depth_positive"],
    ]
    # Remove exactly the requested key while retaining every other declaration.
    lines = [line for line in lines if line != fields[missing]]
    config_path = _write_text(examples, f"bypass-{missing}.toml", "\n".join(lines) + "\n")
    loaded = load_project_file(config_path)
    assert loaded.config.models[0].resolution_errors
    with pytest.raises(DataValidationError, match=missing):
        load_project_data(loaded.config, examples)
