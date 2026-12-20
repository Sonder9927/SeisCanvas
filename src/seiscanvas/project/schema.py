"""Pydantic schema for the v1 SeisCanvas project document.

The Stage 0 default empty project remains valid. Stage 1 adds the model/data
configuration that was deliberately absent before: table and NetCDF models,
single/multi-file models, units/representation metadata, station layers,
reference-speed settings, view selection and section endpoints.
"""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pyproj import CRS

DEFAULT_REGION: tuple[float, float, float, float] = (107.0, 117.0, 30.0, 40.0)
DEFAULT_PROJECTION = "mercator"
DEFAULT_MISSING_VALUES: tuple[str, ...] = ("", "nan", "NaN", "NA", "N/A", "null")

Representation = Literal["absolute", "relative", "unknown"]
ReferenceMethod = Literal["horizontal_mean", "explicit"]
ReferenceRegion = Literal["auto", "model", "valid_mask", "station_hull", "map_region"]
ReferenceWeighting = Literal["area_weighted", "arithmetic"]
ProjectionName = Literal["mercator", "plate_carree", "lambert_conformal", "orthographic"]
LayerLineStyle = Literal["solid", "dashed", "dotted"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=False, allow_inf_nan=False)


class ProjectMeta(_StrictModel):
    """Metadata shown in the title bar and written to exports."""

    name: str = Field(default="Untitled", min_length=1, max_length=200, description="Project name")


