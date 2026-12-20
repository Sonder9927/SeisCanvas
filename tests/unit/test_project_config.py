from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from seiscanvas.project.config import (
    ConfigError,
    default_config_text,
    default_project_config,
    load_project_file,
    parse_project_text,
)
from seiscanvas.project.schema import (
    BoundaryLayer,
    CoastlineLayer,
    FaultLayer,
    LakeLayer,
    ProjectConfig,
)


def _default_data() -> dict:
    return tomllib.loads(default_config_text())


def test_defaults_match_the_design_baseline_exactly() -> None:
    config = default_project_config()

    assert config.version == 1
    assert config.project.name == "Untitled"
    assert config.map.region == (107.0, 117.0, 30.0, 40.0)
    assert config.map.projection == "mercator"
    assert config.view.type == "map"
    assert config.colormap.name == "RdBu"
    assert config.colormap.reverse is False
    assert config.colormap.range_mode == "auto"
    assert config.colormap.scope == "current_slice"
    assert config.colormap.symmetric == "auto"
    assert config.interpolation.method == "linear"
    assert config.interpolation.spacing == "auto"
    assert config.interpolation.extrapolate is False
    assert config.smoothing.enabled is False
    assert config.mask.method == "auto"
    assert config.style.font_family == "Helvetica"
    assert config.style.font_size == 9.0
    assert config.style.axis_label_size == 9.0
    assert config.style.tick_label_size == 8.0
    assert config.style.colorbar_label_size == 9.0
    assert config.style.colorbar_tick_size == 8.0
    assert config.style.annotation_size == 8.0
    assert config.style.title_size == 10.0
    assert config.style.axis_line_width == 0.8
    assert config.style.major_tick_width == 0.6
    assert config.style.background == "white"
    assert config.layout.width_cm == 18.0
    assert config.layout.width_unit == "cm"
    assert config.layout.aspect == "auto"
    assert config.export.directory == "figures"
    assert config.export.format == "pdf"
    assert config.export.dpi == 300
    assert [(layer.id, layer.type, layer.source, layer.visible) for layer in config.layers] == [
        ("ocean", "ocean", "auto", True),
        ("land", "land", "auto", True),
        ("lake", "lake", "auto", True),
        ("coastline", "coastline", "auto", True),
        ("boundary_country", "boundary", "auto", False),
        ("boundary_admin1", "boundary", "auto", False),
        ("topography", "topography", "auto", False),
    ]
    assert all(layer.resolution == "50m" for layer in config.layers if hasattr(layer, "resolution"))
    assert next(layer for layer in config.layers if layer.type == "coastline").resolution == "50m"


def test_packaged_template_reparses_to_the_code_defaults() -> None:
    assert parse_project_text(default_config_text()) == default_project_config()
    assert ProjectConfig(version=1) == default_project_config()
    assert default_config_text().endswith("\n")


def test_terrain_defaults_to_light_grey_and_faults_to_black() -> None:
    topography = next(
        layer for layer in default_project_config().layers if layer.type == "topography"
    )
    assert topography.colormap == "Greys"
    assert topography.hillshade is True
    assert FaultLayer(id="faults", path="faults.dat").color == "#000000"


def test_geographic_line_defaults_form_the_canonical_hierarchy() -> None:
    layers = {layer.id: layer for layer in default_project_config().layers}
    assert (layers["coastline"].color, layers["coastline"].linewidth, layers["coastline"].linestyle) == (
        "#454545", 0.5, "solid"
    )
    assert (layers["boundary_country"].color, layers["boundary_country"].linewidth, layers["boundary_country"].linestyle) == (
        "#777777", 0.35, "dashed"
    )
    assert (layers["boundary_admin1"].color, layers["boundary_admin1"].linewidth, layers["boundary_admin1"].linestyle) == (
        "#999999", 0.25, "dashed"
    )
    lake = layers["lake"]
    assert (lake.edgecolor, lake.linewidth, lake.linestyle) == ("#808080", 0.3, "solid")
    fault = FaultLayer(id="faults", path="faults.dat")
    assert (fault.color, fault.linewidth, fault.linestyle, fault.halo) == (
        "#000000", 0.85, "solid", False
    )
    assert layers["topography"].colormap == "Greys"
    assert layers["topography"].hillshade is True


def test_geographic_style_explicit_values_are_never_overridden() -> None:
    admin1 = BoundaryLayer(
        id="admin1", admin_level="admin1",
        color="#123456", linewidth=2.5, linestyle="solid",
    )
    assert (admin1.color, admin1.linewidth, admin1.linestyle) == ("#123456", 2.5, "solid")
    override = BoundaryLayer(id="country", admin_level="country", color="#abcdef")
    assert override.color == "#abcdef"
    assert override.linewidth == 0.35 and override.linestyle == "dashed"
    lake = LakeLayer(id="lake", color="#eeeeee", edgecolor="#111111", linewidth=1.1, linestyle="dotted")
    assert (lake.color, lake.edgecolor, lake.linewidth, lake.linestyle) == (
        "#eeeeee", "#111111", 1.1, "dotted"
    )
    coast = CoastlineLayer(id="coast", color="#010203", linewidth=1.2, linestyle="dotted")
    assert (coast.color, coast.linewidth, coast.linestyle) == ("#010203", 1.2, "dotted")
    fault = FaultLayer(id="faults", path="faults.dat", linewidth=1.4, linestyle="dotted", halo=True)
    assert (fault.linewidth, fault.linestyle, fault.halo) == (1.4, "dotted", True)


