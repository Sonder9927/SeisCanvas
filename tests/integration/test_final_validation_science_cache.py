from __future__ import annotations

import csv
import hashlib
import os
import shutil
from pathlib import Path

import numpy as np
from shapely import intersects_xy
from shapely.geometry import MultiPoint

from seiscanvas.project.config import load_project_file
from seiscanvas.project.schema import ReferenceSettings
from seiscanvas.server.state import ProjectState

SUITE = "tests/fixtures/synthetic"


def _copy_project(repo_root: Path, tmp_path: Path) -> Path:
    project = tmp_path / "project"
    shutil.copytree(repo_root / SUITE, project)
    return project


def _state(path: Path) -> ProjectState:
    loaded = load_project_file(path)
    return ProjectState(loaded.config, source_path=loaded.path)


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _assert_same_render(rendered, fresh) -> None:
    """Independent path: a brand-new state reads from disk and has no caches."""
    assert _digest(fresh.png) == _digest(rendered.png)
    assert fresh.metadata.model_dump(mode="json") == rendered.metadata.model_dump(mode="json")
    if rendered.preparation is not None:
        assert fresh.preparation is not None
        np.testing.assert_array_equal(fresh.preparation.values, rendered.preparation.values)
        np.testing.assert_array_equal(
            fresh.preparation.longitude_centers, rendered.preparation.longitude_centers
        )
        np.testing.assert_array_equal(
            fresh.preparation.latitude_centers, rendered.preparation.latitude_centers
        )


def _fresh_map(state: ProjectState):
    fresh = ProjectState(state.config, source_path=state.source_path)
    return fresh.render_map()


def _rewrite_fft_values(project: Path, delta: float) -> None:
    source = project / "data" / "fft.csv"
    old_mtime = source.stat().st_mtime_ns
    with source.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    for row in rows:
        value = row.get("vs", "")
        if value not in ("", None):
            row["vs"] = f"{float(value) + delta:.12g}"
    with source.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    os.utime(source, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))


def test_model_file_rewrite_refreshes_map_cache_without_config_edit(
    repo_root: Path, tmp_path: Path
) -> None:
    project = _copy_project(repo_root, tmp_path)
    state = _state(project / "seiscanvas.toml")
    first = state.render_map()
    assert state.render_map().png == first.png  # exact repeat is a hit
    assert state.cache_stats()["map_render_hits"] == 1
    revision = state.revision

    _rewrite_fft_values(project, 0.2)

    # No update_config: a plain preview request must still notice rewritten
    # source data via the file fingerprint and recompute.
    after = state.render_map()
    assert state.revision == revision + 1
    assert after.png != first.png
    assert not np.array_equal(after.preparation.values, first.preparation.values, equal_nan=True)
    assert state.cache_stats()["map_render_hits"] == 1
    assert state.cache_stats()["map_render_misses"] == 2
    assert state.cache_stats()["map_prep_misses"] == 2
    _assert_same_render(after, _fresh_map(state))

    # The same rewritten file also invalidates the independent section cache.
    fresh_state = _state(project / "seiscanvas.toml")
    section = fresh_state.render_section()
    fresh_section = _state(project / "seiscanvas.toml").render_section()
    assert state.render_section().png == section.png
    assert state.render_section().png == fresh_section.png


def test_reference_weighting_change_recomputes_values_and_matches_fresh_state(
    repo_root: Path, tmp_path: Path
) -> None:
    state = _state(_copy_project(repo_root, tmp_path) / "seiscanvas.toml")
    first = state.render_map()
    assert first.preparation.reference.weighting == "area_weighted"
    old_reference = np.asarray(first.preparation.reference.values)

    models = list(state.config.models)
    model = models[0]
    reference = model.reference.model_copy(update={"weighting": "arithmetic"})
    models[0] = model.model_copy(update={"reference": reference})
    state.update_config(state.config.model_copy(update={"models": tuple(models)}))
    changed = state.render_map()
    assert changed.preparation.reference.weighting == "arithmetic"
    new_reference = np.asarray(changed.preparation.reference.values)
    assert not np.allclose(old_reference, new_reference)
    assert changed.metadata.scientific.reference.weighting == "arithmetic"
    _assert_same_render(changed, _fresh_map(state))


def test_external_reference_file_rewrite_is_detected_by_cache(repo_root: Path, tmp_path: Path) -> None:
    project = _copy_project(repo_root, tmp_path)
    state = _state(project / "seiscanvas.toml")
    model = state.data.models["fft"]
    levels = np.asarray(model.level_values, dtype=float)
    ref = np.asarray(model.dataset["vs"].mean(dim=("latitude", "longitude")).values, dtype=float)
    reference_file = project / "data" / "fft_reference.csv"
    text = "depth,vs_reference\n" + "".join(
        f"{level:g},{value:.12g}\n" for level, value in zip(levels, ref, strict=True)
    )
    reference_file.write_text(text, encoding="utf-8")
    reference = ReferenceSettings(
        method="explicit",
        path="data/fft_reference.csv",
        variable="vs_reference",
        units="km/s",
        level_units="km",
    )
    models = list(state.config.models)
    models[0] = models[0].model_copy(update={"reference": reference})
    state.update_config(state.config.model_copy(update={"models": tuple(models)}))
    first = state.render_map()
    assert first.preparation.reference.integration_algorithm == "explicit_external_file"
    old = np.asarray(first.preparation.reference.values)
    old_mtime = reference_file.stat().st_mtime_ns

    reference_file.write_text(
        "depth,vs_reference\n"
        + "".join(f"{level:g},{value + 0.25:.12g}\n" for level, value in zip(levels, ref, strict=True)),
        encoding="utf-8",
    )
    os.utime(reference_file, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))
    changed = state.render_map()  # no update_config; reference path fingerprint changed
    new = np.asarray(changed.preparation.reference.values)
    np.testing.assert_allclose(new, old + 0.25, rtol=1e-11, atol=1e-11)
    assert changed.png != first.png
    _assert_same_render(changed, _fresh_map(state))


