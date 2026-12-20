from __future__ import annotations

import io
import shutil
from pathlib import Path

from PIL import Image

from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.render.engine import (
    build_model_map_figure,
    build_section_figure,
    render_export_bytes,
)
from seiscanvas.render.publication import PUBLICATION_FONT_CHAIN
from seiscanvas.server.state import ProjectState

SUITE = "tests/fixtures/synthetic"


def _project(repo_root: Path, tmp_path: Path):
    target = tmp_path / "project"
    shutil.copytree(repo_root / SUITE, target)
    loaded = load_project_file(target / "seiscanvas.toml")
    config = loaded.config.model_copy(update={"style": default_project_config().style})
    state = ProjectState(config, source_path=loaded.path)
    return state, target


def test_default_publication_style_is_the_documented_typographic_system() -> None:
    style = default_project_config().style
    assert style.font_family == "Helvetica"
    assert style.font_size == style.axis_label_size == style.colorbar_label_size == 9.0
    assert style.tick_label_size == style.colorbar_tick_size == style.annotation_size == 8.0
    assert style.title_size == 10.0
    assert style.axis_line_width == 0.8
    assert style.major_tick_width == 0.6
    assert style.background == "white"
    assert PUBLICATION_FONT_CHAIN == (
        "Helvetica",
        "Arial",
        "Liberation Sans",
        "DejaVu Sans",
    )


def test_publication_font_fallback_order(monkeypatch) -> None:
    from matplotlib.font_manager import FontProperties

    from seiscanvas.render import publication

    original_findfont = publication.font_manager.findfont
    attempts: list[str] = []

    def fake_findfont(properties, *args, **kwargs):
        family = properties.get_family()[0]
        attempts.append(str(family))
        if family in {"Helvetica", "Arial"}:
            raise ValueError("simulated missing font")
        if family == "Liberation Sans":
            return original_findfont(FontProperties(family="DejaVu Sans"))
        raise ValueError("unexpected candidate")

    monkeypatch.setattr(publication.font_manager, "findfont", fake_findfont)
    publication.resolve_font.cache_clear()
    try:
        family, _path, substituted = publication.resolve_font("Helvetica")
        assert attempts == ["Helvetica", "Arial", "Liberation Sans"]
        assert family == "DejaVu Sans"
        assert substituted is True
    finally:
        publication.resolve_font.cache_clear()


def test_applied_map_and_section_figure_typography(repo_root: Path, tmp_path: Path) -> None:
    state, _project_dir = _project(repo_root, tmp_path)
    figure, metadata, _prep = build_model_map_figure(
        state.config, state.data, state.base_dir, dpi=150
    )
    figure.canvas.draw()
    axes = figure.axes[0]
    colorbar_axes = figure.axes[1]
    assert metadata.font.requested == "Helvetica"
    assert metadata.font.resolved in PUBLICATION_FONT_CHAIN
    assert axes.xaxis.label.get_fontsize() == 9.0
    assert axes.yaxis.label.get_fontsize() == 9.0
    assert {label.get_fontsize() for label in axes.get_xticklabels()} == {8.0}
    assert {label.get_fontsize() for label in axes.get_yticklabels()} == {8.0}
    assert axes.title.get_fontsize() == 10.0
    assert {spine.get_linewidth() for spine in axes.spines.values()} == {0.8}
    assert axes.xaxis.get_major_ticks()[0].tick1line.get_markeredgewidth() == 0.6
    assert axes.xaxis.get_minorticklocs().size > 0
    assert colorbar_axes.yaxis.label.get_fontsize() == 9.0
    assert {label.get_fontsize() for label in colorbar_axes.get_yticklabels()} == {8.0}
    colorbar = getattr(colorbar_axes, "_colorbar", None)
    assert colorbar is not None
    assert colorbar.outline.get_linewidth() == 0.5
    # The publication map title is concise: variable/units plus the physical level.
    assert "relative" not in axes.get_title()
    assert "depth 300 km" in axes.get_title()

    section_config = state.config.model_copy(
        update={"view": state.config.view.model_copy(update={"type": "section"})}
    )
    section_state = ProjectState(section_config, source_path=state.source_path)
    section_figure, section_metadata = build_section_figure(
        section_state.config, section_state.data, section_state.base_dir, dpi=150
    )
    section_figure.canvas.draw()
    section_axes = section_figure.axes[0]
    assert section_metadata.font.requested == "Helvetica"
    assert section_axes.xaxis.label.get_fontsize() == 9.0
    assert section_axes.yaxis.label.get_fontsize() == 9.0
    assert section_axes.title.get_fontsize() == 10.0
    assert {label.get_fontsize() for label in section_axes.get_xticklabels()} == {8.0}
    assert {label.get_fontsize() for label in section_axes.get_yticklabels()} == {8.0}