class MapSettings(_StrictModel):
    """Map region and projection. Region order is west, east, south, north."""

    region: tuple[float, float, float, float] = Field(
        default=DEFAULT_REGION,
        description="Map bounds [west, east, south, north] in EPSG:4326 degrees",
    )
    projection: ProjectionName = Field(
        default=DEFAULT_PROJECTION,
        description="Map projection",
    )
    central_longitude: float | None = None
    central_latitude: float | None = None
    standard_parallels: tuple[float, float] | None = None

    @field_validator("region")
    @classmethod
    def _validate_region(cls, value: tuple[float, float, float, float]) -> tuple[float, ...]:
        west, east, south, north = value
        if not all(math.isfinite(v) for v in value):
            raise ValueError("region values must be finite numbers")
        if not (-360.0 <= west < east <= 360.0):
            raise ValueError(
                "region must be [west, east, south, north] with west < east "
                "and longitudes within [-360, 360]"
            )
        if east - west > 360.0:
            raise ValueError("region longitude span must not exceed 360 degrees")
        if not (-89.9 <= south < north <= 89.9):
            raise ValueError(
                "region latitude must satisfy -89.9 <= south < north <= 89.9"
            )
        return value

    @field_validator("central_longitude")
    @classmethod
    def _validate_central_longitude(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("map.central_longitude must be finite")
        return value

    @field_validator("central_latitude")
    @classmethod
    def _validate_central_latitude(cls, value: float | None) -> float | None:
        if value is not None and not (-89.9 <= value <= 89.9):
            raise ValueError("map.central_latitude must be within [-89.9, 89.9]")
        return value

    @field_validator("standard_parallels")
    @classmethod
    def _validate_standard_parallels(
        cls, value: tuple[float, float] | None
    ) -> tuple[float, float] | None:
        if value is not None:
            low, high = value
            if not all(math.isfinite(item) for item in value):
                raise ValueError("map.standard_parallels must be finite")
            if not (-89.9 <= low < high <= 89.9):
                raise ValueError(
                    "map.standard_parallels must satisfy -89.9 <= first < second <= 89.9"
                )
        return value


class ViewSettings(_StrictModel):
    """Current view selection. Rendering of non-empty views remains a later stage."""

    type: Literal["map", "section", "split"] = "map"
    model: str | None = None
    parameter: str | None = None
    depth: float | None = None
    period: float | None = None
    mode: Literal["absolute", "relative"] | None = None

    @model_validator(mode="after")
    def _validate_view(self) -> ViewSettings:
        if (self.model is None) != (self.parameter is None):
            raise ValueError("view.model and view.parameter must be specified together")
        if self.depth is not None and self.period is not None:
            raise ValueError("view.depth and view.period cannot both be set")
        if self.period is not None and self.period <= 0:
            raise ValueError("view.period must be a positive internal period (s)")
        return self


class ColormapSettings(_StrictModel):
    """Serializable colour-range policy."""

    name: str = Field(default="RdBu", min_length=1)
    cpt_path: str | None = None
    cpt_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    reverse: bool = False
    range_mode: Literal["auto", "fixed", "minmax", "percentile"] = "auto"
    range: tuple[float, float] | None = None
    center: float | None = None
    scope: Literal["current_slice", "model"] = "current_slice"
    symmetric: bool | Literal["auto"] = "auto"
    percentile: tuple[float, float] = (2.0, 98.0)
    show_colorbar: bool = True
    colorbar_position: Literal["right", "left", "top", "bottom"] = "right"
    colorbar_label: str | None = None
    ticks: tuple[float, ...] | None = None
    extend: Literal["neither", "min", "max", "both"] = "neither"

    @model_validator(mode="after")
    def _validate_range(self) -> ColormapSettings:
        if self.range is not None and not self.range[0] < self.range[1]:
            raise ValueError("colormap.range must satisfy lower < upper")
        if self.range_mode == "fixed" and self.range is None:
            raise ValueError("colormap.range is required when range_mode='fixed'")
        if self.range_mode != "fixed" and self.range is not None:
            raise ValueError("colormap.range is only valid when range_mode='fixed'")
        low, high = self.percentile
        if not (0.0 <= low < high <= 100.0):
            raise ValueError("colormap.percentile must satisfy 0 <= low < high <= 100")
        if self.ticks is not None and (not self.ticks or any(not math.isfinite(v) for v in self.ticks)):
            raise ValueError("colormap.ticks must contain finite numbers")
        if self.ticks is not None and any(
            b <= a for a, b in zip(self.ticks, self.ticks[1:], strict=False)
        ):
            raise ValueError("colormap.ticks must be strictly increasing")
        return self


class InterpolationSettings(_StrictModel):
    """Serializable interpolation policy used by the Stage 1 data engine."""

    method: Literal["linear", "nearest", "none"] = "linear"
    spacing: float | Literal["auto"] = "auto"
    extrapolate: bool = False

    @field_validator("spacing")
    @classmethod
    def _validate_spacing(cls, value: float | str) -> float | str:
        if isinstance(value, float) and (not math.isfinite(value) or value <= 0):
            raise ValueError("spacing must be a positive finite number or 'auto'")
        return value

    @model_validator(mode="after")
    def _no_extrapolation(self) -> InterpolationSettings:
        if self.extrapolate:
            raise ValueError("interpolation.extrapolate is not supported in v0.1.0")
        return self


class SmoothingSettings(_StrictModel):
    """Smoothing is off by default and is not implemented in Stage 1."""

    enabled: bool = False


class MaskSettings(_StrictModel):
    """Serializable display-mask policy."""

    method: Literal["auto", "full", "station_hull", "valid_mask", "polygon"] = "auto"
    stations: str | None = None
    polygon: tuple[tuple[float, float], ...] | None = None

    @model_validator(mode="after")
    def _validate_mask_sources(self) -> MaskSettings:
        if self.stations is not None and self.method not in ("auto", "station_hull"):
            raise ValueError("mask.stations is only valid for mask.method='auto' or 'station_hull'")
        if self.method == "polygon" and self.polygon is None:
            raise ValueError("mask.method='polygon' requires mask.polygon")
        if self.polygon is not None and len(self.polygon) < 3:
            raise ValueError("mask.polygon needs at least three longitude/latitude vertices")
        return self


class StyleSettings(_StrictModel):
    """Publication-style defaults, editable from the Inspector.

    All sizes are points in the final physical figure. The defaults are a
    starting point modelled on common AGU journal artwork, not a claimed
    journal mandate.  ``font_family`` is tried first, then the publication
    fallback chain Helvetica -> Arial -> Liberation Sans -> DejaVu Sans when a
    requested font is unavailable.
    """

    font_family: str = Field(default="Helvetica", min_length=1, max_length=100)
    font_size: float = Field(default=9.0, ge=6.0, le=24.0, description="Base text (pt)")
    axis_label_size: float = Field(default=9.0, ge=6.0, le=24.0)
    tick_label_size: float = Field(default=8.0, ge=5.0, le=24.0)
    colorbar_label_size: float = Field(default=9.0, ge=6.0, le=24.0)
    colorbar_tick_size: float = Field(default=8.0, ge=5.0, le=24.0)
    annotation_size: float = Field(default=8.0, ge=5.0, le=24.0)
    title_size: float = Field(default=10.0, ge=6.0, le=30.0)
    axis_line_width: float = Field(default=0.8, ge=0.2, le=3.0)
    major_tick_width: float = Field(default=0.6, ge=0.1, le=2.0)
    minor_tick_width: float = Field(default=0.35, ge=0.1, le=1.5)
    major_tick_length: float = Field(default=3.0, ge=0.5, le=10.0)
    minor_tick_length: float = Field(default=1.6, ge=0.0, le=8.0)
    tick_label_pad: float = Field(default=3.0, ge=0.0, le=20.0)
    axis_label_pad: float = Field(default=5.0, ge=0.0, le=30.0)
    grid_line_width: float = Field(default=0.45, ge=0.0, le=2.0)
    grid_alpha: float = Field(default=0.62, ge=0.0, le=1.0)
    colorbar_outline_width: float = Field(default=0.5, ge=0.0, le=2.0)
    colorbar_width_cm: float = Field(default=0.43, ge=0.1, le=2.0)
    colorbar_length_ratio: float = Field(default=0.78, ge=0.2, le=1.0)
    colorbar_gap_cm: float = Field(default=0.50, ge=0.0, le=2.0)
    colorbar_label_pad: float = Field(default=5.0, ge=0.0, le=30.0)
    title_pad: float = Field(default=5.0, ge=0.0, le=30.0)
    section_line_width: float = Field(default=1.0, ge=0.3, le=5.0)
    section_marker_size: float = Field(default=15.0, ge=4.0, le=100.0)
    tick_target: int = Field(default=5, ge=3, le=10)
    show_minor_ticks: bool = True
    background: str = Field(default="white", min_length=1, max_length=100)


class LayoutSettings(_StrictModel):
    """Figure layout. The preview uses width_cm with automatic map height.

    ``width_unit`` is the Inspector display preference only: the persisted
    physical width is always ``width_cm`` so rendering and round-trips remain
    deterministic.  Heights follow projection/data aspect and are reported in
    the preview metadata.
    """

    width_cm: float = Field(default=18.0, ge=8.0, le=45.0)
    width_unit: Literal["cm", "inch"] = "cm"
    aspect: float | Literal["auto"] = "auto"

    @field_validator("aspect")
    @classmethod
    def _validate_aspect(cls, value: float | str) -> float | str:
        if isinstance(value, float) and (not math.isfinite(value) or value <= 0):
            raise ValueError("aspect must be a positive finite number or 'auto'")
        return value


class ExportSettings(_StrictModel):
    """Serializable export defaults (export itself is implemented later)."""

    directory: str = Field(default="figures", min_length=1)
    format: Literal["pdf", "png", "svg"] = "pdf"
    dpi: int = Field(default=300, ge=72, le=1200)


class ReferenceValue(_StrictModel):
    """Explicit reference speed at one native level (internal km or s)."""

    level: float
    value: float


class ReferenceSettings(_StrictModel):
    """Reference-speed policy for a model or a per-variable override.

    ``method='explicit'`` accepts exactly one explicit source: inline
    ``value``/``values``, an external ``path`` (CSV/TSV/whitespace table or
    NetCDF), or an embedded NetCDF ``variable`` (for example
    ``vs_reference(depth)``).  A file may also name its value column/variable
    with ``variable``.  ``units``/``level_units`` declare a table file's units;
    NetCDF may instead supply CF ``units`` attributes.
    """

    method: ReferenceMethod = "horizontal_mean"
    region: ReferenceRegion = "auto"
    weighting: ReferenceWeighting = "area_weighted"
    stations: str | None = None
    value: float | None = None
    values: tuple[ReferenceValue, ...] | None = Field(default=None, min_length=1)
    path: str | None = Field(default=None, min_length=1)
    variable: str | None = Field(default=None, min_length=1)
    units: str | None = Field(default=None, min_length=1)
    level_units: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _validate_explicit(self) -> ReferenceSettings:
        if self.region == "station_hull" and self.stations is None:
            raise ValueError("reference.region='station_hull' requires reference.stations")
        if self.method == "explicit":
            inline = self.value is not None or self.values is not None
            if self.value is not None and self.values is not None:
                raise ValueError(
                    "explicit reference requires exactly one of reference.value or reference.values"
                )
            if not inline and self.path is None and self.variable is None:
                raise ValueError(
                    "explicit reference requires exactly one explicit source: reference.value, "
                    "reference.values, reference.path or an embedded reference.variable"
                )
            if inline and (self.path is not None or self.variable is not None):
                raise ValueError(
                    "explicit reference source is ambiguous: use inline value/values, reference.path, "
                    "or an embedded reference.variable, not more than one"
                )
            if self.values is not None:
                levels = [entry.level for entry in self.values]
                if len(levels) != len(set(levels)):
                    raise ValueError("explicit reference levels must be unique")
            if inline and (self.units is not None or self.level_units is not None):
                raise ValueError(
                    "reference.units/reference.level_units are only valid for reference.path "
                    "or an embedded reference.variable"
                )
            if self.variable is not None and self.variable.strip() in {"longitude", "latitude", "depth", "period"}:
                raise ValueError("reference.variable must name a reference value, not a coordinate axis")
        elif any(
            item is not None
            for item in (self.value, self.values, self.path, self.variable, self.units, self.level_units)
        ):
            raise ValueError(
                "reference.value/reference.values/reference.path/reference.variable/"
                "reference.units/reference.level_units are only valid for method='explicit'"
            )
        return self


class VariableSettings(_StrictModel):
    """Per-variable metadata override."""

    units: str | None = Field(default=None, min_length=1)
    representation: Representation | None = None
    quantity: str | None = None
    reference: ReferenceSettings | None = None


class ModelFileSettings(_StrictModel):
    """One explicit input file, optionally carrying its level value."""

    path: str = Field(min_length=1)
    period: float | None = None
    depth: float | None = None

    @model_validator(mode="after")
    def _validate_level(self) -> ModelFileSettings:
        if self.period is not None and self.depth is not None:
            raise ValueError("a model file cannot declare both period and depth")
        if self.period is not None and self.period <= 0:
            raise ValueError("a model file period must be positive")
        return self


class ModelSettings(_StrictModel):
    """One project model: a table or NetCDF source plus explicit interpretation."""

    id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    format: Literal["table", "netcdf", "gmt_grd"] = "table"
    path: str | None = None
    files: tuple[ModelFileSettings, ...] = ()
    header: bool = False
    delimiter: str = Field(default="whitespace", min_length=1)
    columns: dict[str, str] | list[str] | None = None
    comment: str | None = "#"
    missing_values: tuple[str, ...] = DEFAULT_MISSING_VALUES
    topology: Literal["auto", "grid", "scatter"] = "auto"
    crs: str = "EPSG:4326"
    units: dict[str, str] = Field(default_factory=dict)
    representation: Representation = "unknown"
    depth_positive: Literal["down", "up"] = "down"
    depth_datum: str = "unspecified"
    quantity: str | None = None
    reference: ReferenceSettings | None = None
    variables: dict[str, VariableSettings] = Field(default_factory=dict)
    axis_map: dict[str, str] = Field(default_factory=dict)
    variable_map: dict[str, str] = Field(default_factory=dict)
    resolution_errors: tuple[str, ...] = Field(
        default_factory=tuple,
        description="Internal unresolved minimal-configuration metadata; never written to TOML",
    )

    @field_validator("crs")
    @classmethod
    def _validate_crs(cls, value: str) -> str:
        try:
            CRS.from_user_input(value)
        except Exception as exc:
            raise ValueError(f"invalid CRS {value!r}: {exc}") from exc
        return value

    @model_validator(mode="after")
    def _validate_sources(self) -> ModelSettings:
        if (self.path is None) == (len(self.files) == 0):
            raise ValueError("a model must define exactly one of path or files")
        if self.files:
            period_values = [f.period for f in self.files if f.period is not None]
            depth_values = [f.depth for f in self.files if f.depth is not None]
            if len(period_values) != len(set(period_values)):
                raise ValueError("model files contain duplicate period values")
            if len(depth_values) != len(set(depth_values)):
                raise ValueError("model files contain duplicate depth values")
            if period_values and depth_values:
                raise ValueError("model files cannot mix period and depth declarations")
        for key in self.units:
            if not key:
                raise ValueError("units keys must not be empty")
        for axis in self.axis_map:
            if axis not in {"longitude", "latitude", "depth", "period"}:
                raise ValueError(f"unsupported axis_map key {axis!r}")
        for canonical, source in self.variable_map.items():
            if not canonical or not source:
                raise ValueError("variable_map entries must use non-empty names")
        if self.depth_positive not in ("down", "up"):
            raise ValueError("depth_positive must be 'down' or 'up'")
        return self


class _GeographicLayer(_StrictModel):
    id: str = Field(min_length=1, max_length=100)
    visible: bool = True


class TopographyLayer(_GeographicLayer):
    type: Literal["topography"] = "topography"
    name: str | None = None
    zorder: int | None = None
    source: Literal["auto", "file", "cache"] = "auto"
    path: str | None = None
    provider: str | None = None
    colormap: str = "Greys"
    reverse: bool = False
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)
    hillshade: bool = True

    @model_validator(mode="after")
    def _validate_source(self) -> TopographyLayer:
        if self.source == "file" and self.path is None:
            raise ValueError("topography.source='file' requires a path")
        return self


