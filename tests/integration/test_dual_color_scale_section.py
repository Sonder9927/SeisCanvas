from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from matplotlib.colors import to_hex
from scipy.interpolate import RegularGridInterpolator

from seiscanvas.core.sections import geodesic_samples
from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.project.schema import (
    ColormapSettings,
    ModelSettings,
    SectionColorScaleSettings,
)
from seiscanvas.render.engine import build_section_figure
from seiscanvas.render.preview import PreviewRenderError
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_CONFIG = ROOT / "tests/fixtures/synthetic" / "seiscanvas.toml"
FIXTURES = ROOT / "tests" / "fixtures" / "dual_color_scale"


def _shallow_config():
    """Use the supplied synthetic MCMC model (0–200 km) for its shallow section."""

    loaded = load_project_file(SYNTHETIC_CONFIG)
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
        }
    )


def _band(name: str, **changes) -> ColormapSettings:
    return ColormapSettings(name=name, symmetric=False, **changes)


def _depth_scale(**changes) -> SectionColorScaleSettings:
    data = {
        "mode": "split_depth",
        "boundary_depth": 60.0,
        "upper": _band("RdBu"),
        "lower": _band("coolwarm"),
    }
    data.update(changes)
    return SectionColorScaleSettings(**data)


def _state(config) -> ProjectState:
    return ProjectState(config, source_path=SYNTHETIC_CONFIG)


def _build(config):
    state = _state(config)
    return build_section_figure(state.config, state.data, state.base_dir, dpi=150)


def _array(collection) -> np.ndarray:
    return np.asarray(np.ma.filled(collection.get_array(), np.nan), dtype=float)


def _moho_model(path: Path, *, fmt: str = "table", units: str = "km") -> ModelSettings:
    fields: dict[str, object] = {
        "id": "moho",
        "name": "Synthetic undulating Moho",
        "path": str(path),
        "format": fmt,
        "units": {"moho_depth": units},
        "representation": "absolute",
        "quantity": "moho_depth",
        "depth_datum": "sea_level",
        "depth_positive": "down",
    }
    if fmt == "table":
        fields.update(
            {
                "header": True,
                "delimiter": "comma",
                "columns": {
                    "longitude": "longitude",
                    "latitude": "latitude",
                    "depth": "moho_depth",
                },
            }
        )
    return ModelSettings.model_validate(fields)


def _moho_config(path: Path, *, fmt: str = "table", units: str = "km", **band_changes):
    base = _shallow_config()
    model = _moho_model(path, fmt=fmt, units=units)
    scale = SectionColorScaleSettings(
        mode="split_moho",
        moho_model="moho",
        moho_variable="moho_depth",
        upper=_band("RdBu"),
        lower=_band("coolwarm"),
        **band_changes,
    )
    return base.model_copy(
        update={"section_color_scale": scale, "models": (*base.models, model)}
    )


def test_uniform_mode_is_unchanged_and_ignores_band_settings() -> None:
    base = _shallow_config()
    baseline_fig, baseline_meta = _build(base)
    baseline_array = _array(baseline_fig.axes[0].collections[0])
    assert baseline_meta.section_color_scale is None
    assert baseline_meta.color_scale is not None

    uniform_with_leftover = base.model_copy(
        update={
            "section_color_scale": SectionColorScaleSettings(
                mode="uniform",
                boundary_depth=60.0,
                upper=_band("coolwarm"),
                lower=_band("viridis"),
            )
        }
    )
    figure, metadata = _build(uniform_with_leftover)
    assert metadata.section_color_scale is None
    assert metadata.color_scale is not None
    assert metadata.color_scale.colormap == "RdBu"
    assert metadata.color_scale.vmin == baseline_meta.color_scale.vmin
    assert len(figure.axes) == 2
    np.testing.assert_allclose(_array(figure.axes[0].collections[0]), baseline_array, equal_nan=True)


