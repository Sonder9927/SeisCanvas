from __future__ import annotations

import tomllib

import pytest
from pydantic import ValidationError

from seiscanvas.project.config import ConfigError, default_config_text, parse_project_text
from seiscanvas.project.schema import ProjectConfig


def _base() -> dict:
    return tomllib.loads(default_config_text())


def _model(**overrides) -> dict:
    model = {
        "id": "mcmc-vs",
        "name": "Shear-wave velocity",
        "path": "data/vs.dat",
        "format": "table",
        "header": False,
        "delimiter": "whitespace",
        "columns": ["longitude", "latitude", "depth", "vs"],
        "crs": "EPSG:4326",
        "units": {"depth": "km", "vs": "km/s"},
        "depth_positive": "down",
        "depth_datum": "sea_level",
        "representation": "absolute",
        "reference": {
            "method": "horizontal_mean",
            "region": "auto",
            "weighting": "area_weighted",
            "stations": "stations",
        },
    }
    model.update(overrides)
    return model


def _station_layer() -> dict:
    return {
        "id": "stations",
        "type": "station",
        "path": "data/stations.csv",
        "visible": False,
        "header": True,
    }


def test_stage0_default_project_remains_valid_after_stage1_schema_extension() -> None:
    config = parse_project_text(default_config_text())
    assert config.models == ()
    assert config.section is None
    assert config.view.model is None
    assert config.layers[0].type == "ocean"
    assert {layer.type for layer in config.layers} >= {"coastline", "topography", "boundary"}


def test_design_model_section_and_period_files_are_structurally_accepted() -> None:
    data = _base()
    data["layers"] = [_station_layer()]
    data["models"] = [
        _model(),
        {
            "id": "rayleigh",
            "name": "Rayleigh phase velocity",
            "format": "table",
            "header": False,
            "columns": ["longitude", "latitude", "phase_velocity"],
            "units": {"period": "s", "phase_velocity": "km/s"},
            "representation": "absolute",
            "files": [{"path": "data/rayleigh/f010.dat", "period": 10}],
        },
    ]
    data["view"] = {
        "type": "map",
        "model": "mcmc-vs",
        "parameter": "vs",
        "depth": 100,
        "mode": "relative",
    }
    data["section"] = {
        "start": [110.0, 33.0],
        "end": [115.0, 36.0],
        "depth_range": [0, 200],
    }
    data["colormap"] = {
        "name": "RdBu",
        "reverse": False,
        "range_mode": "fixed",
        "range": [-5.0, 5.0],
        "center": 0.0,
        "symmetric": True,
        "scope": "current_slice",
    }
    config = ProjectConfig.model_validate(data)
    assert [model.id for model in config.models] == ["mcmc-vs", "rayleigh"]
    assert config.models[1].files[0].period == 10.0
    assert config.models[0].reference is not None
    assert config.models[0].reference.region == "auto"
    assert config.models[0].reference.stations == "stations"
    assert config.layers[0].type == "station"
    assert config.view.model == "mcmc-vs" and config.view.depth == 100
    assert config.section is not None and config.section.samples == 201


def test_model_requires_exactly_one_of_path_or_files() -> None:
    data = _base()
    data["models"] = [_model()]
    data["models"][0]["files"] = [{"path": "other.dat", "period": 10}]
    with pytest.raises(ValidationError, match="exactly one of path or files"):
        ProjectConfig.model_validate(data)
    missing = _model()
    missing.pop("path")
    data["models"] = [missing]
    with pytest.raises(ValidationError, match="exactly one of path or files"):
        ProjectConfig.model_validate(data)


def test_per_model_files_reject_mixed_or_duplicate_levels() -> None:
    data = _base()
    model = _model()
    model.pop("path")
    model["files"] = [
        {"path": "a.dat", "period": 10},
        {"path": "b.dat", "period": 10},
    ]
    data["models"] = [model]
    with pytest.raises(ValidationError, match="duplicate period"):
        ProjectConfig.model_validate(data)
    model["files"] = [{"path": "a.dat", "period": 10, "depth": 5}]
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)
    model["files"] = [{"path": "a.dat", "period": 10}, {"path": "b.dat", "depth": 5}]
    with pytest.raises(ValidationError, match="cannot mix"):
        ProjectConfig.model_validate(data)


def test_model_and_layer_ids_are_unique_and_references_must_resolve() -> None:
    data = _base()
    data["layers"] = [_station_layer()]
    data["models"] = [_model(), _model()]
    with pytest.raises(ValidationError, match="ids must be unique"):
        ProjectConfig.model_validate(data)
    data = _base()
    data["layers"] = [_station_layer()]
    data["models"] = [_model(id="vs", reference={"stations": "missing", "region": "auto"})]
    # The view model id was "mcmc-vs"; we removed it, so first check the
    # stations reference by giving a valid view-free config.
    with pytest.raises(ValidationError, match="unknown layer|unknown model"):
        ProjectConfig.model_validate(data)
    data["view"] = {}
    with pytest.raises(ValidationError, match="unknown layer"):
        ProjectConfig.model_validate(data)
    model = _model(id="vs")
    model["reference"] = {"stations": "topography", "region": "auto"}
    data["models"] = [model]
    data["layers"] = [
        {"id": "topography", "type": "topography", "source": "auto"},
        _station_layer(),
    ]
    with pytest.raises(ValidationError, match="station layer"):
        ProjectConfig.model_validate(data)
    data["view"] = {"model": "unknown", "parameter": "vs"}
    with pytest.raises(ValidationError, match="unknown model"):
        ProjectConfig.model_validate(data)


