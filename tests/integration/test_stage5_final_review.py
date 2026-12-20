from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from pydantic import ValidationError
from shapely import intersects_xy
from shapely.geometry import MultiPoint

from seiscanvas.core.sections import vertical_section
from seiscanvas.io.registry import load_project_data
from seiscanvas.project.config import load_project_file, rebase_project_paths
from seiscanvas.project.schema import ReferenceSettings, VariableSettings
from seiscanvas.render.colormaps import resolve_colormap
from seiscanvas.render.engine import (
    build_model_map_figure,
    build_section_figure,
    prepare_map_data,
)
from seiscanvas.render.preview import PreviewRenderError

SYNTHETIC_DIR = "tests/fixtures/synthetic"


def _load(repo_root: Path, name: str = "seiscanvas.toml"):
    root = repo_root / SYNTHETIC_DIR
    loaded = load_project_file(root / name)
    data = load_project_data(loaded.config, loaded.path.parent)
    return loaded.config, data, loaded.path.parent


def _with_fft_reference(config, **updates):
    models = list(config.models)
    model = models[0]
    assert model.id == "fft"
    reference = model.reference.model_copy(update=updates)
    models[0] = model.model_copy(update={"reference": reference})
    return config.model_copy(update={"models": tuple(models)})


def _reference_levels(data) -> np.ndarray:
    model = data.models["fft"]
    return np.asarray(model.level_values, dtype=np.float64)


def _horizontal_mean_reference(data) -> np.ndarray:
    field = data.models["fft"].dataset["vs"]
    return np.asarray(field.mean(dim=("latitude", "longitude")).values, dtype=np.float64)


def test_section_mask_is_applied_to_final_render_and_matches_the_map(repo_root: Path) -> None:
    """The Stage 5 1809 raw samples must not be reported as rendered samples.

    The independent Shapely hull is built from station lon/lat; the map and the
    final section QuadMesh are both checked against it rather than trusting the
    code under test's own mask helper.
    """

    config, data, base_dir = _load(repo_root)
    stations = data.stations[config.mask.stations].stations
    hull = MultiPoint([(item.longitude, item.latitude) for item in stations]).convex_hull
    assert config.mask.method == "station_hull"

    # Raw vertical_section values: all nine levels × 201 samples are populated.
    raw = vertical_section(
        data.models["fft"],
        "vs",
        config.section.start,
        config.section.end,
        depth_range=config.section.depth_range,
        samples=config.section.samples,
        method=config.interpolation.method,
    )
    assert raw.values.shape == (9, 201)
    assert int(np.isfinite(raw.values).sum()) == 1809
    inside = np.asarray(intersects_xy(hull, raw.longitude, raw.latitude), dtype=bool)
    assert int(inside.sum()) == 184
    assert not inside[0] and not inside[-1]  # both Stage 5 endpoints are outside the hull

    # The values the user actually sees are the masked QuadMesh data.
    figure, metadata = build_section_figure(config, data, base_dir)
    mesh = figure.axes[0].collections[0].get_array()
    assert mesh.shape == (9, 201)
    mesh_mask = np.ma.getmaskarray(mesh)
    assert int(mesh_mask.sum()) == 17 * 9 == 153
    np.testing.assert_array_equal(mesh_mask.all(axis=0), ~inside)
    assert bool(mesh_mask[:, 0].all()) and bool(mesh_mask[:, -1].all())
    assert metadata.section.raw_valid_samples == 1809
    assert metadata.section.valid_samples == 1656
    assert metadata.section.masked_samples == 153
    assert metadata.section.mask_method_requested == "station_hull"
    assert metadata.section.mask_method_used == "station_hull"
    assert metadata.section.mask_reason
    assert metadata.color_scale is not None
    assert metadata.color_scale.valid_values == 1656
    assert metadata.color_scale.missing_values == 153

    # The horizontal slice uses the same independently computed station hull.
    map_prep = prepare_map_data(config, data, base_dir)
    lon, lat = np.meshgrid(map_prep.longitude_centers, map_prep.latitude_centers)
    independent_map_inside = np.asarray(intersects_xy(hull, lon, lat), dtype=bool)
    np.testing.assert_array_equal(np.isfinite(map_prep.values), independent_map_inside)
    assert map_prep.mask_result.method_used == "station_hull"
    assert map_prep.mask_result.method_used == metadata.section.mask_method_used

    # Positive control: with mask=full the same raw section is fully retained.
    full_config = config.model_copy(
        update={"mask": config.mask.model_copy(update={"method": "full", "stations": None})}
    )
    _, full_metadata = build_section_figure(full_config, data, base_dir)
    assert full_metadata.section.mask_method_used == "full"
    assert full_metadata.section.raw_valid_samples == 1809
    assert full_metadata.section.valid_samples == 1809
    assert full_metadata.section.masked_samples == 0