def test_fixed_depth_split_preserves_speeds_and_computes_independent_auto_ranges() -> None:
    base = _shallow_config()
    uniform_fig, uniform_meta = _build(base)
    uniform = _array(uniform_fig.axes[0].collections[0])
    assert uniform_meta.section_color_scale is None

    config = base.model_copy(update={"section_color_scale": _depth_scale()})
    figure, metadata = _build(config)
    split = metadata.section_color_scale
    assert split is not None and split.mode == "split_depth"
    assert metadata.color_scale is None
    assert split.boundary_depth_km == 60.0
    assert split.boundary_depths_km is None
    assert split.boundary_valid_samples == metadata.section.samples == 201
    assert split.boundary_missing_samples == 0
    assert split.unpartitioned_samples == 0
    assert len(figure.axes) == 3  # main axes + two colorbars

    upper = _array(figure.axes[0].collections[0])
    lower = _array(figure.axes[0].collections[1])
    depths = np.asarray(metadata.section.depths_km)[:, None]
    expected_upper = np.where(depths < 60.0, uniform, np.nan)
    expected_lower = np.where(depths >= 60.0, uniform, np.nan)
    np.testing.assert_allclose(upper, expected_upper, equal_nan=True)
    np.testing.assert_allclose(lower, expected_lower, equal_nan=True)

    # Both meshes together contain exactly every original finite speed sample;
    # there is no additional smoothing, synthetic value or boundary discontinuity.
    assert np.array_equal(
        np.isfinite(upper) | np.isfinite(lower), np.isfinite(uniform)
    )
    assert np.array_equal(
        np.where(np.isfinite(upper), upper, np.nan),
        np.where(np.isfinite(expected_upper), expected_upper, np.nan),
        equal_nan=True,
    )
    assert metadata.section.valid_samples == uniform_meta.section.valid_samples

    upper_rows = (np.asarray(metadata.section.depths_km) < 60.0)
    lower_rows = (np.asarray(metadata.section.depths_km) >= 60.0)
    upper_finite = uniform[upper_rows]
    lower_finite = uniform[lower_rows]
    assert split.upper.sample_count == int(upper_rows.sum() * uniform.shape[1])
    assert split.lower.sample_count == int(lower_rows.sum() * uniform.shape[1])
    assert split.upper.valid_values == int(np.isfinite(upper_finite).sum())
    assert split.lower.valid_values == int(np.isfinite(lower_finite).sum())
    assert split.upper.vmin == pytest.approx(np.nanmin(upper_finite))
    assert split.upper.vmax == pytest.approx(np.nanmax(upper_finite))
    assert split.lower.vmin == pytest.approx(np.nanmin(lower_finite))
    assert split.lower.vmax == pytest.approx(np.nanmax(lower_finite))
    assert split.upper.colormap == "RdBu"
    assert split.lower.colormap == "coolwarm"
    assert split.upper.label == "Upper (<60 km) · vs (km/s)"
    assert split.lower.label == "Lower (>=60 km) · vs (km/s)"
    assert split.upper.units == split.lower.units == "km/s"


def test_percentile_and_manual_ranges_are_independent_and_respect_masks() -> None:
    base = _shallow_config()
    uniform_fig, uniform_meta = _build(base)
    uniform = _array(uniform_fig.axes[0].collections[0])
    depth = np.asarray(uniform_meta.section.depths_km)[:, None]
    upper_values = uniform[depth[:, 0] < 60.0]
    finite_upper = upper_values[np.isfinite(upper_values)]

    scale = SectionColorScaleSettings(
        mode="split_depth",
        boundary_depth=60.0,
        upper=_band("RdBu", range_mode="percentile", percentile=(10.0, 90.0)),
        lower=_band("coolwarm", range_mode="fixed", range=(4.0, 4.5)),
    )
    figure, metadata = _build(base.model_copy(update={"section_color_scale": scale}))
    split = metadata.section_color_scale
    assert split is not None
    assert split.upper.range_mode == "percentile"
    assert split.upper.vmin == pytest.approx(np.percentile(finite_upper, 10.0))
    assert split.upper.vmax == pytest.approx(np.percentile(finite_upper, 90.0))
    assert split.upper.clamped_high > 0
    assert split.lower.range_mode == "fixed"
    assert (split.lower.vmin, split.lower.vmax) == (4.0, 4.5)
    assert split.lower.clamped_low > 0 or split.lower.clamped_high > 0
    assert split.upper.sample_count + split.lower.sample_count == uniform.size
    assert split.upper.valid_values == int(np.isfinite(upper_values).sum())
    assert len(figure.axes) == 3