class CoastlineLayer(_GeographicLayer):
    type: Literal["coastline"] = "coastline"
    name: str | None = None
    zorder: int | None = None
    source: Literal["auto", "builtin", "cache", "file"] = "auto"
    path: str | None = None
    provider: str | None = None
    resolution: Literal["110m", "50m", "10m"] = "50m"
    color: str = "#454545"
    linewidth: float = Field(default=0.50, gt=0.0, le=10.0)
    linestyle: LayerLineStyle = "solid"
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_source(self) -> CoastlineLayer:
        if self.source == "file" and self.path is None:
            raise ValueError("coastline.source='file' requires a path")
        return self


class _AreaLayer(_GeographicLayer):
    """Filled Natural Earth area layer (land, ocean or lakes)."""

    name: str | None = None
    zorder: int | None = None
    source: Literal["auto", "builtin", "cache", "file"] = "auto"
    path: str | None = None
    provider: str | None = None
    resolution: Literal["50m", "10m"] = "50m"
    color: str = "#e7e5e4"
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_source(self):
        if self.source == "file" and self.path is None:
            raise ValueError(f"{self.type}.source='file' requires a path")
        return self


class LandLayer(_AreaLayer):
    type: Literal["land"] = "land"
    color: str = "#e7e5e4"


class OceanLayer(_AreaLayer):
    type: Literal["ocean"] = "ocean"
    color: str = "#d7e9f7"