def test_explicit_reference_source_schema_accepts_file_and_embedded_forms() -> None:
    embedded = ReferenceSettings(method="explicit", variable="vs_reference", units="km/s")
    assert embedded.variable == "vs_reference"
    assert embedded.value is None and embedded.path is None
    external = ReferenceSettings(
        method="explicit",
        path="reference.csv",
        variable="vs_reference",
        units="km/s",
        level_units="km",
    )
    assert external.path == "reference.csv"
    with pytest.raises(ValidationError, match="exactly one explicit source"):
        ReferenceSettings(method="explicit")
    with pytest.raises(ValidationError, match="ambiguous"):
        ReferenceSettings(method="explicit", value=4.5, path="reference.csv")
    with pytest.raises(ValidationError, match="only valid"):
        ReferenceSettings(method="horizontal_mean", path="reference.csv")
    with pytest.raises(ValidationError, match="only valid for reference.path"):
        ReferenceSettings(method="explicit", value=4.5, units="km/s")


def test_external_table_reference_is_read_and_used_with_units_and_shuffled_levels(
    repo_root: Path, tmp_path: Path
) -> None:
    config, data, base_dir = _load(repo_root)
    levels = _reference_levels(data)
    reference_values = _horizontal_mean_reference(data)
    reversed_lines = ["depth,vs_reference"]
    for level, value in zip(levels[::-1], reference_values[::-1], strict=True):
        # This file is deliberately in m/s, in descending level order.
        reversed_lines.append(f"{level:g},{value * 1000:.9f}")
    reference_file = tmp_path / "fft_reference.csv"
    reference_file.write_text("\n".join(reversed_lines) + "\n", encoding="utf-8")

    referenced = _with_fft_reference(
        config,
        method="explicit",
        path=str(reference_file),
        variable="vs_reference",
        units="m/s",
        level_units="km",
        value=None,
        values=None,
    )
    prep = prepare_map_data(referenced, data, base_dir)
    assert prep.reference is not None
    assert prep.reference.method == "explicit"
    assert prep.reference.units == "km/s"
    assert prep.reference.levels == tuple(levels.tolist())
    np.testing.assert_allclose(prep.reference.values, reference_values, rtol=0, atol=1e-10)
    assert prep.reference.integration_algorithm == "explicit_external_file"
    assert "external reference file" in " ".join(prep.reference.notes)
    assert prep.reference.region_used == "explicit"


def test_reference_file_errors_are_clear_and_never_guess_units(repo_root: Path, tmp_path: Path) -> None:
    config, data, base_dir = _load(repo_root)
    levels = _reference_levels(data)
    values = _horizontal_mean_reference(data)
    path = tmp_path / "ref.csv"
    path.write_text(
        "depth,vs_reference\n"
        + "\n".join(f"{level:g},{value:.9f}" for level, value in zip(levels, values, strict=True))
        + "\n",
        encoding="utf-8",
    )

    no_units = _with_fft_reference(
        config,
        method="explicit",
        path=str(path),
        variable="vs_reference",
        units=None,
        level_units="km",
        value=None,
        values=None,
    )
    with pytest.raises(PreviewRenderError) as exc_info:
        prepare_map_data(no_units, data, base_dir)
    assert exc_info.value.code == "reference_failed"
    assert "units" in exc_info.value.message.lower()

    bad_levels = _with_fft_reference(
        config,
        method="explicit",
        path=str(path),
        variable="vs_reference",
        units="km/s",
        level_units="m",  # levels become 100000…500000 km, not native levels
        value=None,
        values=None,
    )
    with pytest.raises(PreviewRenderError) as exc_info:
        prepare_map_data(bad_levels, data, base_dir)
    assert exc_info.value.code == "reference_failed"
    assert "native" in exc_info.value.message.lower()

    wrong_value_unit = _with_fft_reference(
        config,
        method="explicit",
        path=str(path),
        variable="vs_reference",
        units="%",
        level_units="km",
        value=None,
        values=None,
    )
    with pytest.raises(PreviewRenderError) as exc_info:
        prepare_map_data(wrong_value_unit, data, base_dir)
    assert exc_info.value.code == "reference_failed"
    assert "velocity unit" in exc_info.value.message.lower()

    missing = _with_fft_reference(
        config,
        method="explicit",
        path=str(tmp_path / "missing-reference.csv"),
        variable=None,
        units="km/s",
        level_units="km",
        value=None,
        values=None,
    )
    with pytest.raises(PreviewRenderError) as exc_info:
        prepare_map_data(missing, data, base_dir)
    assert exc_info.value.code == "reference_failed"
    assert "reference.path" in exc_info.value.message