def test_boundary_range_line_style_and_visibility_are_enforced() -> None:
    base = _shallow_config()
    invalid = base.model_copy(
        update={"section_color_scale": _depth_scale(boundary_depth=200.0)}
    )
    with pytest.raises(PreviewRenderError) as caught:
        _build(invalid)
    assert caught.value.code == "section_split_boundary_out_of_range"

    styled = _depth_scale(
        boundary_color="#c0392b", boundary_linewidth=1.7, boundary_linestyle="dotted"
    )
    figure, metadata = _build(base.model_copy(update={"section_color_scale": styled}))
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.boundary_visible is True
    boundary_lines = [
        line
        for line in figure.axes[0].lines
        if to_hex(line.get_color()).lower() == "#c0392b"
    ]
    assert len(boundary_lines) == 1
    assert boundary_lines[0].get_linewidth() == 1.7
    assert boundary_lines[0].get_linestyle() in {":", "dotted"}

    hidden = _depth_scale(
        boundary_color="#c0392b", boundary_linewidth=1.7, boundary_linestyle="dotted",
        boundary_visible=False,
    )
    hidden_fig, hidden_meta = _build(base.model_copy(update={"section_color_scale": hidden}))
    assert hidden_meta.section_color_scale is not None
    assert hidden_meta.section_color_scale.boundary_visible is False
    assert not [
        line
        for line in hidden_fig.axes[0].lines
        if to_hex(line.get_color()).lower() == "#c0392b"
    ]


def test_moho_grid_is_interpolated_on_the_actual_section_path() -> None:
    config = _moho_config(FIXTURES / "moho_grid.csv")
    figure, metadata = _build(config)
    split = metadata.section_color_scale
    assert split is not None and split.mode == "split_moho"
    assert split.moho_model == "moho"
    assert split.moho_variable == "moho_depth"
    assert split.moho_depth_datum == "sea_level"
    assert split.boundary_valid_samples == 201
    assert split.boundary_missing_samples == 0
    assert split.unpartitioned_samples == 0
    assert len(split.boundary_depths_km or []) == metadata.section.samples
    assert split.upper.label == "Crust · vs (km/s)"
    assert split.lower.label == "Mantle · vs (km/s)"

    profile = geodesic_samples(
        metadata.section.start,
        metadata.section.end,
        samples=metadata.section.samples,
    )
    table = np.genfromtxt(FIXTURES / "moho_grid.csv", delimiter=",", names=True)
    lons = np.unique(table["longitude"])
    lats = np.unique(table["latitude"])
    grid = table["depth"].reshape(len(lats), len(lons))
    independent = RegularGridInterpolator((lats, lons), grid)(
        np.column_stack([profile.latitude, profile.longitude])
    )
    actual = np.asarray(split.boundary_depths_km, dtype=float)
    np.testing.assert_allclose(actual, independent, atol=1e-8, rtol=0.0)
    assert np.max(actual) - np.min(actual) > 20.0
    assert split.upper.vmin < split.lower.vmin
    assert len(figure.axes) == 3

    # The actual split arrays still equal the original uniform speed samples
    # masked by the local Moho curve (no synthetic velocity interpolation).
    uniform_fig, uniform_meta = _build(_shallow_config())
    uniform = _array(uniform_fig.axes[0].collections[0])
    depths = np.asarray(metadata.section.depths_km)[:, None]
    np.testing.assert_allclose(
        _array(figure.axes[0].collections[0]),
        np.where(depths < actual[None, :], uniform, np.nan),
        equal_nan=True,
    )
    np.testing.assert_allclose(
        _array(figure.axes[0].collections[1]),
        np.where(depths >= actual[None, :], uniform, np.nan),
        equal_nan=True,
    )


