from __future__ import annotations

import io
from html import unescape
from pathlib import Path

import pytest
from PIL import Image

from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.project.schema import ColormapSettings, ModelSettings, SectionColorScaleSettings
from seiscanvas.render.engine import build_section_figure, render_export_bytes
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_CONFIG = ROOT / "tests/fixtures/synthetic" / "seiscanvas.toml"
MOHO = ROOT / "tests" / "fixtures" / "dual_color_scale" / "moho_grid.csv"


def _config(mode: str):
    base = load_project_file(SYNTHETIC_CONFIG).config
    config = base.model_copy(
        update={
            "style": default_project_config().style,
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
    upper = ColormapSettings(name="RdBu", range_mode="auto", symmetric=False)
    lower = ColormapSettings(name="coolwarm", range_mode="auto", symmetric=False)
    if mode == "fixed":
        scale = SectionColorScaleSettings(
            mode="split_depth", boundary_depth=60.0, upper=upper, lower=lower
        )
        return config.model_copy(update={"section_color_scale": scale})
    moho = ModelSettings.model_validate(
        {
            "id": "moho",
            "name": "Synthetic undulating Moho",
            "path": str(MOHO),
            "format": "table",
            "header": True,
            "delimiter": "comma",
            "columns": {"longitude": "longitude", "latitude": "latitude", "depth": "moho_depth"},
            "units": {"moho_depth": "km"},
            "representation": "absolute",
            "quantity": "moho_depth",
            "depth_datum": "sea_level",
            "depth_positive": "down",
        }
    )
    scale = SectionColorScaleSettings(
        mode="split_moho",
        moho_model="moho",
        moho_variable="moho_depth",
        upper=upper,
        lower=lower,
    )
    return config.model_copy(update={"section_color_scale": scale, "models": (*config.models, moho)})


@pytest.mark.parametrize(("mode", "upper_label", "lower_label"), [
    ("fixed", "Upper (<60 km)", "Lower (>=60 km)"),
    ("moho", "Crust", "Mantle"),
])
def test_split_exports_are_consistent_and_publication_styled(
    mode: str, upper_label: str, lower_label: str
) -> None:
    config = _config(mode)
    state = ProjectState(config, source_path=SYNTHETIC_CONFIG)
    figure, preview = build_section_figure(
        state.config, state.data, state.base_dir, dpi=150
    )
    assert preview.section_color_scale is not None
    assert len(figure.axes) == 3

    png300, extra = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="png", dpi=300
    )
    png600, extra600 = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="png", dpi=600
    )
    meta = extra["image_metadata"]
    meta600 = extra600["image_metadata"]
    # The exported scientific/scale metadata is the same as a preview built from
    # the shared builder; only pixel resolution and DPI change.
    assert meta["section_color_scale"] == preview.model_dump(mode="json")["section_color_scale"]
    assert meta["section"] == preview.model_dump(mode="json")["section"]
    assert meta["image"]["dpi"] == 300
    assert meta600["image"]["dpi"] == 600
    assert meta600["image"]["width_px"] == 2 * meta["image"]["width_px"]
    assert meta600["image"]["height_px"] == 2 * meta["image"]["height_px"]
    image = Image.open(io.BytesIO(png300))
    assert image.size == (meta["image"]["width_px"], meta["image"]["height_px"])
    assert round(image.info["dpi"][0]) == 300
    image600 = Image.open(io.BytesIO(png600))
    assert image600.size == (meta600["image"]["width_px"], meta600["image"]["height_px"])
    assert round(image600.info["dpi"][0]) == 600

    pdf, _ = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="pdf", dpi=300
    )
    assert pdf.startswith(b"%PDF")
    assert b"/Type3" not in pdf
    assert b"/CIDFontType2" in pdf
    assert b"/FontFile2" in pdf

    svg, _ = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="svg", dpi=300
    )
    svg_text = unescape(svg.decode("utf-8"))
    assert "<text" in svg_text
    assert upper_label in svg_text and lower_label in svg_text
    assert "vs (km/s)" in svg_text
    assert "font-family: 'Helvetica'" in svg_text
    assert len(svg) < 500_000


def test_two_colorbars_can_be_shown_or_hidden_independently() -> None:
    base = _config("fixed")
    for upper_show, lower_show, expected_axes in (
        (True, True, 3),
        (True, False, 2),
        (False, True, 2),
        (False, False, 1),
    ):
        up = base.section_color_scale.upper.model_copy(update={"show_colorbar": upper_show})
        lo = base.section_color_scale.lower.model_copy(update={"show_colorbar": lower_show})
        scale = base.section_color_scale.model_copy(update={"upper": up, "lower": lo})
        state = ProjectState(
            base.model_copy(update={"section_color_scale": scale}),
            source_path=SYNTHETIC_CONFIG,
        )
        figure, metadata = build_section_figure(
            state.config, state.data, state.base_dir, dpi=150
        )
        assert len(figure.axes) == expected_axes
        assert metadata.section_color_scale is not None
        assert metadata.section_color_scale.upper.show_colorbar is upper_show
        assert metadata.section_color_scale.lower.show_colorbar is lower_show
        assert metadata.section_color_scale.upper.vmin is not None
        assert metadata.section_color_scale.lower.vmin is not None


def test_bottom_split_colorbars_share_the_export_figure_builder() -> None:
    base = _config("fixed")
    upper = base.section_color_scale.upper.model_copy(update={"colorbar_position": "bottom"})
    lower = base.section_color_scale.lower.model_copy(update={"colorbar_position": "bottom"})
    scale = base.section_color_scale.model_copy(update={"upper": upper, "lower": lower})
    state = ProjectState(
        base.model_copy(update={"section_color_scale": scale}), source_path=SYNTHETIC_CONFIG
    )
    figure, _metadata = build_section_figure(
        state.config, state.data, state.base_dir, dpi=150
    )
    main = figure.axes[0].get_position()
    assert all(axis.get_position().y1 < main.y0 for axis in figure.axes[1:])
    assert figure.axes[1].get_position().y0 == pytest.approx(
        figure.axes[2].get_position().y0
    )
    png, extra = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="png", dpi=300
    )
    image = Image.open(io.BytesIO(png))
    assert image.size == (
        extra["image_metadata"]["image"]["width_px"],
        extra["image_metadata"]["image"]["height_px"],
    )
    svg, _ = render_export_bytes(
        state.config, state.data, state.base_dir, target="section", fmt="svg", dpi=300
    )
    svg_text = unescape(svg.decode("utf-8"))
    assert "Upper (<60 km) · vs (km/s)" in svg_text
    assert "Lower (>=60 km) · vs (km/s)" in svg_text
