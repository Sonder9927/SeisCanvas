from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from seiscanvas.cli import app as cli_app
from seiscanvas.core.errors import DataValidationError
from seiscanvas.core.reference import ReferenceSpec, compute_reference
from seiscanvas.io.registry import load_project_data, validate_project_data
from seiscanvas.io.stations import load_station_layer
from seiscanvas.project.config import default_config_text, load_project_file
from seiscanvas.project.schema import StationLayer

runner = CliRunner()


def _write_fixture(directory: Path) -> Path:
    (directory / "model.dat").write_text("0 0 4\n1 0 5\n0 1 6\n1 1 7\n", encoding="utf-8")
    (directory / "stations.csv").write_text(
        "net,sta,lon,lat,elev\nXX,AAA,0.0,0.0,120\nXX,BBB,1.0,0.0,-25\nXX,CCC,0.5,1.0,300\n",
        encoding="utf-8",
    )
    config = (
        default_config_text()
        + "\n"
        + '[[layers]]\nid = "stations"\ntype = "station"\n'
        + 'path = "stations.csv"\nvisible = false\nheader = true\n'
        + '[[models]]\nid = "velocity"\nname = "Velocity"\n'
        + 'path = "model.dat"\nformat = "table"\nheader = false\n'
        + 'columns = ["lon", "lat", "vs"]\nunits = { vs = "km/s" }\n'
        + 'representation = "absolute"\ntopology = "grid"\n'
        + '[models.reference]\nmethod = "horizontal_mean"\n'
        + 'region = "auto"\nweighting = "area_weighted"\nstations = "stations"\n'
    )
    path = directory / "seiscanvas.toml"
    path.write_text(config, encoding="utf-8")
    return path


def test_station_csv_with_text_identity_columns_loads_without_numeric_coercion(
    tmp_path: Path,
) -> None:
    _write_fixture(tmp_path)
    layer = StationLayer(id="stations", path="stations.csv", header=True, visible=False)
    loaded = load_station_layer(layer, tmp_path)
    assert [station.station for station in loaded.stations] == ["AAA", "BBB", "CCC"]
    assert [station.network for station in loaded.stations] == ["XX", "XX", "XX"]
    assert [station.elevation_m for station in loaded.stations] == [120.0, -25.0, 300.0]
    assert loaded.source_path == str((tmp_path / "stations.csv").resolve())


def test_project_data_loads_relative_paths_models_and_station_layers(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    loaded = load_project_file(path)
    data = load_project_data(loaded.config, loaded.path.parent)
    assert set(data.models) == {"velocity"}
    assert set(data.stations) == {"stations"}
    model = data.models["velocity"]
    assert model.dataset["vs"].shape == (2, 2)
    assert [station.station for station in data.stations["stations"].stations] == [
        "AAA",
        "BBB",
        "CCC",
    ]
    warnings = validate_project_data(loaded.config, data)
    assert warnings == ()
    reference = compute_reference(
        model,
        "vs",
        ReferenceSpec.from_settings(loaded.config.models[0].reference),
        stations=data.stations["stations"],
    )
    assert reference.region_used == "station_hull"
    assert "XX.AAA" in reference.station_ids
    assert reference.station_layer == "stations"


def test_cli_validate_loads_data_modes_and_units_for_nonempty_projects(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    result = runner.invoke(cli_app, ["validate", str(path)])
    assert result.exit_code == 0, result.output
    assert "Project is valid" in result.output
    assert "models=1" in result.output

    # Missing referenced data must fail validate, not wait until render.
    (tmp_path / "model.dat").unlink()
    missing = runner.invoke(cli_app, ["validate", str(path)])
    assert missing.exit_code == 1
    assert "Project data validation failed" in missing.output
    assert "does not exist" in missing.output


def test_validate_reports_unknown_view_parameter_and_unknown_representation(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    text = path.read_text(encoding="utf-8").replace(
        'representation = "absolute"', 'representation = "unknown"'
    )
    text = text.replace(
        '[view]\ntype = "map"\n',
        '[view]\ntype = "map"\nmodel = "velocity"\nparameter = "vs"\nmode = "relative"\n',
    )
    path.write_text(text, encoding="utf-8")
    loaded = load_project_file(path)
    data = load_project_data(loaded.config, path.parent)
    warnings = validate_project_data(loaded.config, data)
    assert any("unknown representation" in warning for warning in warnings)

    text = path.read_text(encoding="utf-8").replace('parameter = "vs"', 'parameter = "nope"')
    path.write_text(text, encoding="utf-8")
    loaded = load_project_file(path)
    data = load_project_data(loaded.config, path.parent)
    with pytest.raises(DataValidationError, match="view.parameter"):
        validate_project_data(loaded.config, data)

    # Absolute variable in relative mode without any reference policy warns.
    path2 = _write_fixture(tmp_path)
    text = path2.read_text(encoding="utf-8")
    text = text.replace(
        '[view]\ntype = "map"\n',
        '[view]\ntype = "map"\nmodel = "velocity"\nparameter = "vs"\nmode = "relative"\n',
    )
    text = text.split("[models.reference]\n", 1)[0]
    path2.write_text(text, encoding="utf-8")
    loaded = load_project_file(path2)
    data = load_project_data(loaded.config, path2.parent)
    warnings = validate_project_data(loaded.config, data)
    assert any("no configured reference" in warning for warning in warnings)


def test_missing_station_file_is_reported_by_validation(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    (tmp_path / "stations.csv").unlink()
    loaded = load_project_file(path)
    with pytest.raises(DataValidationError, match="station layer"):
        load_project_data(loaded.config, path.parent)
    result = runner.invoke(cli_app, ["validate", str(path)])
    assert result.exit_code == 1
    assert "Project data validation failed" in result.output
