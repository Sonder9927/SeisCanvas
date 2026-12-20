"""Central publication-style decisions for maps and vertical sections.

The renderer reads numeric choices from :class:`PublicationStyle` instead of
scattering point sizes and tick weights through each figure builder.  Sizes are
points in the final physical figure; changing preview DPI only changes raster
resolution, never the scientific geometry or publication typography.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import AutoMinorLocator

if TYPE_CHECKING:
    from seiscanvas.project.schema import StyleSettings

PUBLICATION_FONT_CHAIN: tuple[str, ...] = (
    "Helvetica",
    "Arial",
    "Liberation Sans",
    "DejaVu Sans",
)


@lru_cache(maxsize=64)
def resolve_font(requested: str) -> tuple[str, str, bool]:
    """Resolve a requested family then the publication fallback chain.

    The family actually chosen is reported in preview metadata; an explicitly
    requested custom font is tried first, so user font choices remain possible.
    """

    candidates: list[str] = []
    for candidate in (requested, *PUBLICATION_FONT_CHAIN):
        name = candidate.strip()
        if name and name.casefold() not in {item.casefold() for item in candidates}:
            candidates.append(name)
    for candidate in candidates:
        try:
            path = font_manager.findfont(
                FontProperties(family=candidate),
                fallback_to_default=False,
                rebuild_if_missing=False,
            )
        except ValueError:
            continue
        family = font_manager.get_font(path).family_name
        return family, path, family.casefold() != requested.strip().casefold()
    path = font_manager.findfont(
        FontProperties(family="DejaVu Sans"), fallback_to_default=True
    )
    family = font_manager.get_font(path).family_name
    return family, path, family.casefold() != requested.strip().casefold()


@dataclass(frozen=True, slots=True)
class PublicationStyle:
    """Resolved numeric style for one figure build (all sizes in points)."""

    font_family: str
    base_size: float
    axis_label_size: float
    tick_label_size: float
    colorbar_label_size: float
    colorbar_tick_size: float
    annotation_size: float
    title_size: float
    axis_line_width: float
    major_tick_width: float
    minor_tick_width: float
    major_tick_length: float
    minor_tick_length: float
    tick_label_pad: float
    axis_label_pad: float
    grid_line_width: float
    grid_alpha: float
    colorbar_outline_width: float
    colorbar_width_cm: float
    colorbar_length_ratio: float
    colorbar_gap_cm: float
    colorbar_label_pad: float
    title_pad: float
    section_line_width: float
    section_marker_size: float
    tick_target: int
    show_minor_ticks: bool

    @classmethod
    def from_settings(cls, settings: StyleSettings) -> PublicationStyle:
        return cls(
            font_family=settings.font_family,
            base_size=settings.font_size,
            axis_label_size=settings.axis_label_size,
            tick_label_size=settings.tick_label_size,
            colorbar_label_size=settings.colorbar_label_size,
            colorbar_tick_size=settings.colorbar_tick_size,
            annotation_size=settings.annotation_size,
            title_size=settings.title_size,
            axis_line_width=settings.axis_line_width,
            major_tick_width=settings.major_tick_width,
            minor_tick_width=settings.minor_tick_width,
            major_tick_length=settings.major_tick_length,
            minor_tick_length=settings.minor_tick_length,
            tick_label_pad=settings.tick_label_pad,
            axis_label_pad=settings.axis_label_pad,
            grid_line_width=settings.grid_line_width,
            grid_alpha=settings.grid_alpha,
            colorbar_outline_width=settings.colorbar_outline_width,
            colorbar_width_cm=settings.colorbar_width_cm,
            colorbar_length_ratio=settings.colorbar_length_ratio,
            colorbar_gap_cm=settings.colorbar_gap_cm,
            colorbar_label_pad=settings.colorbar_label_pad,
            title_pad=settings.title_pad,
            section_line_width=settings.section_line_width,
            section_marker_size=settings.section_marker_size,
            tick_target=settings.tick_target,
            show_minor_ticks=settings.show_minor_ticks,
        )

    def tick_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.tick_label_size)

    def axis_label_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.axis_label_size)

    def colorbar_label_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.colorbar_label_size)

    def colorbar_tick_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.colorbar_tick_size)

    def annotation_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.annotation_size)

    def title_font(self, font_path: str) -> FontProperties:
        return FontProperties(fname=font_path, size=self.title_size)



def apply_axis_presentation(
    axes,
    style: PublicationStyle,
    *,
    foreground: str,
    spine_color: str,
) -> None:
    """Apply the shared tick, spine and minor-tick treatment.

    Callers set tick labels/fonts and axis labels before calling this helper,
    because projected map ticks are built with FixedLocator from lon/lat.
    """

    axes.tick_params(
        axis="both",
        which="major",
        direction="out",
        length=style.major_tick_length,
        width=style.major_tick_width,
        colors=foreground,
        pad=style.tick_label_pad,
    )
    if style.show_minor_ticks:
        axes.xaxis.set_minor_locator(AutoMinorLocator(2))
        axes.yaxis.set_minor_locator(AutoMinorLocator(2))
        axes.tick_params(
            axis="both",
            which="minor",
            direction="out",
            length=style.minor_tick_length,
            width=style.minor_tick_width,
            colors=foreground,
        )
    for spine in axes.spines.values():
        spine.set_color(spine_color)
        spine.set_linewidth(style.axis_line_width)