def test_reference_settings_validate_region_and_explicit_sources() -> None:
    data = _base()
    data["layers"] = [_station_layer()]
    model = _model()
    model["reference"] = {"region": "station_hull"}
    data["models"] = [model]
    with pytest.raises(ValidationError, match="requires reference.stations"):
        ProjectConfig.model_validate(data)
    model["reference"] = {"method": "explicit"}
    with pytest.raises(ValidationError, match="exactly one"):
        ProjectConfig.model_validate(data)
    model["reference"] = {"method": "horizontal_mean", "value": 4.0}
    with pytest.raises(ValidationError, match="only valid"):
        ProjectConfig.model_validate(data)
    model["reference"] = {
        "method": "explicit",
        "values": [{"level": 0.0, "value": 4.0}, {"level": 0.0, "value": 4.2}],
    }
    with pytest.raises(ValidationError, match="unique"):
        ProjectConfig.model_validate(data)
    model["reference"] = {"method": "explicit", "value": 4.0}
    validated = ProjectConfig.model_validate(data)
    assert validated.models[0].reference.value == 4.0


def test_view_parameter_requires_model_and_depth_period_are_conditional() -> None:
    data = _base()
    data["layers"] = [_station_layer()]
    data["models"] = [_model()]
    data["view"] = {"parameter": "vs"}
    with pytest.raises(ValidationError, match="together"):
        ProjectConfig.model_validate(data)
    data["view"] = {"model": "mcmc-vs", "parameter": "vs", "depth": 100, "period": 10}
    with pytest.raises(ValidationError, match="cannot both"):
        ProjectConfig.model_validate(data)
    # Depth is positive downward, so a level above the chosen datum is a
    # legitimate negative internal depth (for example after depth_positive=up).
    data["view"] = {"model": "mcmc-vs", "parameter": "vs", "depth": -1}
    assert ProjectConfig.model_validate(data).view.depth == -1.0
    data["view"] = {"model": "mcmc-vs", "parameter": "vs", "period": 0}
    with pytest.raises(ValidationError, match="positive"):
        ProjectConfig.model_validate(data)


def test_section_and_colormap_constraints() -> None:
    data = _base()
    data["section"] = {"start": [110.0, 33.0], "end": [110.0, 33.0]}
    with pytest.raises(ValidationError, match="different"):
        ProjectConfig.model_validate(data)
    data["section"] = {
        "start": [110.0, 33.0],
        "end": [115.0, 36.0],
        "depth_range": [200.0, 0.0],
    }
    with pytest.raises(ValidationError, match="lower < upper"):
        ProjectConfig.model_validate(data)
    data.pop("section")
    data["colormap"] = {"range_mode": "fixed"}
    with pytest.raises(ValidationError, match="range"):
        ProjectConfig.model_validate(data)
    data["colormap"] = {"range_mode": "auto", "range": [-1, 1]}
    with pytest.raises(ValidationError, match="only valid"):
        ProjectConfig.model_validate(data)
    data["colormap"] = {"range_mode": "fixed", "range": [1, 1]}
    with pytest.raises(ValidationError, match="lower < upper"):
        ProjectConfig.model_validate(data)


def test_extrapolation_is_not_permitted_in_v010_config() -> None:
    data = _base()
    data["interpolation"]["extrapolate"] = True
    with pytest.raises(ValidationError, match="not supported"):
        ProjectConfig.model_validate(data)


def test_station_layer_and_unknown_layer_types() -> None:
    data = _base()
    data["layers"] = [_station_layer()]
    config = ProjectConfig.model_validate(data)
    assert config.layers[0].type == "station"
    # Fault and earthquake layers are supported Stage 2 user layers.
    data["layers"] = [{"id": "faults", "type": "fault", "path": "x.dxt"}]
    assert ProjectConfig.model_validate(data).layers[0].type == "fault"
    data["layers"] = [{"id": "earthquakes", "type": "earthquake", "path": "x.csv"}]
    assert ProjectConfig.model_validate(data).layers[0].type == "earthquake"
    data["layers"] = [{"id": "faults", "type": "subduction", "path": "x"}]
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)


def test_parse_project_text_wraps_stage1_validation_errors() -> None:
    text = (
        default_config_text()
        + '\n[[models]]\nid = "x"\nname = "x"\npath = "x.dat"\n'
        + '[[models.files]]\npath = "y.dat"\nperiod = 10\n'
    )
    with pytest.raises(ConfigError, match="models"):
        parse_project_text(text)
