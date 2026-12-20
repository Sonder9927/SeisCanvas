from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from seiscanvas.project.config import load_project_file
from seiscanvas.render.engine import render_export_bytes
from seiscanvas.server.app import create_app
from seiscanvas.server.state import ProjectState

EXAMPLES = ("phase_velocity", "velocity_3d", "moho_section")


def _loaded(repo_root: Path, name: str):
    loaded = load_project_file(repo_root / "examples" / name / "seiscanvas.toml")
    assert loaded.path is not None
    return loaded


def test_examples_directory_contains_only_the_three_curated_projects(repo_root: Path) -> None:
    examples = repo_root / "examples"
    assert sorted(item.name for item in examples.iterdir() if item.is_dir()) == [
        "moho_section",
        "phase_velocity",
        "velocity_3d",
    ]
    assert (examples / "README.md").is_file()
    for name in EXAMPLES:
        project = examples / name
        assert (project / "README.md").is_file()
        assert (project / "seiscanvas.toml").is_file()
        assert sum(path.stat().st_size for path in project.rglob("*") if path.is_file()) < 100_000


def test_curated_examples_validate_and_render_maps(repo_root: Path) -> None:
    seen: set[str] = set()
    for name in EXAMPLES:
        loaded = _loaded(repo_root, name)
        state = ProjectState(loaded.config, source_path=loaded.path)
        rendered = state.render_map()
        assert rendered.metadata.scientific is not None
        assert rendered.metadata.image.width_px > 0
        assert len(rendered.png) > 1_000
        seen.add(rendered.metadata.scientific.model_id)
        with TestClient(create_app(loaded.config, source_path=loaded.path, auto_terrain=False)) as client:
            response = client.post("/api/render/preview")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["metadata"]["scientific"]["variable"]
            assert client.get(body["image_url"]).status_code == 200
    assert seen == {"phase_velocity", "velocity_3d", "velocity"}


def test_phase_velocity_example_exposes_period_axis(repo_root: Path) -> None:
    loaded = _loaded(repo_root, "phase_velocity")
    config = loaded.config
    assert config.view.type == "map"
    assert config.view.model == "phase_velocity"
    assert config.view.parameter == "phase_velocity"
    assert config.view.period == 30.0
    assert config.view.depth is None
    assert config.section is None
    rendered = ProjectState(config, source_path=loaded.path).render_map()
    scientific = rendered.metadata.scientific
    assert scientific is not None
    assert scientific.level_axis == "period"
    assert scientific.level == 30.0
    assert scientific.units == "km/s"
    assert scientific.representation == "absolute"


def test_velocity_3d_example_has_offline_stations_and_section(repo_root: Path) -> None:
    loaded = _loaded(repo_root, "velocity_3d")
    config = loaded.config
    assert config.view.model == "velocity_3d" and config.view.depth == 10.0
    assert config.section is not None
    assert config.section.start == (0.2, 0.2) and config.section.end == (1.8, 1.8)
    assert any(layer.type == "station" and layer.show_labels for layer in config.layers)
    assert not any(layer.type == "topography" and layer.visible for layer in config.layers)
    state = ProjectState(config, source_path=loaded.path)
    section = state.render_section()
    assert section.metadata.section.model_id == "velocity_3d"
    assert section.metadata.section.variable == "vs"
    assert section.metadata.section.raw_valid_samples > 0
    assert len(section.png) > 1_000


def test_moho_section_example_exercises_both_partition_bands(repo_root: Path) -> None:
    loaded = _loaded(repo_root, "moho_section")
    config = loaded.config
    assert config.view.type == "section"
    assert config.section_color_scale.mode == "split_moho"
    assert config.section_color_scale.moho_model == "moho"
    assert config.section_color_scale.moho_variable == "moho_depth"
    state = ProjectState(config, source_path=loaded.path)
    section = state.render_section()
    scale = section.metadata.section_color_scale
    assert scale is not None
    assert scale.mode == "split_moho" and scale.moho_model == "moho"
    assert scale.upper.sample_count == scale.lower.sample_count > 0
    assert scale.upper.colormap == "RdBu" and scale.lower.colormap == "coolwarm"
    assert scale.upper.label == "Crust · vs (km/s)"
    assert scale.lower.label == "Mantle · vs (km/s)"
    assert scale.boundary_depths_km and all(0.0 < value < 30.0 for value in scale.boundary_depths_km)
    assert scale.moho_depth_datum == "sea_level"

    payload, _extra = render_export_bytes(config, state.data, state.base_dir, fmt="svg", dpi=96)
    assert b"<svg" in payload[:500]