class LakeLayer(_AreaLayer):
    type: Literal["lake"] = "lake"
    color: str = "#9ecae1"
    edgecolor: str = "#808080"
    linewidth: float = Field(default=0.30, gt=0.0, le=10.0)
    linestyle: LayerLineStyle = "solid"


class BoundaryLayer(_GeographicLayer):
    """Optional Natural Earth administrative boundary line layer."""

    type: Literal["boundary"] = "boundary"
    name: str | None = None
    zorder: int | None = None
    admin_level: Literal["country", "admin1"] = "country"
    source: Literal["auto", "builtin", "cache", "file"] = "auto"
    path: str | None = None
    provider: str | None = None
    resolution: Literal["50m", "10m"] = "50m"
    color: str = "#777777"
    linewidth: float = Field(default=0.35, gt=0.0, le=10.0)
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)
    linestyle: LayerLineStyle = "dashed"

    @model_validator(mode="before")
    @classmethod
    def _admin_level_style_defaults(cls, data):
        # Natural Earth's country and admin-1 lines have different visual
        # hierarchy defaults.  Fill only omitted fields; explicit TOML values
        # (including a deliberate solid country border) always win.
        if isinstance(data, dict) and data.get("admin_level") == "admin1":
            data = dict(data)
            data.setdefault("color", "#999999")
            data.setdefault("linewidth", 0.25)
            data.setdefault("linestyle", "dashed")
        return data

    @model_validator(mode="after")
    def _validate_source(self) -> BoundaryLayer:
        if self.source == "file" and self.path is None:
            raise ValueError("boundary.source='file' requires a path")
        return self


