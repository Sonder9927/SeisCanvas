from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np

from seiscanvas.project.config import load_project_file
from seiscanvas.project.schema import ColormapSettings, ModelSettings, SectionColorScaleSettings
from seiscanvas.render.engine import build_section_figure
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[2]
SUITE = ROOT / "tests/fixtures/synthetic"
FIXTURE = ROOT / "tests" / "fixtures" / "dual_color_scale" / "moho_grid.csv"


def _base_config():
    loaded = load_project_file(SUITE / "seiscanvas.toml")
    base = loaded.config
    return base.model_copy(
        update={
            "view": base.view.model_copy(
                update={
                    "type": "section",
                    "model": "mcmc",
                    "parameter": "vs",
                    "depth": 100.0,
                    "mode": "absolute",
                }
            ),
            "section": base.section.model_copy(
                update={"depth_range": (0.0, 200.0), "samples": 201}
            ),
            "section_color_scale": SectionColorScaleSettings(
                mode="split_depth",
                boundary_depth=60.0,
                upper=ColormapSettings(name="RdBu", range_mode="auto", symmetric=False),
                lower=ColormapSettings(name="coolwarm", range_mode="auto", symmetric=False),
            ),
        }
    )


def _with_moho(config, *, relative_path="moho.csv"):
    moho = ModelSettings.model_validate(
        {
            "id": "moho",
            "name": "Synthetic undulating Moho",
            "path": relative_path,
            "format": "table",
            "header": True,
            "delimiter": "comma",
            "columns": {
                "longitude": "longitude",
                "latitude": "latitude",
                "depth": "moho_depth",
            },
            "units": {"moho_depth": "km"},
            "representation": "absolute",
            "quantity": "moho_depth",
            "depth_datum": "sea_level",
            "depth_positive": "down",
        }
    )
    scale = config.section_color_scale.model_copy(
        update={
            "mode": "split_moho",
            "moho_model": "moho",
            "moho_variable": "moho_depth",
        }
    )
    return config.model_copy(update={"section_color_scale": scale, "models": (*config.models, moho)})


