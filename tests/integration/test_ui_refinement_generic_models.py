from __future__ import annotations

import tomllib
from pathlib import Path

import numpy as np

from seiscanvas.io.registry import load_project_data, validate_project_data
from seiscanvas.project.config import default_config_text
from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.engine import prepare_map_data

SYNTHETIC_DIR = "tests/fixtures/synthetic"


def _write_renamed_csv(source: Path, target: Path, header: str) -> None:
    lines = source.read_text(encoding="utf-8").splitlines()
    lines[0] = header
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _base_data() -> dict:
    return tomllib.loads(default_config_text())


def _generic_model(config_id: str, path: str, columns: list[str], units: dict[str, str]) -> dict:
    return {
        "id": config_id,
        "name": f"User-named model {config_id}",
        "path": path,
        "format": "table",
        "header": True,
        "delimiter": "comma",
        "columns": columns,
        "units": units,
        "topology": "auto",
        "representation": "absolute",
    }


def test_ant_named_period_model_uses_coordinate_capability_not_a_method_name(
    repo_root: Path, tmp_path: Path
) -> None:
    """Synthetic data with arbitrary `c` column, mapped explicitly, behaves as a period model."""

    synthetic = repo_root / SYNTHETIC_DIR
    _write_renamed_csv(
        synthetic / "data" / "tpwt" / "combined.csv",
        tmp_path / "ant-phase.csv",
        "lon,lat,period,c",
    )
    data = _base_data()
    data["layers"] = []
    data["map"]["region"] = [169, 181, -44, -33]
    data["view"] = {
        "type": "map",
        "model": "ant-rayleigh-synthetic",
        "parameter": "phase_velocity",
        "period": 40,
        "mode": "absolute",
    }
    data["models"] = [
        _generic_model(
            "ant-rayleigh-synthetic",
            "ant-phase.csv",
            ["longitude", "latitude", "period", "phase_velocity"],
            {"period": "s", "phase_velocity": "km/s"},
        )
    ]
    config = ProjectConfig.model_validate(data)
    loaded = load_project_data(config, tmp_path)
    validate_project_data(config, loaded)
    model = loaded.models["ant-rayleigh-synthetic"]
    assert model.level_axis == "period"
    assert model.variable_names == ("phase_velocity",)
    assert list(model.level_values) == [float(value) for value in range(10, 121, 10)]
    assert model.dataset["phase_velocity"].shape == (12, 21, 23)

    original_config = ProjectConfig.model_validate(
        {**_base_data(), "layers": []}
    )
    # The data values are a pure re-label of the supplied synthetic period field;
    # no values or units were changed in the comparison below.
    reference_lines = (synthetic / "data" / "tpwt" / "combined.csv").read_text(
        encoding="utf-8"
    ).splitlines()[1:]
    generic_lines = (tmp_path / "ant-phase.csv").read_text(encoding="utf-8").splitlines()[1:]
    assert [line.split(",")[-1] for line in reference_lines] == [
        line.split(",")[-1] for line in generic_lines
    ]

    prep = prepare_map_data(config, loaded, tmp_path)
    assert prep.level_axis == "period"
    assert prep.level == 40
    assert prep.level_interpolated is False
    assert prep.variable == "phase_velocity"
    assert np.isfinite(prep.values).any()
    assert original_config.models == ()  # default config does not predefine method-named models


def test_arbitrary_depth_and_2d_model_names_and_same_type_double_models(
    repo_root: Path, tmp_path: Path
) -> None:
    synthetic = repo_root / SYNTHETIC_DIR
    _write_renamed_csv(synthetic / "data" / "fft.csv", tmp_path / "generic-depth.csv", "lon,lat,z,p,s")
    _write_renamed_csv(
        synthetic / "data" / "controls" / "hole.csv", tmp_path / "generic-2d.csv", "lon,lat,field"
    )
    data = _base_data()
    data["layers"] = []
    data["view"] = {
        "type": "map",
        "model": "arbitrary-depth-b",
        "parameter": "wave_speed",
        "depth": 250,
        "mode": "absolute",
    }
    depth_model = _generic_model(
        "arbitrary-depth-b",
        "generic-depth.csv",
        ["longitude", "latitude", "depth", "p", "wave_speed"],
        {"depth": "km", "p": "km/s", "wave_speed": "km/s"},
    )
    depth_model["name"] = "My completely arbitrary depth model"
    twin = {**depth_model, "id": "arbitrary-depth-a", "name": "Another depth model"}
    planar_model = _generic_model(
        "plain-2d-field",
        "generic-2d.csv",
        ["longitude", "latitude", "anomaly"],
        {"anomaly": "km/s"},
    )
    planar_model["name"] = "Plain 2-D field"
    data["models"] = [twin, depth_model, planar_model]
    config = ProjectConfig.model_validate(data)
    loaded = load_project_data(config, tmp_path)
    validate_project_data(config, loaded)
    assert loaded.models["arbitrary-depth-a"].level_axis == "depth"
    assert loaded.models["arbitrary-depth-b"].level_axis == "depth"
    assert loaded.models["plain-2d-field"].level_axis is None
    prep = prepare_map_data(config, loaded, tmp_path)
    assert prep.level_axis == "depth"
    assert prep.level == 250
    assert prep.variable == "wave_speed"

    plane_config = config.model_copy(
        update={
            "view": config.view.model_copy(
                update={"model": "plain-2d-field", "parameter": "anomaly", "depth": None}
            )
        }
    )
    plane = prepare_map_data(plane_config, loaded, tmp_path)
    assert plane.level_axis is None
    assert plane.variable == "anomaly"
    assert np.isnan(plane.values).any() and np.isfinite(plane.values).any()