def test_station_hull_file_rewrite_changes_mask_and_reference_and_matches_independent_hull(
    repo_root: Path, tmp_path: Path
) -> None:
    project = _copy_project(repo_root, tmp_path)
    state = _state(project / "seiscanvas.toml")
    first = state.render_map()
    old_valid = first.metadata.scientific.color_scale.valid_values
    station_file = project / "data" / "stations.csv"
    old_mtime = station_file.stat().st_mtime_ns
    station_file.write_text(
        "network,station,longitude,latitude,elevation\n"
        "SY,SYN01,109.25,32.25,0\n"
        "SY,SYN02,114.75,32.25,0\n"
        "SY,SYN03,114.75,37.75,0\n",
        encoding="utf-8",
    )
    os.utime(station_file, ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))
    changed = state.render_map()
    assert changed.metadata.scientific.reference.station_ids == ["SY.SYN01", "SY.SYN02", "SY.SYN03"]
    assert changed.metadata.scientific.mask_method_used == "station_hull"
    assert changed.metadata.scientific.color_scale.valid_values < old_valid
    assert changed.png != first.png
    _assert_same_render(changed, _fresh_map(state))

    # Independently build the hull from the new station coordinates and compare
    # against the final map finite-value mask (the same contract as Stage-5-Final).
    stations = [(109.25, 32.25), (114.75, 32.25), (114.75, 37.75)]
    hull = MultiPoint(stations).convex_hull
    lon, lat = np.meshgrid(
        changed.preparation.longitude_centers, changed.preparation.latitude_centers
    )
    independent = np.asarray(intersects_xy(hull, lon, lat), dtype=bool)
    np.testing.assert_array_equal(np.isfinite(changed.preparation.values), independent)
    assert int(independent.sum()) == changed.metadata.scientific.color_scale.valid_values


def test_mask_and_interpolation_changes_invalidate_preparation_and_match_fresh(
    repo_root: Path, tmp_path: Path
) -> None:
    state = _state(_copy_project(repo_root, tmp_path) / "seiscanvas.toml")
    first = state.render_map()
    misses = state.cache_stats()["map_prep_misses"]

    full_mask = state.config.mask.model_copy(update={"method": "full", "stations": None})
    state.update_config(state.config.model_copy(update={"mask": full_mask}))
    unmasked = state.render_map()
    assert state.cache_stats()["map_prep_misses"] == misses + 1
    assert unmasked.metadata.scientific.mask_method_used == "full"
    assert unmasked.metadata.scientific.color_scale.valid_values > (
        first.metadata.scientific.color_scale.valid_values
    )
    _assert_same_render(unmasked, _fresh_map(state))

    interpolation = state.config.interpolation.model_copy(update={"method": "nearest"})
    state.update_config(state.config.model_copy(update={"interpolation": interpolation}))
    nearest = state.render_map()
    assert state.cache_stats()["map_prep_misses"] == misses + 2
    assert nearest.metadata.scientific.reference.weighting == "area_weighted"
    assert not np.array_equal(nearest.preparation.values, unmasked.preparation.values, equal_nan=True)
    _assert_same_render(nearest, _fresh_map(state))


def test_model_switch_and_switch_back_match_independent_recompute(
    repo_root: Path, tmp_path: Path
) -> None:
    state = _state(_copy_project(repo_root, tmp_path) / "seiscanvas.toml")
    original = state.render_map()
    view = state.config.view.model_copy(
        update={"model": "mcmc", "parameter": "vs", "depth": 100.0, "mode": "relative"}
    )
    state.update_config(state.config.model_copy(update={"view": view}))
    mcmc = state.render_map()
    assert mcmc.metadata.scientific.model_id == "mcmc"
    assert mcmc.metadata.scientific.variable == "vs"
    _assert_same_render(mcmc, _fresh_map(state))

    original_view = state.config.view.model_copy(
        update={"model": "fft", "parameter": "vs", "depth": 300.0, "mode": "relative"}
    )
    state.update_config(state.config.model_copy(update={"view": original_view}))
    back = state.render_map()
    assert _digest(back.png) == _digest(original.png)
    assert back.metadata.model_dump(mode="json") == original.metadata.model_dump(mode="json")


def test_open_project_clears_cross_project_cache_and_matches_fresh_state(
    repo_root: Path, tmp_path: Path
) -> None:
    project = _copy_project(repo_root, tmp_path)
    main_path = project / "seiscanvas.toml"
    state = _state(main_path)
    original = state.render_map()
    assert state.cache_stats()["map_prep_entries"] == 1

    hole_path = project / "hole.toml"
    state.open_project(str(hole_path))
    assert state.cache_stats()["map_prep_entries"] == 0
    hole = state.render_map()
    hole_fresh = ProjectState(load_project_file(hole_path).config, source_path=hole_path).render_map()
    _assert_same_render(hole, hole_fresh)
    assert hole.metadata.scientific.model_id != original.metadata.scientific.model_id

    state.open_project(str(main_path))
    assert state.cache_stats()["map_prep_entries"] == 0
    back = state.render_map()
    assert _digest(back.png) == _digest(original.png)
    assert back.metadata.model_dump(mode="json") == original.metadata.model_dump(mode="json")