def test_png_dpi_and_publication_font_exports_are_consistent(
    repo_root: Path, tmp_path: Path
) -> None:
    state, project = _project(repo_root, tmp_path)
    for dpi, expected_width in ((300, 2126), (600, 4252)):
        png, export = render_export_bytes(
            state.config, state.data, state.base_dir, target="map", fmt="png", dpi=dpi
        )
        assert export["dpi"] == dpi
        metadata = export["image_metadata"]["image"]
        assert metadata["dpi"] == dpi
        assert metadata["width_px"] == expected_width
        image = Image.open(io.BytesIO(png))
        assert image.size == (metadata["width_px"], metadata["height_px"])
        assert round(image.info["dpi"][0]) == dpi
        # The export and the figure built from the same settings describe the
        # same scientific canvas; only the raster resolution differs.
        assert abs(metadata["height_px"] / metadata["width_px"] - 1097 / 1063) < 0.001

    pdf_map, _ = render_export_bytes(
        state.config, state.data, state.base_dir, target="map", fmt="pdf", dpi=300
    )
    assert pdf_map.startswith(b"%PDF")
    assert b"/Type3" not in pdf_map
    assert b"/CIDFontType2" in pdf_map
    assert b"/FontFile2" in pdf_map

    svg_map, _ = render_export_bytes(
        state.config, state.data, state.base_dir, target="map", fmt="svg", dpi=300
    )
    map_svg = svg_map.decode("utf-8")
    assert "<text" in map_svg
    assert "font-family: 'Helvetica', 'Arial', 'Liberation Sans', 'DejaVu Sans'" in map_svg
    assert "<path" in map_svg
    # Continuous terrain/grid rasters are embedded images; axes, text and
    # overlays remain vector objects.  This keeps the SVG editable and small.
    assert len(svg_map) < 1_000_000

    pdf_section, _ = render_export_bytes(
        state.config.model_copy(
            update={"view": state.config.view.model_copy(update={"type": "section"})}
        ),
        state.data,
        state.base_dir,
        target="section",
        fmt="pdf",
        dpi=300,
    )
    assert pdf_section.startswith(b"%PDF")
    assert b"/Type3" not in pdf_section
    section_svg, _ = render_export_bytes(
        state.config.model_copy(
            update={"view": state.config.view.model_copy(update={"type": "section"})}
        ),
        state.data,
        state.base_dir,
        target="section",
        fmt="svg",
        dpi=300,
    )
    assert b"<text" in section_svg


def test_missing_glyph_warning_is_absent_for_publication_titles(repo_root: Path, tmp_path: Path) -> None:
    state, _project_dir = _project(repo_root, tmp_path)
    import warnings

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build_model_map_figure(state.config, state.data, state.base_dir, dpi=150)
        section = state.config.model_copy(
            update={"view": state.config.view.model_copy(update={"type": "section"})}
        )
        build_section_figure(section, state.data, state.base_dir, dpi=150)
    glyph_warnings = [item for item in caught if "Glyph" in str(item.message)]
    assert glyph_warnings == []