@pytest.mark.parametrize(
    ("region", "message"),
    [
        ([117, 107, 30, 40], "west < east"),
        ([107, 117, 40, 30], "south < north"),
        ([107, 117, 30, 90], "latitude"),
        ([107, 117, -90, 40], "latitude"),
        ([0, 361, -10, 10], "[-360, 360]"),
        ([107, 107, 30, 40], "west < east"),
        ([0, 360.1, 0, 10], "[-360, 360]"),
    ],
)
def test_rejects_invalid_map_regions(region: list[float], message: str) -> None:
    data = _default_data()
    data["map"]["region"] = region
    with pytest.raises(ValidationError, match=message):
        ProjectConfig.model_validate(data)


def test_accepts_the_dateline_branch_and_other_supported_empty_project_values() -> None:
    data = _default_data()
    data["map"]["region"] = [169, 181, -44, -33]
    data["layout"]["width_cm"] = 12
    data["style"]["font_family"] = "DejaVu Sans"
    data["layers"] = []
    config = ProjectConfig.model_validate(data)
    assert config.map.region == (169.0, 181.0, -44.0, -33.0)
    assert config.layout.width_cm == 12.0
    assert config.layers == ()


def test_rejects_duplicate_layer_ids() -> None:
    data = _default_data()
    data["layers"][1]["id"] = data["layers"][0]["id"]
    with pytest.raises(ValidationError, match="layer ids must be unique"):
        ProjectConfig.model_validate(data)


def test_rejects_unknown_fields_and_values() -> None:
    data = _default_data()
    data["project"]["colour"] = "red"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ProjectConfig.model_validate(data)

    data = _default_data()
    data["map"]["projection"] = "mollweide"
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)

    data = _default_data()
    data["style"]["font_size"] = 100
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)

    data = _default_data()
    data["layout"]["width_cm"] = 1
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)

    data = _default_data()
    data["layers"][0]["type"] = "fault"
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)

    data = _default_data()
    data["interpolation"]["spacing"] = -2
    with pytest.raises(ValidationError, match="spacing"):
        ProjectConfig.model_validate(data)


@pytest.mark.parametrize("version", [0, 2, 99])
def test_rejects_unknown_schema_versions(version: int) -> None:
    data = _default_data()
    data["version"] = version
    with pytest.raises(ValidationError, match="version"):
        ProjectConfig.model_validate(data)


def test_omitted_schema_version_defaults_to_v1() -> None:
    assert parse_project_text('[project]\nname = "Untitled"\n').version == 1


def test_reports_toml_syntax_errors_and_does_not_hide_the_location() -> None:
    with pytest.raises(ConfigError, match="TOML syntax error") as caught:
        parse_project_text("version = 1\nnot closed = [\n")
    assert "line 2" in str(caught.value).lower()


def test_stage1_accepts_an_explicitly_interpreted_model_section() -> None:
    text = (
        'version = 1\n\n[[models]]\nid = "vs"\nname = "Vs"\npath = "data/vs.dat"\n'
        'format = "table"\ncolumns = ["lon", "lat", "vs"]\n'
        'units = { vs = "km/s" }\nrepresentation = "absolute"\n'
    )
    config = parse_project_text(text)
    assert config.models[0].id == "vs"
    assert config.models[0].columns == ["lon", "lat", "vs"]
    assert config.models[0].representation == "absolute"


def test_validation_error_lists_the_field_location() -> None:
    with pytest.raises(ConfigError) as caught:
        parse_project_text(
            default_config_text().replace(
                "region = [107, 117, 30, 40]", "region = [117, 107, 30, 40]"
            )
        )
    assert "map.region" in str(caught.value)


def test_load_project_file_reads_utf8_and_resolves_its_path(tmp_path: Path) -> None:
    path = tmp_path / "project.toml"
    path.write_text(default_config_text(), encoding="utf-8")
    loaded = load_project_file(path)
    assert loaded.config == default_project_config()
    assert loaded.path == path.resolve()
    assert loaded.unsaved is False


def test_load_project_file_reports_missing_directory_and_non_utf8(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        load_project_file(tmp_path / "missing.toml")
    with pytest.raises(ConfigError, match="is a directory"):
        load_project_file(tmp_path)
    bad = tmp_path / "bad.toml"
    bad.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_project_file(bad)


def test_config_is_immutable_so_rendering_cannot_mutate_the_loaded_project() -> None:
    config = default_project_config()
    with pytest.raises(ValidationError):
        config.map.region = (0.0, 1.0, 0.0, 1.0)
    data = _default_data()
    data["view"]["model"] = "not-yet-supported"
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)
    # Deep copying the raw dict is independent of the frozen model.
    copied = copy.deepcopy(data)
    copied["view"].pop("model")
    assert ProjectConfig.model_validate(copied).view.type == "map"