class StationLayer(_GeographicLayer):
    type: Literal["station"] = "station"
    name: str | None = None
    zorder: int | None = None
    path: str = Field(min_length=1)
    header: bool = True
    delimiter: str = Field(default="comma", min_length=1)
    columns: dict[str, str] | list[str] | None = None
    comment: str | None = "#"
    missing_values: tuple[str, ...] = DEFAULT_MISSING_VALUES
    color: str = "#0f766e"
    size: float = Field(default=5.0, gt=0.0, le=30.0)
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)
    show_labels: bool = False


class FaultLayer(_GeographicLayer):
    type: Literal["fault"] = "fault"
    name: str | None = None
    zorder: int | None = None
    path: str = Field(min_length=1)
    format: Literal["auto", "dat", "geojson", "shp"] = "auto"
    color: str = "#000000"
    linewidth: float = Field(default=0.85, gt=0.0, le=10.0)
    linestyle: LayerLineStyle = "solid"
    halo: bool = False
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)


class EarthquakeLayer(_GeographicLayer):
    type: Literal["earthquake"] = "earthquake"
    name: str | None = None
    zorder: int | None = None
    path: str = Field(min_length=1)
    header: bool = True
    delimiter: str = Field(default="comma", min_length=1)
    columns: dict[str, str] | list[str] | None = None
    comment: str | None = "#"
    missing_values: tuple[str, ...] = DEFAULT_MISSING_VALUES
    color: str = "#b91c1c"
    size: float = Field(default=5.0, gt=0.0, le=30.0)
    alpha: float = Field(default=1.0, ge=0.0, le=1.0)