def test_same_moho_netcdf_and_scatter_are_supported() -> None:
    grid_config = _moho_config(FIXTURES / "moho_grid.csv")
    grid_meta = _build(grid_config)[1]
    netcdf_meta = _build(_moho_config(FIXTURES / "moho_grid.nc", fmt="netcdf"))[1]
    assert grid_meta.section_color_scale is not None and netcdf_meta.section_color_scale is not None
    np.testing.assert_allclose(
        np.asarray(grid_meta.section_color_scale.boundary_depths_km, dtype=float),
        np.asarray(netcdf_meta.section_color_scale.boundary_depths_km, dtype=float),
        atol=1e-4,
    )
    assert netcdf_meta.section_color_scale.moho_depth_datum == "sea_level"

    scatter_config = _moho_config(FIXTURES / "moho_scatter.csv")
    figure, metadata = _build(scatter_config)
    split = metadata.section_color_scale
    assert split is not None
    assert split.boundary_valid_samples == 201
    assert split.boundary_missing_samples == 0
    assert len(figure.axes) == 3
    profile = geodesic_samples(
        metadata.section.start,
        metadata.section.end,
        samples=metadata.section.samples,
    )
    analytic = (
        42.0
        + 22.0 * np.sin(2.0 * np.pi * (profile.longitude - 107.0) / 10.0)
        + 4.0 * np.cos((profile.latitude - 30.0) / 10.0 * np.pi)
    )
    # Scatter uses triangle-linear interpolation in equal-area coordinates; the
    # agreement with the analytic curved surface is within the fixture resolution.
    assert np.nanmax(np.abs(np.asarray(split.boundary_depths_km) - analytic)) < 1.5


def test_moho_missing_does_not_extrapolate_or_fall_back_to_fixed_depth() -> None:
    config = _moho_config(FIXTURES / "moho_scatter_west_only.csv")
    figure, metadata = _build(config)
    split = metadata.section_color_scale
    assert split is not None
    assert split.boundary_missing_samples > 0
    assert split.boundary_valid_samples + split.boundary_missing_samples == 201
    assert split.unpartitioned_samples > 0
    assert any("Moho is missing" in warning for warning in metadata.warnings)
    assert any("Moho is missing" in warning for warning in split.warnings)
    assert any(value is None for value in (split.boundary_depths_km or []))
    assert split.boundary_depth_km is None
    missing_columns = [
        index for index, value in enumerate(split.boundary_depths_km or []) if value is None
    ]
    assert missing_columns
    upper = _array(figure.axes[0].collections[0])
    lower = _array(figure.axes[0].collections[1])
    assert not np.any(np.isfinite(upper[:, missing_columns]))
    assert not np.any(np.isfinite(lower[:, missing_columns]))
    assert len(figure.axes[0].get_legend().get_texts()) == 1
    assert "No Moho partition" in figure.axes[0].get_legend().get_texts()[0].get_text()
    assert any(collection.get_hatch() for collection in figure.axes[0].collections)

    # Independently recalculate auto ranges from the original valid speed array
    # and the finite Moho mask: unpartitioned speeds must not influence them.
    uniform_fig, uniform_meta = _build(_shallow_config())
    uniform = _array(uniform_fig.axes[0].collections[0])
    boundary = np.asarray([np.nan if value is None else value for value in (split.boundary_depths_km or [])])
    depth = np.asarray(metadata.section.depths_km)[:, None]
    upper_mask = depth < boundary[None, :]
    lower_mask = depth >= boundary[None, :]
    assert split.upper.valid_values == int(np.isfinite(uniform[upper_mask]).sum())
    assert split.lower.valid_values == int(np.isfinite(uniform[lower_mask]).sum())
    assert split.upper.vmin == pytest.approx(np.nanmin(uniform[upper_mask]))
    assert split.upper.vmax == pytest.approx(np.nanmax(uniform[upper_mask]))
    assert split.lower.vmin == pytest.approx(np.nanmin(uniform[lower_mask]))
    assert split.lower.vmax == pytest.approx(np.nanmax(uniform[lower_mask]))
    assert split.unpartitioned_samples == int(
        (np.isfinite(uniform) & ~(upper_mask | lower_mask)).sum()
    )
    assert metadata.section.valid_samples == uniform_meta.section.valid_samples


def test_moho_grid_gap_uses_nan_aware_interpolation_and_hatches_unpartitioned() -> None:
    config = _moho_config(FIXTURES / "moho_grid_with_gap.csv")
    figure, metadata = _build(config)
    split = metadata.section_color_scale
    assert split is not None and split.mode == "split_moho"
    assert split.boundary_valid_samples == 70
    assert split.boundary_missing_samples == 131
    assert split.unpartitioned_samples == 992
    assert any("Moho is missing at 131/201" in warning for warning in split.warnings)
    assert any(collection.get_hatch() for collection in figure.axes[0].collections)
    assert np.isfinite(np.asarray(split.boundary_depths_km, dtype=float)).sum() == 70


