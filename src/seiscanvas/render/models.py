"""Metadata returned alongside a backend-rendered preview.

All pixel coordinates use the PNG's original pixel grid with its origin at the
top-left corner. ``axes_bbox_px`` denotes the continuous outer edges of the map
axes; a point on an edge belongs to the valid map region.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MapBounds(_FrozenModel):
    west: float
    east: float
    south: float
    north: float

    @model_validator(mode="after")
    def _ordered(self) -> MapBounds:
        if not (self.west < self.east and self.south < self.north):
            raise ValueError("map bounds must satisfy west < east and south < north")
        return self


class AxesBBoxPx(_FrozenModel):
    left: float
    top: float
    right: float
    bottom: float

    @model_validator(mode="after")
    def _ordered(self) -> AxesBBoxPx:
        if not (self.left < self.right and self.top < self.bottom):
            raise ValueError("axes bbox must satisfy left < right and top < bottom")
        return self


class ImageInfo(_FrozenModel):
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    dpi: int = Field(gt=0)
    pixel_origin: Literal["top-left"] = "top-left"


class ProjectionInfo(_FrozenModel):
    name: Literal["mercator", "plate_carree", "lambert_conformal", "orthographic"] = "mercator"
    crs: str = "EPSG:3395"
    definition: str
    units: str = "m"
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    central_longitude: float | None = None
    central_latitude: float | None = None
    standard_parallels: tuple[float, float] | None = None

    @model_validator(mode="after")
    def _ordered(self) -> ProjectionInfo:
        if not (self.x_min < self.x_max and self.y_min < self.y_max):
            raise ValueError("projected extent must be ordered")
        return self


class GraticuleInfo(_FrozenModel):
    longitude_deg: tuple[float, ...]
    latitude_deg: tuple[float, ...]


class FontInfo(_FrozenModel):
    requested: str
    resolved: str
    substituted: bool


class BasemapInfo(_FrozenModel):
    status: Literal[
        "coordinate_frame_only",
        "terrain",
        "terrain_and_coastline",
        "basemap",
        "basemap_and_coastline",
        "terrain_and_basemap",
        "coastline_only",
    ] = "coordinate_frame_only"
    reason: str = "no_local_resource"


class ColorScaleInfo(_FrozenModel):
    colormap: str
    colormap_identifier: str
    reverse: bool
    vmin: float | None = None
    vmax: float | None = None
    center: float | None = None
    symmetric: bool = False
    range_mode: str = "auto"
    scope: str = "current_slice"
    valid_values: int = 0
    missing_values: int = 0
    clamped_low: int = 0
    clamped_high: int = 0
    units: str | None = None


class SectionBandScaleInfo(ColorScaleInfo):
    """Independent color scale for one split section region."""

    key: Literal["upper", "lower"]
    label: str
    show_colorbar: bool = True
    sample_count: int = 0


class SectionColorScaleInfo(_FrozenModel):
    """Public split-section color mapping metadata (absent in uniform mode)."""

    mode: Literal["split_depth", "split_moho"]
    upper: SectionBandScaleInfo
    lower: SectionBandScaleInfo
    boundary_depth_km: float | None = None
    boundary_depths_km: list[float | None] | None = None
    boundary_valid_samples: int = 0
    boundary_missing_samples: int = 0
    unpartitioned_samples: int = 0
    moho_model: str | None = None
    moho_variable: str | None = None
    moho_depth_datum: str | None = None
    boundary_visible: bool = True
    boundary_color: str = "#111827"
    boundary_linewidth: float = 0.8
    boundary_linestyle: str = "dashed"
    warnings: list[str] = Field(default_factory=list)


class ReferenceInfo(_FrozenModel):
    method: str
    region_requested: str
    region_used: str
    region_reason: str
    weighting: str
    units: str
    levels: list[float] | None = None
    values: list[float]
    station_layer: str | None = None
    station_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    integration_algorithm: str | None = None


class MapDataInfo(_FrozenModel):
    model_id: str
    variable: str
    units: str
    representation: str
    mode: str
    level_axis: str | None = None
    level: float | None = None
    level_interpolated: bool | None = None
    requested_level: float | None = None
    reference: ReferenceInfo | None = None
    color_scale: ColorScaleInfo | None = None
    mask_method_requested: str
    mask_method_used: str
    mask_reason: str
    grid_shape: tuple[int, int] | None = None


class RenderedLayerInfo(_FrozenModel):
    id: str
    type: str
    name: str | None = None
    visible: bool = True
    zorder: int | None = None
    status: str = "not_requested"
    detail: str | None = None


class PreviewMetadata(_FrozenModel):
    schema_version: int = 1
    image: ImageInfo
    axes_bbox_px: AxesBBoxPx
    projection: ProjectionInfo
    map_bounds: MapBounds
    valid_map_bounds: MapBounds
    graticule: GraticuleInfo
    font: FontInfo
    basemap: BasemapInfo = Field(default_factory=BasemapInfo)
    scientific: MapDataInfo | None = None
    layers: list[RenderedLayerInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SectionInfo(_FrozenModel):
    model_id: str
    variable: str
    units: str
    representation: str
    mode: str
    start: tuple[float, float]
    end: tuple[float, float]
    total_km: float
    depths_km: list[float]
    depth_range: tuple[float, float] | None = None
    samples: int
    distance_km: list[float]
    reference: ReferenceInfo | None = None
    mask_method_requested: str = "auto"
    mask_method_used: str = "auto"
    mask_reason: str = ""
    mask_station_layer: str | None = None
    raw_valid_samples: int = 0
    valid_samples: int = 0
    masked_samples: int = 0
    warnings: list[str] = Field(default_factory=list)


class SectionPreviewMetadata(_FrozenModel):
    schema_version: int = 1
    image: ImageInfo
    axes_bbox_px: AxesBBoxPx
    section: SectionInfo
    color_scale: ColorScaleInfo | None = None
    section_color_scale: SectionColorScaleInfo | None = None
    font: FontInfo
    warnings: list[str] = Field(default_factory=list)
