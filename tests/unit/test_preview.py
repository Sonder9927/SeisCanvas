from __future__ import annotations

import io

import pytest
from PIL import Image

from seiscanvas.project.config import default_project_config
from seiscanvas.project.schema import LayoutSettings, MapSettings, StyleSettings
from seiscanvas.render.preview import (
    PREVIEW_DPI,
    PreviewRenderError,
    render_preview,
)


def test_default_preview_is_deterministic_and_nonblank() -> None:
    config = default_project_config()
    first = render_preview(config)
    second = render_preview(config)
    assert first.png == second.png
    assert first.metadata == second.metadata

    with Image.open(io.BytesIO(first.png)) as image:
        assert image.format == "PNG"
        assert image.size == (
            first.metadata.image.width_px,
            first.metadata.image.height_px,
        )
        # A blank white PNG would compress to a tiny image. Require visible
        # drawing (frame, labels, graticule) in addition to coordinate tests.
        extrema = image.convert("RGB").getextrema()
        assert any(low < high for low, high in extrema)
        histogram = image.convert("L").histogram()
        dark_pixels = sum(histogram[:100])
        assert dark_pixels > 1_000


def test_width_cm_controls_bitmap_width_while_height_follows_map_aspect() -> None:
    config = default_project_config().model_copy(
        update={"layout": LayoutSettings(width_cm=12.0)}
    )
    rendered = render_preview(config)
    assert rendered.metadata.image.width_px == round(12.0 / 2.54 * PREVIEW_DPI)
    bbox = rendered.metadata.axes_bbox_px
    projection = rendered.metadata.projection
    assert (bbox.right - bbox.left) / (bbox.bottom - bbox.top) == pytest.approx(
        (projection.x_max - projection.x_min) / (projection.y_max - projection.y_min),
        rel=1e-10,
    )
    assert rendered.metadata.image.height_px != 1241


def test_missing_requested_font_is_reported_as_an_explicit_substitution() -> None:
    config = default_project_config().model_copy(
        update={"style": StyleSettings(font_family="SeisCanvas Missing Font 12345")}
    )
    metadata = render_preview(config).metadata
    assert metadata.font.requested == "SeisCanvas Missing Font 12345"
    assert metadata.font.substituted is True
    assert metadata.font.resolved != metadata.font.requested
    # A missing requested font falls through Helvetica -> Arial -> Liberation
    # Sans -> DejaVu Sans.  On this host Helvetica is the first available.
    assert metadata.font.resolved in {
        "Helvetica",
        "Arial",
        "Liberation Sans",
        "DejaVu Sans",
    }


def test_default_publication_font_is_reported_with_its_fallback_chain() -> None:
    metadata = render_preview(default_project_config()).metadata
    assert metadata.font.requested == "Helvetica"
    assert metadata.font.resolved in {
        "Helvetica",
        "Arial",
        "Liberation Sans",
        "DejaVu Sans",
    }
    if metadata.font.substituted:
        # CI images without the preferred font must say so explicitly.
        assert metadata.font.resolved != "Helvetica"
    else:
        assert metadata.font.resolved == "Helvetica"


def test_invalid_background_is_a_clear_preview_error() -> None:
    config = default_project_config().model_copy(
        update={"style": StyleSettings(background="not-a-colour")}
    )
    with pytest.raises(PreviewRenderError) as caught:
        render_preview(config)
    assert caught.value.code == "invalid_background"


def test_extreme_layout_is_rejected_instead_of_silently_stretching() -> None:
    config = default_project_config().model_copy(
        update={"map": MapSettings(region=(0.0, 10.0, 0.0, 0.01))}
    )
    with pytest.raises(PreviewRenderError) as caught:
        render_preview(config)
    assert caught.value.code == "preview_too_small"


def test_renderer_does_not_depend_on_pyplot_global_state() -> None:
    # Importing pyplot anywhere in the renderer would make this assertion fail
    # by polluting sys.modules in a fresh interpreter. This test runs in the
    # project interpreter, so check the module source boundary itself.
    import seiscanvas.render.preview as preview_module

    source = preview_module.__loader__.get_source(preview_module.__name__)  # type: ignore[union-attr]
    assert source is not None
    assert "import matplotlib.pyplot" not in source
    assert "from matplotlib import pyplot" not in source