LayerSettings = Annotated[
    TopographyLayer
    | CoastlineLayer
    | LandLayer
    | OceanLayer
    | LakeLayer
    | BoundaryLayer
    | StationLayer
    | FaultLayer
    | EarthquakeLayer,
    Field(discriminator="type"),
]


def _default_layers() -> tuple[LayerSettings, ...]:
    """Offline-first default map: bundled Natural Earth base, optional terrain/boundaries."""

    return (
        OceanLayer(id="ocean", source="auto", visible=True),
        LandLayer(id="land", source="auto", visible=True),
        LakeLayer(id="lake", source="auto", visible=True),
        CoastlineLayer(id="coastline", source="auto", visible=True, resolution="50m"),
        BoundaryLayer(id="boundary_country", name="国界", admin_level="country", visible=False),
        BoundaryLayer(id="boundary_admin1", name="行政区划", admin_level="admin1", visible=False),
        TopographyLayer(id="topography", source="auto", visible=False),
    )


class SectionSettings(_StrictModel):
    """Two-point vertical section selection."""

    start: tuple[float, float]
    end: tuple[float, float]
    depth_range: tuple[float, float] | None = None
    sampling: Literal["geodesic_equidistant"] = "geodesic_equidistant"
    samples: int = Field(default=201, ge=2, le=10001)
    aspect: float | Literal["auto"] = "auto"

    @field_validator("start", "end")
    @classmethod
    def _validate_endpoint(cls, value: tuple[float, float]) -> tuple[float, float]:
        longitude, latitude = value
        if not (-360.0 <= longitude <= 360.0):
            raise ValueError("section longitude must be within [-360, 360]")
        if not (-89.9 <= latitude <= 89.9):
            raise ValueError("section latitude must be within [-89.9, 89.9]")
        return value

    @model_validator(mode="after")
    def _validate_section(self) -> SectionSettings:
        if self.start == self.end:
            raise ValueError("section start and end must be different points")
        if self.depth_range is not None and not self.depth_range[0] < self.depth_range[1]:
            raise ValueError("section.depth_range must satisfy lower < upper")
        if isinstance(self.aspect, float) and (
            not math.isfinite(self.aspect) or self.aspect <= 0.0
        ):
            raise ValueError("section.aspect must be a positive finite number or 'auto'")
        return self


