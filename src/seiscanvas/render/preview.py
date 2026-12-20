"""The single Stage 0 Matplotlib (Agg) preview of the default map.

The figure shows a coordinate frame and graticule only: no terrain, coastline
or model data are invented. All drawing uses an object-oriented ``Figure`` and
``FigureCanvasAgg``; mutable pyplot global state is never touched.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import is_color_like, to_rgba
from matplotlib.figure import Figure
from matplotlib.ticker import FixedLocator

from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.models import (
    AxesBBoxPx,
    BasemapInfo,
    FontInfo,
    GraticuleInfo,
    ImageInfo,
    MapBounds,
    PreviewMetadata,
)
from seiscanvas.render.projection import lonlat_to_projected, projection_info
from seiscanvas.render.publication import (
    PublicationStyle,
    apply_axis_presentation,
)
from seiscanvas.render.publication import resolve_font as _resolve_font

PREVIEW_DPI = 150
_MARGINS_IN = {"left": 0.85, "right": 0.30, "top": 0.30, "bottom": 0.75}
# The default, page-like preview is a physical figure (width from layout.width_cm)
# rather than a square bitmap; the height follows the true Mercator aspect.
_MIN_AXES_HEIGHT_PX = 100
_MAX_IMAGE_HEIGHT_PX = 6000


class PreviewRenderError(ValueError):
    """A user-facing preview rendering failure with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class RenderedPreview:
    """PNG bytes plus the metadata needed for pixel↔geographic queries."""

    png: bytes
    metadata: PreviewMetadata


def _nice_step(span: float, target_ticks: int = 5) -> float:
    raw = span / target_ticks
    exponent = math.floor(math.log10(raw))
    fraction = raw / 10**exponent
    if fraction <= 1:
        mantissa = 1.0
    elif fraction <= 2:
        mantissa = 2.0
    elif fraction <= 2.5:
        mantissa = 2.5
    elif fraction <= 5:
        mantissa = 5.0
    else:
        mantissa = 10.0
    return mantissa * 10**exponent


def _step_decimals(step: float) -> int:
    text = f"{step:.10f}".rstrip("0").rstrip(".")
    return len(text.split(".", 1)[1]) if "." in text else 0


def _tick_values(low: float, high: float, step: float) -> tuple[float, ...]:
    decimals = _step_decimals(step)
    first = math.ceil(low / step - 1e-9)
    last = math.floor(high / step + 1e-9)
    return tuple(round(index * step, decimals + 2) for index in range(first, last + 1))


def _format_degree(value: float, decimals: int, *, axis: str) -> str:
    if abs(value) < 1e-12:
        return "0°"
    hemisphere = ("E" if value > 0 else "W") if axis == "lon" else ("N" if value > 0 else "S")
    return f"{abs(value):.{decimals}f}°{hemisphere}"


def _contrast_colors(background: str) -> tuple[str, str, str]:
    red, green, blue, _alpha = to_rgba(background)
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    if luminance < 0.45:
        return "#e2e8f0", "#64748b", "#94a3b8"
    return "#1e293b", "#cbd5e1", "#334155"


def _layout_pixels(config: ProjectConfig, spandata: tuple[float, float]) -> tuple[int, int, dict]:
    """Return image width/height and axes position in image pixels."""

    dpi = PREVIEW_DPI
    width_px = int(round(config.layout.width_cm / 2.54 * dpi))
    margins = {name: int(round(inches * dpi)) for name, inches in _MARGINS_IN.items()}
    axes_width = width_px - margins["left"] - margins["right"]
    if axes_width < _MIN_AXES_HEIGHT_PX:
        raise PreviewRenderError("preview_too_small", "layout.width_cm is too small for map labels")
    x_span, y_span = spandata
    aspect = x_span / y_span
    axes_height = axes_width / aspect
    if axes_height < _MIN_AXES_HEIGHT_PX:
        raise PreviewRenderError(
            "preview_too_small",
            "the map region is too flat for readable coordinate labels at this width",
        )
    height_px = int(round(margins["top"] + axes_height + margins["bottom"]))
    if height_px > _MAX_IMAGE_HEIGHT_PX:
        raise PreviewRenderError(
            "preview_too_large", "the map region is too tall for an interactive preview"
        )
    # Expand the top margin by the rounding difference instead of stretching the
    # map: the axes keep the exact projected width:height ratio.
    top_margin = height_px - margins["bottom"] - axes_height
    if top_margin < 0:
        height_px = int(math.ceil(margins["top"] + axes_height + margins["bottom"]))
        top_margin = height_px - margins["bottom"] - axes_height
    position = {
        "left": float(margins["left"]),
        "bottom": float(margins["bottom"]),
        "width": float(axes_width),
        "height": float(axes_height),
        "top": top_margin,
        "height_px": height_px,
        "width_px": width_px,
    }
    return width_px, height_px, position