def test_embedded_reference_variable_from_netcdf_is_read_without_becoming_a_model_variable(
    repo_root: Path, tmp_path: Path
) -> None:
    config, original_data, base_dir = _load(repo_root)
    levels = _reference_levels(original_data)
    reference_values = _horizontal_mean_reference(original_data)
    source = base_dir / "data" / "fft.nc"
    embedded = tmp_path / "fft_embedded_ref.nc"
    with xr.open_dataset(source, engine="netcdf4") as opened:
        dataset = opened.load()
    dataset["vs_reference"] = ("depth", reference_values)
    dataset["vs_reference"].attrs["units"] = "km/s"
    dataset.to_netcdf(embedded)
    dataset.close()

    models = list(config.models)
    models[0] = models[0].model_copy(
        update={
            "format": "netcdf",
            "path": str(embedded),
            "reference": models[0].reference.model_copy(
                update={
                    "method": "explicit",
                    "variable": "vs_reference",
                    "path": None,
                    "units": None,  # take the CF units attribute
                    "level_units": None,  # take the depth-coordinate units attribute
                    "value": None,
                    "values": None,
                }
            ),
        }
    )
    embedded_config = config.model_copy(update={"models": tuple(models)})
    embedded_data = load_project_data(embedded_config, base_dir)
    assert "vs_reference" not in embedded_data.models["fft"].variable_names

    prep = prepare_map_data(embedded_config, embedded_data, base_dir)
    assert prep.reference is not None
    assert prep.reference.integration_algorithm == "explicit_embedded_variable"
    assert prep.reference.units == "km/s"
    np.testing.assert_allclose(
        np.asarray(prep.reference.values), reference_values, rtol=0, atol=1e-12
    )
    assert "vs_reference" in " ".join(prep.reference.notes)

    # External NetCDF reference file (not model-embedded) uses the same reader.
    reference_nc = tmp_path / "reference_only.nc"
    xr.Dataset(
        {
            "vs_reference": (
                "depth",
                reference_values,
                {"units": "km/s"},
            )
        },
        coords={"depth": ("depth", levels, {"units": "km"})},
    ).to_netcdf(reference_nc)
    external_config = _with_fft_reference(
        config,
        method="explicit",
        path=str(reference_nc),
        variable=None,  # auto-select <variable>_reference
        units=None,
        level_units=None,
        value=None,
        values=None,
    )
    external_prep = prepare_map_data(external_config, original_data, base_dir)
    assert external_prep.reference is not None
    assert external_prep.reference.integration_algorithm == "explicit_external_netcdf"
    np.testing.assert_allclose(
        np.asarray(external_prep.reference.values), reference_values, rtol=0, atol=1e-12
    )


def test_save_as_rebases_reference_file_paths(repo_root: Path, tmp_path: Path) -> None:
    config, _, _ = _load(repo_root)
    original_dir = tmp_path / "before"
    new_dir = tmp_path / "after" / "nested"
    target = original_dir / "refs" / "vs_reference.csv"
    referenced = _with_fft_reference(
        config,
        method="explicit",
        path="refs/vs_reference.csv",
        variable="vs_reference",
        units="km/s",
        level_units="km",
        value=None,
        values=None,
    )
    rebased = rebase_project_paths(referenced, original_dir, new_dir)
    new_path = rebased.models[0].reference.path
    assert new_path is not None and not Path(new_path).is_absolute()
    assert (new_dir / new_path).resolve() == target.resolve()
    assert ".." in Path(new_path).parts

    # Per-variable override reference paths participate in the same rebase.
    models = list(referenced.models)
    model = models[0]
    model = model.model_copy(
        update={"variables": {**model.variables, "vs": VariableSettings(reference=model.reference)}}
    )
    models[0] = model
    variable_rebased = rebase_project_paths(
        referenced.model_copy(update={"models": tuple(models)}), original_dir, new_dir
    )
    override = variable_rebased.models[0].variables["vs"].reference
    assert override is not None and override.path is not None
    assert (new_dir / override.path).resolve() == target.resolve()