def test_moho_units_and_depth_datum_are_enforced(tmp_path: Path) -> None:
    table = np.genfromtxt(FIXTURES / "moho_grid.csv", delimiter=",", names=True)
    metre_path = tmp_path / "moho_metres.csv"
    with metre_path.open("w", encoding="utf-8") as handle:
        handle.write("longitude,latitude,depth\n")
        for row in table:
            handle.write(f"{row['longitude']},{row['latitude']},{row['depth'] * 1000.0}\n")
    km_meta = _build(_moho_config(FIXTURES / "moho_grid.csv"))[1]
    metre_meta = _build(
        _moho_config(metre_path, units="m")
    )[1]
    assert km_meta.section_color_scale is not None and metre_meta.section_color_scale is not None
    np.testing.assert_allclose(
        np.asarray(km_meta.section_color_scale.boundary_depths_km, dtype=float),
        np.asarray(metre_meta.section_color_scale.boundary_depths_km, dtype=float),
        atol=1e-8,
    )

    mismatch = _moho_config(FIXTURES / "moho_grid.csv")
    model = mismatch.models[-1].model_copy(update={"depth_datum": "surface"})
    mismatch = mismatch.model_copy(update={"models": (*mismatch.models[:-1], model)})
    with pytest.raises(PreviewRenderError) as caught:
        _build(mismatch)
    assert caught.value.code == "section_moho_depth_datum_mismatch"

    unknown = _moho_config(FIXTURES / "moho_grid.csv")
    model = unknown.models[-1].model_copy(update={"depth_datum": "unspecified"})
    unknown = unknown.model_copy(update={"models": (*unknown.models[:-1], model)})
    with pytest.raises(PreviewRenderError) as caught_unknown:
        _build(unknown)
    assert caught_unknown.value.code == "section_moho_depth_datum_required"

    not_surface = _shallow_config().model_copy(
        update={
            "section_color_scale": SectionColorScaleSettings(
                mode="split_moho",
                moho_model="fft",
                moho_variable="vs",
                upper=_band("RdBu"),
                lower=_band("coolwarm"),
            )
        }
    )
    with pytest.raises(PreviewRenderError) as caught_not_surface:
        _build(not_surface)
    assert caught_not_surface.value.code == "section_moho_model_not_2d"


@pytest.mark.parametrize("position", ["right", "left", "top", "bottom"])
def test_split_colorbar_positions_place_both_bars_on_the_requested_side(position: str) -> None:
    base = _shallow_config()
    scale = _depth_scale(
        upper=_band("RdBu", colorbar_position=position),
        lower=_band("coolwarm", colorbar_position=position),
    )
    figure, metadata = _build(base.model_copy(update={"section_color_scale": scale}))
    assert len(figure.axes) == 3
    assert metadata.section_color_scale is not None
    main = figure.axes[0].get_position()
    upper_axes = figure.axes[1].get_position()
    lower_axes = figure.axes[2].get_position()
    if position == "right":
        assert upper_axes.x0 > main.x1 and lower_axes.x0 > main.x1
    elif position == "left":
        assert upper_axes.x1 < main.x0 and lower_axes.x1 < main.x0
    elif position == "top":
        assert upper_axes.y0 > main.y1 and lower_axes.y0 > main.y1
    else:
        assert upper_axes.y1 < main.y0 and lower_axes.y1 < main.y0
    assert upper_axes.width == pytest.approx(lower_axes.width)
    assert upper_axes.height == pytest.approx(lower_axes.height)
    assert upper_axes.x0 < lower_axes.x0
    if position in {"left", "right"}:
        assert upper_axes.y0 == pytest.approx(lower_axes.y0)
    else:
        assert upper_axes.y0 == pytest.approx(lower_axes.y0)
        assert upper_axes.x1 < lower_axes.x0
    label_axis = "yaxis" if position in {"left", "right"} else "xaxis"
    assert getattr(figure.axes[1], label_axis).label.get_text() == metadata.section_color_scale.upper.label
    assert getattr(figure.axes[2], label_axis).label.get_text() == metadata.section_color_scale.lower.label