class SectionColorScaleSettings(_StrictModel):
    """Color-scale policy for a vertical section.

    ``uniform`` keeps the historical top-level [colormap] behavior exactly.
    ``split_depth`` uses a fixed user depth boundary; ``split_moho`` samples a
    two-dimensional user model along the same section path.  Two-band settings
    are independent colour mappings only: they never change interpolation,
    reference values or sampled speeds.
    """

    mode: Literal["uniform", "split_depth", "split_moho"] = "uniform"
    boundary_depth: float | None = Field(default=None, gt=0.0)
    moho_model: str | None = Field(default=None, min_length=1, max_length=100)
    moho_variable: str | None = Field(default=None, min_length=1, max_length=100)
    upper: ColormapSettings = Field(default_factory=ColormapSettings)
    lower: ColormapSettings = Field(default_factory=ColormapSettings)
    boundary_visible: bool = True
    boundary_color: str = Field(default="#111827", min_length=1, max_length=100)
    boundary_linewidth: float = Field(default=0.8, gt=0.0, le=5.0)
    boundary_linestyle: Literal["solid", "dashed", "dotted", "dashdot"] = "dashed"

    @model_validator(mode="after")
    def _validate_split(self) -> SectionColorScaleSettings:
        if self.mode == "split_depth" and self.boundary_depth is None:
            raise ValueError("section_color_scale.boundary_depth is required in split_depth mode")
        if self.mode == "split_moho" and (not self.moho_model or not self.moho_variable):
            raise ValueError(
                "section_color_scale.moho_model and moho_variable are required in split_moho mode"
            )
        # Split bands always compute their auto ranges inside their own band;
        # the model-wide scope switch is a map/uniform-section setting only.
        if self.upper.scope != "current_slice" or self.lower.scope != "current_slice":
            raise ValueError(
                "section_color_scale upper/lower bands only support scope='current_slice'"
            )
        return self


class ProjectConfig(_StrictModel):
    """The v1 project document (default empty project plus Stage 1 data engine)."""

    version: Literal[1] = Field(
        default=1, description="Project schema version (not the software version)"
    )
    project: ProjectMeta = Field(default_factory=ProjectMeta)
    map: MapSettings = Field(default_factory=MapSettings)
    view: ViewSettings = Field(default_factory=ViewSettings)
    colormap: ColormapSettings = Field(default_factory=ColormapSettings)
    interpolation: InterpolationSettings = Field(default_factory=InterpolationSettings)
    smoothing: SmoothingSettings = Field(default_factory=SmoothingSettings)
    mask: MaskSettings = Field(default_factory=MaskSettings)
    style: StyleSettings = Field(default_factory=StyleSettings)
    layout: LayoutSettings = Field(default_factory=LayoutSettings)
    export: ExportSettings = Field(default_factory=ExportSettings)
    layers: tuple[LayerSettings, ...] = Field(default_factory=_default_layers)
    models: tuple[ModelSettings, ...] = ()
    section: SectionSettings | None = None
    section_color_scale: SectionColorScaleSettings = Field(default_factory=SectionColorScaleSettings)

    @model_validator(mode="after")
    def _validate_references_and_ids(self) -> ProjectConfig:
        identifiers = [layer.id for layer in self.layers] + [model.id for model in self.models]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("model and layer ids must be unique")

        layer_by_id = {layer.id: layer for layer in self.layers}
        model_ids = {model.id for model in self.models}
        if self.view.model is not None and self.view.model not in model_ids:
            raise ValueError(f"view.model references an unknown model: {self.view.model!r}")

        def check_reference(reference: ReferenceSettings | None, location: str) -> None:
            if reference is None or reference.stations is None:
                return
            layer = layer_by_id.get(reference.stations)
            if layer is None:
                raise ValueError(
                    f"{location}.stations references an unknown layer: {reference.stations!r}"
                )
            if layer.type != "station":
                raise ValueError(f"{location}.stations must reference a station layer")

        for model in self.models:
            check_reference(model.reference, f"models[{model.id}].reference")
            for variable, override in model.variables.items():
                check_reference(
                    override.reference, f"models[{model.id}].variables[{variable}].reference"
                )
        if self.mask.stations is not None:
            layer = layer_by_id.get(self.mask.stations)
            if layer is None:
                raise ValueError(
                    f"mask.stations references an unknown layer: {self.mask.stations!r}"
                )
            if layer.type != "station":
                raise ValueError("mask.stations must reference a station layer")
        if self.view.type in {"section", "split"} and self.section is None:
            raise ValueError("view.type section/split requires a section configuration")
        if self.section_color_scale.mode == "split_moho":
            if self.section_color_scale.moho_model not in model_ids:
                raise ValueError(
                    "section_color_scale.moho_model references an unknown model: "
                    f"{self.section_color_scale.moho_model!r}"
                )
        return self