def _assert_figure_inside_and_adjacent(figure, width_px: int, height_px: int, position: str) -> None:
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    main = figure.axes[0].get_window_extent(renderer)
    cax = figure.axes[1].get_window_extent(renderer)
    assert cax.x0 >= -1 and cax.y0 >= -1
    assert cax.x1 <= width_px + 1 and cax.y1 <= height_px + 1
    assert cax.width > 0 and cax.height > 0
    horizontal = cax.width > cax.height
    if position in {"top", "bottom"}:
        assert horizontal
    else:
        assert not horizontal
    if position == "right":
        assert cax.x0 >= main.x1 - 0.01
    elif position == "left":
        assert cax.x1 <= main.x0 + 0.01
    elif position == "top":
        assert cax.y0 >= main.y1 - 0.01
    else:
        assert cax.y1 <= main.y0 + 0.01

    colorbar_axes = figure.axes[1]
    texts = [
        *colorbar_axes.get_xticklabels(),
        *colorbar_axes.get_yticklabels(),
        colorbar_axes.xaxis.label,
        colorbar_axes.yaxis.label,
    ]
    for text in texts:
        if not text.get_text():
            continue
        bounds = text.get_window_extent(renderer)
        assert bounds.x0 >= 0 and bounds.y0 >= 0, (position, text.get_text(), bounds)
        assert bounds.x1 <= width_px + 0.5 and bounds.y1 <= height_px + 0.5, (
            position,
            text.get_text(),
            bounds,
        )


@pytest.mark.parametrize("position", ["right", "left", "top", "bottom"])
def test_colorbar_position_works_for_map_and_section(repo_root: Path, position: str) -> None:
    config, data, base_dir = _load(repo_root)
    colormap = config.colormap.model_copy(update={"colorbar_position": position})
    positioned = config.model_copy(update={"colormap": colormap})

    map_figure, map_metadata, _ = build_model_map_figure(positioned, data, base_dir)
    _assert_figure_inside_and_adjacent(
        map_figure, map_metadata.image.width_px, map_metadata.image.height_px, position
    )
    section_figure, section_metadata = build_section_figure(positioned, data, base_dir)
    _assert_figure_inside_and_adjacent(
        section_figure,
        section_metadata.image.width_px,
        section_metadata.image.height_px,
        position,
    )


def test_cpt_import_endpoint_detects_duplicates_and_never_overwrites_names(client, tmp_path: Path) -> None:
    first = client.post("/api/colormaps/import", json={"text": "0 0 0 255 1 255 0 0\n"})
    assert first.status_code == 200
    assert first.json()["deduplicated"] is False
    assert first.json()["colormap"]["identifier"] == "cpt:imported"

    again = client.post("/api/colormaps/import", json={"text": "0 0 0 255 1 255 0 0\n"})
    assert again.status_code == 200
    assert again.json()["deduplicated"] is True
    assert again.json()["duplicate_of"]["name"] == "imported"
    assert again.json()["colormap"]["name"] == "imported"

    duplicate_path = tmp_path / "same_palette_other_name.cpt"
    duplicate_path.write_text("0 0 0 255 1 255 0 0\n", encoding="utf-8")
    same = client.post("/api/colormaps/import", json={"path": str(duplicate_path)})
    assert same.status_code == 200
    assert same.json()["deduplicated"] is True
    assert same.json()["duplicate_of"]["name"] == "imported"
    imported = client.get("/api/colormaps").json()["imported"]
    assert [entry["name"] for entry in imported] == ["imported"]

    # A conflicting name is rejected and the built-in descriptor is untouched.
    before = {item["name"]: item for item in client.get("/api/colormaps").json()["colormaps"]}
    conflict_path = tmp_path / "RdBu.cpt"
    conflict_path.write_text("0 0 255 0 1 0 0 255\n", encoding="utf-8")
    conflict = client.post("/api/colormaps/import", json={"path": str(conflict_path)})
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "colormap_name_conflict"
    after = {item["name"]: item for item in client.get("/api/colormaps").json()["colormaps"]}
    assert after["RdBu"] == before["RdBu"]

    # A CPT proven identical to a built-in is deduplicated to that built-in.
    cmap, _ = resolve_colormap("RdBu")
    colours = np.asarray(cmap(np.linspace(0.0, 1.0, 256)), dtype=float)
    lines = ["# COLOR_MODEL = RGB"]
    lines.extend(
        f"{index} {red:.12f} {green:.12f} {blue:.12f}"
        for index, (red, green, blue) in enumerate(colours[:, :3])
    )
    identical = tmp_path / "RdBu_copy.cpt"
    identical.write_text("\n".join(lines) + "\n", encoding="utf-8")
    builtin_duplicate = client.post("/api/colormaps/import", json={"path": str(identical)})
    assert builtin_duplicate.status_code == 200
    assert builtin_duplicate.json()["deduplicated"] is True
    assert builtin_duplicate.json()["duplicate_of"]["kind"] == "builtin"
    assert builtin_duplicate.json()["duplicate_of"]["name"] == "RdBu"
    assert builtin_duplicate.json()["colormap"]["identifier"] == "colorbrewer:RdBu"
    assert [entry["name"] for entry in client.get("/api/colormaps").json()["imported"]] == ["imported"]
