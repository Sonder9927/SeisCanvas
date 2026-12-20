"""Request and response models for the Stage 0 local HTTP API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.models import PreviewMetadata, SectionPreviewMetadata


class _ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(_ApiModel):
    status: Literal["ok"] = "ok"
    version: str


class ProjectInfo(_ApiModel):
    name: str


class MapInfo(_ApiModel):
    region: tuple[float, float, float, float]
    projection: str


class ViewInfo(_ApiModel):
    type: Literal["map", "section", "split"]


class SourceInfo(_ApiModel):
    kind: Literal["empty", "file"]
    path: str | None
    unsaved: bool


class GeographicLayerState(_ApiModel):
    id: str
    name: str | None = None
    type: Literal["topography", "coastline", "land", "ocean", "lake", "boundary"]
    source: str
    visible: bool
    status: Literal["unavailable", "available", "error"]
    reason: str
    provider: str | None = None
    attribution: str | None = None
    license_id: str | None = None
    license_url: str | None = None
    category: Literal["builtin", "downloaded", "custom"] | None = None
    resolution: str | None = None
    version: str | None = None


class GeographicResourcesState(_ApiModel):
    available: bool
    layers: list[GeographicLayerState]


class ResourcesState(_ApiModel):
    geographic: GeographicResourcesState


class VariableSummary(_ApiModel):
    name: str
    units: str
    representation: str
    quantity: str | None = None


class SourceSummary(_ApiModel):
    path: str
    sha256: str
    size_bytes: int
    role: str
    level_axis: str | None = None
    level_value: float | None = None


class ModelSummary(_ApiModel):
    id: str
    name: str
    topology: str
    dims: tuple[str, ...]
    coordinate_axes: tuple[str, ...]
    level_axis: str | None
    levels: list[float] | None
    longitude_branch: tuple[float, float] | None
    variables: list[VariableSummary]
    sources: list[SourceSummary]


class StationLayerSummary(_ApiModel):
    id: str
    station_count: int
    source_path: str | None = None


class ProjectRevisionResponse(_ApiModel):
    revision: int
    reload_generation: int


class ProjectResponse(_ApiModel):
    schema_version: int
    app_version: str
    revision: int
    reload_generation: int = 0
    project: ProjectInfo
    map: MapInfo
    view: ViewInfo
    source: SourceInfo
    resources: ResourcesState
    models: list[ModelSummary] = Field(default_factory=list)
    station_layers: list[StationLayerSummary] = Field(default_factory=list)
    config: ProjectConfig | None = None
    warnings: list[str] = Field(default_factory=list)


class SaveProjectRequest(_ApiModel):
    path: str | None = None
    overwrite: bool = False


class OpenProjectRequest(_ApiModel):
    path: str = Field(min_length=1)


class ModelInspectRequest(_ApiModel):
    path: str = Field(min_length=1)
    format: Literal["table", "netcdf", "gmt_grd"] | None = None


class PreviewResponse(_ApiModel):
    render_id: str
    revision: int
    image_url: str
    metadata: PreviewMetadata


class PixelQuery(_ApiModel):
    kind: Literal["pixel"]
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


class LonLatQuery(_ApiModel):
    kind: Literal["lonlat"]
    longitude: float = Field(allow_inf_nan=False)
    latitude: float = Field(allow_inf_nan=False, ge=-90.0, le=90.0)


QueryPoint = Annotated[PixelQuery | LonLatQuery, Field(discriminator="kind")]


class QueryRequest(_ApiModel):
    render_id: str = Field(min_length=1, max_length=128)
    points: list[QueryPoint] = Field(min_length=1, max_length=512)


class PixelInputEcho(_ApiModel):
    x: float
    y: float


class LonLatInputEcho(_ApiModel):
    longitude: float
    latitude: float


class PixelPointModel(_ApiModel):
    x: float
    y: float


class ProjectedPointModel(_ApiModel):
    x: float
    y: float


class QueryResult(_ApiModel):
    kind: Literal["pixel", "lonlat"]
    input: PixelInputEcho | LonLatInputEcho
    in_map: bool
    pixel: PixelPointModel | None
    longitude: float | None
    latitude: float | None
    projected: ProjectedPointModel | None
    value: float | None = None
    value_status: Literal[
        "no_model", "not_rendered", "ok", "unavailable", "outside"
    ] = "no_model"
    value_source: Literal["node", "interpolated"] | None = None
    level_interpolated: bool | None = None


class QueryResponse(_ApiModel):
    render_id: str
    revision: int
    results: list[QueryResult]


class ExportRequest(_ApiModel):
    target: Literal["map", "section"] = "map"
    format: Literal["png", "pdf", "svg"] | None = None
    dpi: int | None = Field(default=None, ge=72, le=1200)


class ExportResponse(_ApiModel):
    filename: str
    path: str
    relative_path: str
    sidecar_path: str
    format: str
    dpi: int
    target: str
    bytes: int
    sha256: str
    download_url: str
    image_metadata: dict[str, Any]


class ColormapImportRequest(_ApiModel):
    path: str | None = None
    text: str | None = None


class GeoDownloadRequest(_ApiModel):
    provider_id: str
    bounds: tuple[float, float, float, float] | None = None


class GeoDownloadResponse(_ApiModel):
    cache: dict[str, Any]


class GeoDownloadJobState(_ApiModel):
    id: str
    provider_id: str
    bounds: tuple[float, float, float, float] | None = None
    status: Literal["queued", "downloading", "validating", "done", "error"] = "queued"
    bytes_received: int = 0
    bytes_total: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    cache: dict[str, Any] | None = None
    created_at: str
    updated_at: str


class GeoDownloadJobsResponse(_ApiModel):
    jobs: list[GeoDownloadJobState]


class UploadResponse(_ApiModel):
    path: str
    filename: str
    bytes: int
    sha256: str


class SectionPreviewResponse(_ApiModel):
    render_id: str
    revision: int
    image_url: str
    metadata: SectionPreviewMetadata