def render_preview(config: ProjectConfig) -> RenderedPreview:
    """Render the Stage 0 default map preview and its coordinate metadata."""

    if config.view.type != "map":
        raise PreviewRenderError("unsupported_view", "only the map view exists in Stage 0")
    if config.map.projection != "mercator":
        raise PreviewRenderError("unsupported_projection", "Stage 0 supports Mercator only")
    if not is_color_like(config.style.background):
        raise PreviewRenderError(
            "invalid_background", f"style.background is not a valid colour: {config.style.background!r}"
        )

    bounds = MapBounds(
        west=float(config.map.region[0]),
        east=float(config.map.region[1]),
        south=float(config.map.region[2]),
        north=float(config.map.region[3]),
    )
    try:
        projection = projection_info(bounds)
    except Exception as exc:  # pyproj errors are user-facing render errors
        raise PreviewRenderError("projection_failed", f"cannot project the map region: {exc}") from exc

    x_span = projection.x_max - projection.x_min
    y_span = projection.y_max - projection.y_min
    width_px, height_px, position = _layout_pixels(config, (x_span, y_span))

    family, font_path, substituted = _resolve_font(config.style.font_family)
    foreground, grid_color, spine_color = _contrast_colors(config.style.background)

    figure = Figure(
        figsize=(width_px / PREVIEW_DPI, height_px / PREVIEW_DPI),
        dpi=PREVIEW_DPI,
        facecolor=config.style.background,
        edgecolor=config.style.background,
    )
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_axes(
        (
            position["left"] / width_px,
            position["bottom"] / height_px,
            position["width"] / width_px,
            position["height"] / height_px,
        ),
        facecolor=config.style.background,
    )
    axes.set_xlim(projection.x_min, projection.x_max)
    axes.set_ylim(projection.y_min, projection.y_max)
    axes.set_aspect("equal", adjustable="box", anchor="C")
    axes.set_autoscale_on(False)

    style = PublicationStyle.from_settings(config.style)
    font_properties = style.axis_label_font(font_path)
    tick_properties = style.tick_font(font_path)

    lon_step = _nice_step(bounds.east - bounds.west, target_ticks=style.tick_target)
    lat_step = _nice_step(bounds.north - bounds.south, target_ticks=style.tick_target)
    lon_values = _tick_values(bounds.west, bounds.east, lon_step)
    lat_values = _tick_values(bounds.south, bounds.north, lat_step)
    lon_decimals = _step_decimals(lon_step)
    lat_decimals = _step_decimals(lat_step)
    mid_latitude = (bounds.south + bounds.north) / 2.0
    mid_longitude = (bounds.west + bounds.east) / 2.0

    x_positions = tuple(lonlat_to_projected(value, mid_latitude)[0] for value in lon_values)
    y_positions = tuple(lonlat_to_projected(mid_longitude, value)[1] for value in lat_values)
    axes.xaxis.set_major_locator(FixedLocator(x_positions))
    axes.yaxis.set_major_locator(FixedLocator(y_positions))
    axes.set_xticks(x_positions)
    axes.set_yticks(y_positions)
    axes.set_xticklabels(
        [_format_degree(value, lon_decimals, axis="lon") for value in lon_values]
    )
    axes.set_yticklabels(
        [_format_degree(value, lat_decimals, axis="lat") for value in lat_values]
    )
    for label in (*axes.get_xticklabels(), *axes.get_yticklabels()):
        label.set_fontproperties(tick_properties)
        label.set_color(foreground)
    axes.set_xlabel(
        "Longitude",
        fontproperties=font_properties,
        color=foreground,
        labelpad=style.axis_label_pad,
    )
    axes.set_ylabel(
        "Latitude", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad
    )
    axes.grid(
        True,
        color=grid_color,
        linewidth=style.grid_line_width,
        linestyle="-",
        alpha=style.grid_alpha,
    )
    axes.set_axisbelow(True)
    apply_axis_presentation(axes, style, foreground=foreground, spine_color=spine_color)

    canvas.draw()
    renderer = canvas.get_renderer()
    window_bbox = axes.get_window_extent(renderer)
    actual_width, actual_height = canvas.get_width_height()
    if (actual_width, actual_height) != (width_px, height_px):
        raise PreviewRenderError(
            "render_size_mismatch",
            f"canvas size {actual_width}x{actual_height} differs from requested "
            f"{width_px}x{height_px}",
        )

    buffer = io.BytesIO()
    canvas.print_png(buffer)
    png = buffer.getvalue()
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 24:
        raise PreviewRenderError("invalid_png", "Matplotlib did not return a valid PNG")
    header_width = int.from_bytes(png[16:20], "big")
    header_height = int.from_bytes(png[20:24], "big")
    if (header_width, header_height) != (width_px, height_px):
        raise PreviewRenderError(
            "render_size_mismatch",
            f"PNG size {header_width}x{header_height} differs from canvas {width_px}x{height_px}",
        )

    metadata = PreviewMetadata(
        schema_version=1,
        image=ImageInfo(width_px=width_px, height_px=height_px, dpi=PREVIEW_DPI),
        axes_bbox_px=AxesBBoxPx(
            left=float(window_bbox.x0),
            top=float(height_px - window_bbox.y1),
            right=float(window_bbox.x1),
            bottom=float(height_px - window_bbox.y0),
        ),
        projection=projection,
        map_bounds=bounds,
        valid_map_bounds=bounds,
        graticule=GraticuleInfo(longitude_deg=lon_values, latitude_deg=lat_values),
        font=FontInfo(requested=config.style.font_family, resolved=family, substituted=substituted),
        basemap=BasemapInfo(),
    )
    return RenderedPreview(png=png, metadata=metadata)
