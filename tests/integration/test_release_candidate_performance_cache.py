from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import numpy as np

from seiscanvas.project.config import load_project_file
from seiscanvas.render.engine import render_model_map
from seiscanvas.server.state import ProjectState

SUITE = "tests/fixtures/synthetic"


def _state(repo_root: Path, tmp_path: Path) -> ProjectState:
    project = tmp_path / "project"
    shutil.copytree(repo_root / SUITE, project)
    loaded = load_project_file(project / "seiscanvas.toml")
    return ProjectState(loaded.config, source_path=loaded.path)


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def test_identical_preview_hits_and_colour_or_style_changes_reuse_science(
    repo_root: Path, tmp_path: Path
) -> None:
    state = _state(repo_root, tmp_path)
    first = state.render_map()
    assert state.cache_stats()["map_render_misses"] == 1
    assert state.cache_stats()["map_prep_misses"] == 1

    identical = state.render_map()
    assert identical.png == first.png
    assert state.cache_stats()["map_render_hits"] == 1
    assert state.cache_stats()["map_render_misses"] == 1

    colour = state.config.colormap.model_copy(update={"name": "coolwarm"})
    state.update_config(state.config.model_copy(update={"colormap": colour}))
    recoloured = state.render_map()
    stats = state.cache_stats()
    assert stats["map_render_misses"] == 2
    assert stats["map_prep_misses"] == 1  # colour change did not re-sample the model
    assert stats["map_prep_hits"] == 1
    assert recoloured.png != first.png
    assert recoloured.metadata.scientific.color_scale.colormap == "coolwarm"
    assert np.array_equal(recoloured.preparation.values, first.preparation.values, equal_nan=True)

    # A fresh uncached renderer with the same config must produce identical bytes:
    # caching changes cost, not the sampled values or visual result.
    fresh = render_model_map(state.config, state.data, state.base_dir)
    assert _digest(fresh.png) == _digest(recoloured.png)
    assert fresh.metadata.scientific == recoloured.metadata.scientific

    style = state.config.style.model_copy(update={"tick_label_size": 7.5})
    state.update_config(state.config.model_copy(update={"style": style}))
    styled = state.render_map()
    assert state.cache_stats()["map_prep_hits"] == 2
    assert state.cache_stats()["map_prep_misses"] == 1
    assert styled.metadata.scientific.color_scale.colormap == "coolwarm"
    assert np.array_equal(styled.preparation.values, first.preparation.values, equal_nan=True)

    depth = state.config.view.depth
    assert depth is not None
    changed = state.config.view.model_copy(update={"depth": depth + 50.0})
    state.update_config(state.config.model_copy(update={"view": changed}))
    moved = state.render_map()
    assert moved.metadata.scientific.level != recoloured.metadata.scientific.level
    assert state.cache_stats()["map_prep_misses"] == 2
    assert (moved.preparation.values != first.preparation.values).any()


def test_preparation_lru_is_bounded_and_data_changes_clear_it(
    repo_root: Path, tmp_path: Path
) -> None:
    state = _state(repo_root, tmp_path)
    state.render_map()
    depth = state.config.view.depth
    assert depth is not None
    for offset in (10.0, 20.0, 30.0, 40.0, 50.0, 60.0):
        view = state.config.view.model_copy(update={"depth": depth + offset})
        state.update_config(state.config.model_copy(update={"view": view}))
        state.render_map()
    stats = state.cache_stats()
    assert stats["map_prep_entries"] <= stats["map_prep_cache_limit"] == 4
    assert stats["map_prep_misses"] >= 5

    # A changed model signature must clear both old-science preparations/results.
    new_name = state.config.project.name + " renamed data identity"
    state.update_config(state.config.model_copy(update={"project": state.config.project.model_copy(update={"name": new_name})}))
    # project.name does not alter science; no requirement to clear for this exact
    # field, so force a real model-config change instead.
    first_model = state.config.models[0]
    changed_model = first_model.model_copy(update={"name": first_model.name + " rebuilt"})
    models = (changed_model, *state.config.models[1:])
    state.update_config(state.config.model_copy(update={"models": models}))
    assert state.cache_stats()["map_prep_entries"] == 0
    assert state.cache_stats()["map_render_hits"] == 0
    misses_before = state.cache_stats()["map_prep_misses"]
    state.render_map()
    assert state.cache_stats()["map_prep_misses"] == misses_before + 1