def _project(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    shutil.copytree(SUITE, project)
    shutil.copy2(FIXTURE, project / "moho.csv")
    return project, project / "seiscanvas.toml"


def test_old_project_default_is_uniform_and_split_settings_round_trip(tmp_path: Path) -> None:
    loaded = load_project_file(SUITE / "seiscanvas.toml")
    assert loaded.config.section_color_scale.mode == "uniform"
    assert loaded.config.section_color_scale.boundary_depth is None

    project, path = _project(tmp_path)
    config = _base_config()
    state = ProjectState(config, source_path=path)
    state.save_project(None)
    saved = load_project_file(path)
    assert saved.config.section_color_scale.mode == "split_depth"
    assert saved.config.section_color_scale.boundary_depth == 60.0
    assert saved.config.section_color_scale.upper.name == "RdBu"
    assert saved.config.section_color_scale.lower.name == "coolwarm"
    assert saved.config.section_color_scale.boundary_color == "#111827"
    assert saved.config.section_color_scale.boundary_linestyle == "dashed"

    reopened = ProjectState(saved.config, source_path=path)
    figure, metadata = build_section_figure(
        reopened.config, reopened.data, reopened.base_dir, dpi=150
    )
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.mode == "split_depth"
    assert metadata.section_color_scale.boundary_depth_km == 60.0
    assert len(figure.axes) == 3


def test_moho_settings_save_reopen_and_save_as_rebase_relative_path(tmp_path: Path) -> None:
    project, path = _project(tmp_path)
    state = ProjectState(_with_moho(_base_config()), source_path=path)
    first = state.render_section()
    assert first.metadata.section_color_scale is not None
    assert first.metadata.section_color_scale.moho_model == "moho"
    state.save_project(None)

    loaded = load_project_file(path)
    assert loaded.config.section_color_scale.mode == "split_moho"
    assert loaded.config.section_color_scale.moho_variable == "moho_depth"
    assert loaded.config.models[-1].path == "moho.csv"
    assert loaded.config.models[-1].depth_datum == "sea_level"
    reopened = ProjectState(loaded.config, source_path=path)
    second = reopened.render_section()
    assert second.png == first.png

    # Save As under a subdirectory: both the Moho model path and its split
    # settings must remain usable after the move.
    nested = project / "nested" / "seiscanvas.toml"
    nested.parent.mkdir()
    reopened.save_project(str(nested))
    moved = load_project_file(nested)
    assert moved.config.section_color_scale.mode == "split_moho"
    assert moved.config.models[-1].path.replace("\\", "/").endswith("moho.csv")
    moved_state = ProjectState(moved.config, source_path=moved.path)
    moved_section = moved_state.render_section()
    assert moved_section.png == second.png
    assert moved_section.metadata.section_color_scale is not None
    assert moved_section.metadata.section_color_scale.boundary_valid_samples == 201


def test_moho_file_content_change_invalidates_cache_and_updates_boundary(tmp_path: Path) -> None:
    project, path = _project(tmp_path)
    state = ProjectState(_with_moho(_base_config()), source_path=path)
    first = state.render_section()
    cached = state.render_section()
    assert cached.png == first.png
    stats = state.cache_stats()
    assert stats["section_render_hits"] >= 1
    assert first.metadata.section_color_scale is not None
    old_boundary = np.asarray(first.metadata.section_color_scale.boundary_depths_km, dtype=float)

    # Rewrite the same Moho file with all depths +5 km (same path/config).
    moho_path = project / "moho.csv"
    table = np.genfromtxt(moho_path, delimiter=",", names=True)
    old_mtime = moho_path.stat().st_mtime_ns
    text = ["longitude,latitude,depth"]
    for row in table:
        text.append(f"{row['longitude']},{row['latitude']},{row['depth'] + 5.0}")
    moho_path.write_text("\n".join(text) + "\n", encoding="utf-8")
    # Ensure a filesystem timestamp differs even on coarse-resolution media.
    os.utime(moho_path, ns=(old_mtime + 1_000_000, old_mtime + 1_000_000))

    state.update_config(state.config)
    misses_before = state.cache_stats()["section_render_misses"]
    updated = state.render_section()
    assert state.cache_stats()["section_render_misses"] == misses_before + 1
    assert updated.png != first.png
    assert updated.metadata.section_color_scale is not None
    new_boundary = np.asarray(updated.metadata.section_color_scale.boundary_depths_km, dtype=float)
    np.testing.assert_allclose(new_boundary, old_boundary + 5.0, atol=1e-8)


def test_legacy_cpt_path_on_split_band_is_migrated_and_survives_file_removal(tmp_path: Path) -> None:
    project, path = _project(tmp_path)
    legacy = project / "uploads" / "band-demo.cpt"
    legacy.parent.mkdir()
    legacy.write_bytes((project / "data" / "synthetic_test.cpt").read_bytes())
    config = _base_config()
    upper = config.section_color_scale.upper.model_copy(
        update={"name": "band-demo", "cpt_path": "uploads/band-demo.cpt", "cpt_id": None}
    )
    config = config.model_copy(
        update={
            "section_color_scale": config.section_color_scale.model_copy(update={"upper": upper})
        }
    )
    state = ProjectState(config, source_path=path)
    cpt_id = state.config.section_color_scale.upper.cpt_id
    assert cpt_id is not None and len(cpt_id) == 64
    assert state.config.section_color_scale.upper.cpt_path == "uploads/band-demo.cpt"
    assert (project / ".seiscanvas" / "colormaps" / f"{cpt_id}.cpt").is_file()
    assert state.render_section().metadata.section_color_scale is not None
    state.save_project(None)
    legacy.unlink()
    reopened = load_project_file(path)
    assert reopened.config.section_color_scale.upper.cpt_id == cpt_id
    assert ProjectState(reopened.config, source_path=path).render_section().png


def test_split_settings_do_not_disturb_map_colormap_and_change_invalidates_section_cache(
    tmp_path: Path,
) -> None:
    project, path = _project(tmp_path)
    config = _with_moho(_base_config())
    state = ProjectState(config, source_path=path)
    map_preview = state.render_map()
    assert map_preview.metadata.scientific is not None
    assert map_preview.metadata.scientific.color_scale.colormap == "RdBu"
    section = state.render_section()
    assert state.render_section().png == section.png
    assert state.cache_stats()["section_render_hits"] >= 1
    section_misses = state.cache_stats()["section_render_misses"]

    # Change only the split band; the map colour scale remains the global one.
    upper = state.config.section_color_scale.upper.model_copy(
        update={"name": "coolwarm", "range_mode": "fixed", "range": (3.0, 4.0)}
    )
    scale = state.config.section_color_scale.model_copy(update={"upper": upper})
    state.update_config(state.config.model_copy(update={"section_color_scale": scale}))
    changed = state.render_section()
    assert state.cache_stats()["section_render_misses"] == section_misses + 1
    assert changed.metadata.section_color_scale is not None
    assert changed.metadata.section_color_scale.upper.colormap == "coolwarm"
    assert (changed.metadata.section_color_scale.upper.vmin, changed.metadata.section_color_scale.upper.vmax) == (3.0, 4.0)
    changed_map = state.render_map()
    assert changed_map.metadata.scientific is not None
    assert changed_map.metadata.scientific.color_scale.colormap == "RdBu"
