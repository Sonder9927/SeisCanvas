from __future__ import annotations

from pathlib import Path

import pytest
from matplotlib.text import Text

from seiscanvas.io.registry import load_project_data
from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.project.schema import ColormapSettings, SectionColorScaleSettings
from seiscanvas.render.engine import build_model_map_figure, build_section_figure

SUITE = "tests/fixtures/synthetic"


def _map_figure(repo_root: Path, source: str, width_cm: float):
    loaded = load_project_file(repo_root / SUITE / source)
    config = loaded.config.model_copy(
        update={
            "style": default_project_config().style,
            "layout": loaded.config.layout.model_copy(
                update={"width_cm": width_cm, "width_unit": "cm"}
            ),
        }
    )
    data = load_project_data(config, loaded.path.parent)
    return build_model_map_figure(config, data, loaded.path.parent, dpi=300)[0]


def _text_boxes(figure):
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    boxes = []
    for text in figure.findobj(Text):
        if not text.get_visible() or not text.get_text().strip():
            continue
        extent = text.get_window_extent(renderer)
        boxes.append((text.get_text(), float(extent.x0), float(extent.y0), float(extent.x1), float(extent.y1)))
    return boxes


def _overlaps(boxes) -> list[tuple[str, str]]:
    found = []
    for index, first in enumerate(boxes):
        for second in boxes[index + 1 :]:
            x = min(first[3], second[3]) - max(first[1], second[1])
            y = min(first[4], second[4]) - max(first[2], second[2])
            if x > 2 and y > 2:
                found.append((first[0], second[0]))
    return found


@pytest.mark.parametrize("source", ["hole.toml", "tpwt.toml", "seiscanvas.toml"])
def test_narrow_8_5_cm_map_thins_crowded_longitude_labels_only(
    repo_root: Path, source: str
) -> None:
    figure = _map_figure(repo_root, source, 8.5)
    figure.canvas.draw()
    axes = figure.axes[0]
    labels = [label for label in axes.get_xticklabels() if label.get_text()]
    visible = [label.get_text() for label in labels if label.get_visible()]
    assert len(visible) < len(axes.get_xticks()), "narrow map must hide a colliding label"
    assert len(visible) >= 3
    assert _overlaps(_text_boxes(figure)) == []
    width_px, height_px = figure.canvas.get_width_height()
    for _text, x0, y0, x1, y1 in _text_boxes(figure):
        assert x0 >= -0.5 and y0 >= -0.5
        assert x1 <= width_px + 0.5 and y1 <= height_px + 0.5


def test_12_cm_map_keeps_all_longitude_labels(repo_root: Path, source: str = "hole.toml") -> None:
    figure = _map_figure(repo_root, source, 12.0)
    figure.canvas.draw()
    axes = figure.axes[0]
    labels = [label for label in axes.get_xticklabels() if label.get_text()]
    assert len(axes.get_xticks()) == 5
    assert len(labels) == 5 and all(label.get_visible() for label in labels)
    assert _overlaps(_text_boxes(figure)) == []


@pytest.mark.parametrize("width_cm", [8.5, 12.0, 17.5])
def test_split_section_long_colorbar_labels_stay_inside_at_each_width(
    repo_root: Path, width_cm: float
) -> None:
    loaded = load_project_file(repo_root / SUITE / "seiscanvas.toml")
    config = loaded.config.model_copy(
        update={
            "style": default_project_config().style,
            "layout": loaded.config.layout.model_copy(
                update={"width_cm": width_cm, "width_unit": "cm"}
            ),
            "view": loaded.config.view.model_copy(update={"type": "section"}),
            "section_color_scale": SectionColorScaleSettings(
                mode="split_depth",
                boundary_depth=300.0,
                upper=ColormapSettings(name="RdBu", range_mode="auto", symmetric=False),
                lower=ColormapSettings(name="coolwarm", range_mode="auto", symmetric=False),
            ),
        }
    )
    data = load_project_data(config, loaded.path.parent)
    figure, metadata = build_section_figure(config, data, loaded.path.parent, dpi=300)
    figure.canvas.draw()
    width_px, height_px = figure.canvas.get_width_height()
    boxes = _text_boxes(figure)
    assert _overlaps(boxes) == []
    for _text, x0, y0, x1, y1 in boxes:
        assert x0 >= -0.5 and y0 >= -0.5
        assert x1 <= width_px + 0.5 and y1 <= height_px + 0.5
    assert len(figure.axes) == 3
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.upper.label == "Upper (<300 km) · vs (%)"
    assert metadata.section_color_scale.lower.label == "Lower (>=300 km) · vs (%)"