def test_bottom_split_colorbars_share_one_horizontal_row_below_the_axes() -> None:
    base = _shallow_config()
    scale = _depth_scale(
        upper=_band("RdBu", colorbar_position="bottom"),
        lower=_band("coolwarm", colorbar_position="bottom"),
    )
    figure, metadata = _build(base.model_copy(update={"section_color_scale": scale}))
    assert len(figure.axes) == 3
    main = figure.axes[0].get_position()
    upper_axes = figure.axes[1].get_position()
    lower_axes = figure.axes[2].get_position()
    # One row: equal bottom/height, both fully below the section axes.
    assert upper_axes.y0 == pytest.approx(lower_axes.y0)
    assert upper_axes.y1 == pytest.approx(lower_axes.y1)
    assert upper_axes.y1 < main.y0
    assert lower_axes.y1 < main.y0
    # Horizontal bars, upper then lower, with a gap and no overlap.
    assert upper_axes.width > upper_axes.height
    assert lower_axes.width > lower_axes.height
    assert upper_axes.x1 < lower_axes.x0
    assert upper_axes.width == pytest.approx(lower_axes.width)
    # The row is centred under the axes and keeps the shared length ratio.
    assert (upper_axes.x0 + lower_axes.x1) / 2.0 == pytest.approx(
        (main.x0 + main.x1) / 2.0
    )
    assert lower_axes.x1 - upper_axes.x0 == pytest.approx(
        main.width * base.style.colorbar_length_ratio
    )
    assert figure.axes[1].xaxis.label.get_text() == metadata.section_color_scale.upper.label
    assert figure.axes[2].xaxis.label.get_text() == metadata.section_color_scale.lower.label
    assert figure.axes[1].get_xlim() != figure.axes[2].get_xlim()
    # Y ticks belong to the vertical orientation; horizontal bars use x ticks/labels.
    assert figure.axes[1].yaxis.label.get_text() == ""
    assert metadata.section_color_scale.upper.label == "Upper (<60 km) · vs (km/s)"


def test_bottom_split_colorbar_with_one_visible_band_uses_the_full_row() -> None:
    base = _shallow_config()
    scale = _depth_scale(
        upper=_band("RdBu", colorbar_position="bottom"),
        lower=_band("coolwarm", colorbar_position="bottom", show_colorbar=False),
    )
    figure, metadata = _build(base.model_copy(update={"section_color_scale": scale}))
    assert len(figure.axes) == 2
    main = figure.axes[0].get_position()
    bar = figure.axes[1].get_position()
    assert bar.y1 < main.y0 and bar.width > bar.height
    assert bar.width == pytest.approx(main.width * base.style.colorbar_length_ratio)
    assert (bar.x0 + bar.x1) / 2.0 == pytest.approx((main.x0 + main.x1) / 2.0)
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.lower.show_colorbar is False


def test_narrow_bottom_split_colorbar_labels_stay_separate_and_inside() -> None:
    base = _shallow_config()
    narrow = base.model_copy(
        update={
            "layout": base.layout.model_copy(update={"width_cm": 8.5, "width_unit": "cm"}),
            "style": default_project_config().style,
        }
    )
    scale = _depth_scale(
        upper=_band("RdBu", colorbar_position="bottom"),
        lower=_band("coolwarm", colorbar_position="bottom"),
    )
    figure, metadata = _build(narrow.model_copy(update={"section_color_scale": scale}))
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    width_px, height_px = figure.canvas.get_width_height()
    first, second = (axis.xaxis.label.get_window_extent(renderer) for axis in figure.axes[1:])
    assert first.x1 <= second.x0
    for text in (first, second):
        assert text.x0 >= -0.5 and text.y0 >= -0.5
        assert text.x1 <= width_px + 0.5 and text.y1 <= height_px + 0.5
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.upper.label == "Upper (<60 km) · vs (km/s)"
    assert metadata.section_color_scale.lower.label == "Lower (>=60 km) · vs (km/s)"


def test_split_bands_ignore_the_top_level_map_colorbar_position() -> None:
    base = _shallow_config()
    scale = _depth_scale(
        upper=_band("RdBu", colorbar_position="right"),
        lower=_band("coolwarm", colorbar_position="right"),
    )
    baseline = _build(base.model_copy(update={"section_color_scale": scale}))[0]
    moved = base.model_copy(
        update={
            "colormap": base.colormap.model_copy(update={"colorbar_position": "bottom"}),
            "section_color_scale": scale,
        }
    )
    current = _build(moved)[0]
    assert [axis.get_position().bounds for axis in current.axes] == [
        axis.get_position().bounds for axis in baseline.axes
    ]
