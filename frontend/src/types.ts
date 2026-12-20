// These interfaces mirror the FastAPI response models in
// src/seiscanvas/server/schemas.py and src/seiscanvas/render/models.py.
// Field names stay snake_case because they are the HTTP JSON contract.

export type ProjectionName =
  | "mercator"
  | "plate_carree"
  | "lambert_conformal"
  | "orthographic";
export type LayerType =
  | "topography"
  | "coastline"
  | "land"
  | "ocean"
  | "lake"
  | "boundary"
  | "station"
  | "fault"
  | "earthquake";
export type ViewType = "map" | "section" | "split";

export interface ReferenceValueConfig {
  level: number;
  value: number;
}
export interface ReferenceConfig {
  method: "horizontal_mean" | "explicit";
  region: "auto" | "model" | "valid_mask" | "station_hull" | "map_region";
  weighting: "area_weighted" | "arithmetic";
  stations: string | null;
  value: number | null;
  values: ReferenceValueConfig[] | null;
  path: string | null;
  variable: string | null;
  units: string | null;
  level_units: string | null;
}
export interface VariableConfig {
  units: string | null;
  representation: "absolute" | "relative" | "unknown" | null;
  quantity: string | null;
  reference: ReferenceConfig | null;
}
export interface ModelFileConfig {
  path: string;
  period?: number | null;
  depth?: number | null;
}
export interface ModelConfig {
  id: string;
  name: string;
  format: "table" | "netcdf" | "gmt_grd";
  path: string | null;
  files: ModelFileConfig[];
  header: boolean;
  delimiter: string;
  columns: string[] | Record<string, string> | null;
  comment: string | null;
  missing_values: string[];
  topology: "auto" | "grid" | "scatter";
  crs: string;
  units: Record<string, string>;
  representation: "absolute" | "relative" | "unknown";
  depth_positive: "down" | "up";
  depth_datum: string;
  quantity: string | null;
  reference: ReferenceConfig | null;
  variables: Record<string, VariableConfig>;
  axis_map: Record<string, string>;
  variable_map: Record<string, string>;
}
export interface LayerConfig {
  id: string;
  type: LayerType;
  visible: boolean;
  name?: string | null;
  zorder?: number | null;
  source?: string;
  path?: string | null;
  provider?: string | null;
  colormap?: string;
  reverse?: boolean;
  alpha?: number;
  hillshade?: boolean;
  resolution?: string;
  color?: string;
  edgecolor?: string;
  linewidth?: number;
  linestyle?: "solid" | "dashed" | "dotted";
  halo?: boolean;
  size?: number;
  show_labels?: boolean;
  format?: string;
  header?: boolean;
  delimiter?: string;
  columns?: string[] | Record<string, string> | null;
  comment?: string | null;
  missing_values?: string[];
  [key: string]: unknown;
}
export interface SectionConfig {
  start: [number, number];
  end: [number, number];
  depth_range: [number, number] | null;
  sampling: "geodesic_equidistant";
  samples: number;
  aspect: number | "auto";
}
export interface ProjectConfig {
  version: 1;
  project: { name: string };
  map: {
    region: [number, number, number, number];
    projection: ProjectionName;
    central_longitude: number | null;
    central_latitude: number | null;
    standard_parallels: [number, number] | null;
  };
  view: {
    type: ViewType;
    model: string | null;
    parameter: string | null;
    depth: number | null;
    period: number | null;
    mode: "absolute" | "relative" | null;
  };
  colormap: {
    name: string;
    cpt_path: string | null;
    cpt_id: string | null;
    reverse: boolean;
    range_mode: "auto" | "fixed" | "minmax" | "percentile";
    range: [number, number] | null;
    center: number | null;
    scope: "current_slice" | "model";
    symmetric: boolean | "auto";
    percentile: [number, number];
    show_colorbar: boolean;
    colorbar_position: "right" | "left" | "top" | "bottom";
    colorbar_label: string | null;
    ticks: number[] | null;
    extend: "neither" | "min" | "max" | "both";
  };
  interpolation: {
    method: "linear" | "nearest" | "none";
    spacing: number | "auto";
    extrapolate: boolean;
  };
  smoothing: { enabled: boolean };
  mask: {
    method: "auto" | "full" | "station_hull" | "valid_mask" | "polygon";
    stations: string | null;
    polygon: [number, number][] | null;
  };
  style: {
    font_family: string;
    font_size: number;
    axis_label_size: number;
    tick_label_size: number;
    colorbar_label_size: number;
    colorbar_tick_size: number;
    annotation_size: number;
    title_size: number;
    axis_line_width: number;
    major_tick_width: number;
    minor_tick_width: number;
    major_tick_length: number;
    minor_tick_length: number;
    tick_label_pad: number;
    axis_label_pad: number;
    grid_line_width: number;
    grid_alpha: number;
    colorbar_outline_width: number;
    colorbar_width_cm: number;
    colorbar_length_ratio: number;
    colorbar_gap_cm: number;
    colorbar_label_pad: number;
    title_pad: number;
    section_line_width: number;
    section_marker_size: number;
    tick_target: number;
    show_minor_ticks: boolean;
    background: string;
  };
  layout: { width_cm: number; width_unit: "cm" | "inch"; aspect: number | "auto" };
  export: { directory: string; format: "png" | "pdf" | "svg"; dpi: number };
  layers: LayerConfig[];
  models: ModelConfig[];
  section: SectionConfig | null;
  section_color_scale: SectionColorScaleConfig;
}

export type SectionColorScaleMode = "uniform" | "split_depth" | "split_moho";
export type SectionBandKey = "upper" | "lower";
export interface SectionColorScaleConfig {
  mode: SectionColorScaleMode;
  boundary_depth: number | null;
  moho_model: string | null;
  moho_variable: string | null;
  upper: ProjectConfig["colormap"];
  lower: ProjectConfig["colormap"];
  boundary_visible: boolean;
  boundary_color: string;
  boundary_linewidth: number;
  boundary_linestyle: "solid" | "dashed" | "dotted" | "dashdot";
}

export interface FontInfo {
  requested: string;
  resolved: string;
  substituted: boolean;
}
export interface BasemapInfo {
  status:
    | "coordinate_frame_only"
    | "terrain"
    | "terrain_and_coastline"
    | "terrain_and_basemap"
    | "basemap"
    | "basemap_and_coastline"
    | "coastline_only";
  reason: string;
}
export interface MapBounds {
  west: number;
  east: number;
  south: number;
  north: number;
}
export interface AxesBBoxPx {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
export interface ProjectionInfo {
  name: ProjectionName;
  crs: string;
  definition: string;
  units: string;
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  central_longitude: number | null;
  central_latitude: number | null;
  standard_parallels: [number, number] | null;
}
export interface ColorScaleInfo {
  colormap: string;
  colormap_identifier: string;
  reverse: boolean;
  vmin: number | null;
  vmax: number | null;
  center: number | null;
  symmetric: boolean;
  range_mode: string;
  scope: string;
  valid_values: number;
  missing_values: number;
  clamped_low: number;
  clamped_high: number;
  units: string | null;
}
export interface ReferenceInfo {
  method: string;
  region_requested: string;
  region_used: string;
  region_reason: string;
  weighting: string;
  units: string;
  levels: number[] | null;
  values: number[];
  station_layer: string | null;
  station_ids: string[];
  notes: string[];
  integration_algorithm: string | null;
}
export interface ScientificInfo {
  model_id: string;
  variable: string;
  units: string;
  representation: string;
  mode: string;
  level_axis: string | null;
  level: number | null;
  level_interpolated: boolean | null;
  requested_level: number | null;
  reference: ReferenceInfo | null;
  color_scale: ColorScaleInfo | null;
  mask_method_requested: string;
  mask_method_used: string;
  mask_reason: string;
  grid_shape: [number, number] | null;
}
export interface RenderedLayerInfo {
  id: string;
  type: LayerType;
  name: string | null;
  visible: boolean;
  zorder: number | null;
  status: string;
  detail: string | null;
}
export interface PreviewMetadata {
  schema_version: number;
  image: {
    width_px: number;
    height_px: number;
    dpi: number;
    pixel_origin: "top-left";
  };
  axes_bbox_px: AxesBBoxPx;
  projection: ProjectionInfo;
  map_bounds: MapBounds;
  valid_map_bounds: MapBounds;
  graticule: { longitude_deg: number[]; latitude_deg: number[] };
  font: FontInfo;
  basemap: BasemapInfo;
  scientific: ScientificInfo | null;
  layers: RenderedLayerInfo[];
  warnings: string[];
}
export interface PreviewResponse {
  render_id: string;
  revision: number;
  image_url: string;
  metadata: PreviewMetadata;
}
export interface SectionInfo {
  model_id: string;
  variable: string;
  units: string;
  representation: string;
  mode: string;
  start: [number, number];
  end: [number, number];
  total_km: number;
  depths_km: number[];
  depth_range: [number, number] | null;
  samples: number;
  distance_km: number[];
  reference: ReferenceInfo | null;
  mask_method_requested: string;
  mask_method_used: string;
  mask_reason: string;
  mask_station_layer: string | null;
  raw_valid_samples: number;
  valid_samples: number;
  masked_samples: number;
  warnings: string[];
}
export interface SectionBandScaleInfo extends ColorScaleInfo {
  key: SectionBandKey;
  label: string;
  show_colorbar: boolean;
  sample_count: number;
}
export interface SectionColorScaleInfo {
  mode: "split_depth" | "split_moho";
  upper: SectionBandScaleInfo;
  lower: SectionBandScaleInfo;
  boundary_depth_km: number | null;
  boundary_depths_km: (number | null)[] | null;
  boundary_valid_samples: number;
  boundary_missing_samples: number;
  unpartitioned_samples: number;
  moho_model: string | null;
  moho_variable: string | null;
  moho_depth_datum: string | null;
  boundary_visible: boolean;
  boundary_color: string;
  boundary_linewidth: number;
  boundary_linestyle: string;
  warnings: string[];
}
export interface SectionPreviewResponse {
  render_id: string;
  revision: number;
  image_url: string;
  metadata: {
    schema_version: number;
    image: { width_px: number; height_px: number; dpi: number; pixel_origin: "top-left" };
    axes_bbox_px: AxesBBoxPx;
    section: SectionInfo;
    color_scale: ColorScaleInfo | null;
    section_color_scale: SectionColorScaleInfo | null;
    font: FontInfo;
    warnings: string[];
  };
}
export interface GeographicLayerState {
  id: string;
  name?: string | null;
  type: "topography" | "coastline" | "land" | "ocean" | "lake" | "boundary";
  source: string;
  visible: boolean;
  status: "unavailable" | "available" | "error";
  reason: string;
  provider?: string | null;
  attribution?: string | null;
  license_id?: string | null;
  license_url?: string | null;
  category?: "builtin" | "downloaded" | "custom" | null;
  resolution?: string | null;
  version?: string | null;
}
export interface VariableSummary {
  name: string;
  units: string;
  representation: string;
  quantity: string | null;
}
export interface SourceSummary {
  path: string;
  sha256: string;
  size_bytes: number;
  role: string;
  level_axis: string | null;
  level_value: number | null;
}
export interface ModelSummary {
  id: string;
  name: string;
  topology: string;
  dims: string[];
  coordinate_axes: string[];
  level_axis: string | null;
  levels: number[] | null;
  longitude_branch: [number, number] | null;
  variables: VariableSummary[];
  sources: SourceSummary[];
}
export interface StationLayerSummary {
  id: string;
  station_count: number;
  source_path: string | null;
}
export interface ProjectResponse {
  schema_version: number;
  app_version: string;
  revision: number;
  reload_generation: number;
  project: { name: string };
  map: { region: number[]; projection: ProjectionName };
  view: { type: ViewType };
  source: { kind: "empty" | "file"; path: string | null; unsaved: boolean };
  resources: {
    geographic: { available: boolean; layers: GeographicLayerState[] };
  };
  models: ModelSummary[];
  station_layers: StationLayerSummary[];
  config: ProjectConfig | null;
  warnings: string[];
}
export type QueryPoint =
  | { kind: "pixel"; x: number; y: number }
  | { kind: "lonlat"; longitude: number; latitude: number };
export interface QueryResult {
  kind: "pixel" | "lonlat";
  input: { x: number; y: number } | { longitude: number; latitude: number };
  in_map: boolean;
  pixel: { x: number; y: number } | null;
  longitude: number | null;
  latitude: number | null;
  projected: { x: number; y: number } | null;
  value: number | null;
  value_status: "no_model" | "not_rendered" | "ok" | "unavailable" | "outside";
  value_source: "node" | "interpolated" | null;
  level_interpolated: boolean | null;
}
export interface QueryResponse {
  render_id: string;
  revision: number;
  results: QueryResult[];
}
export interface ExportResponse {
  filename: string;
  path: string;
  relative_path: string;
  sidecar_path: string;
  format: string;
  dpi: number;
  target: string;
  bytes: number;
  sha256: string;
  download_url: string;
  image_metadata: Record<string, unknown>;
}
export interface ColormapDescriptor {
  name: string;
  identifier: string;
  source: string;
  category: string;
  swatch: string[];
  sha256?: string;
  cpt_id?: string;
  color_model?: string;
  discrete?: boolean;
  source_path?: string | null;
}
export interface ProviderInfo {
  id: string;
  kind: string;
  dataset_version_id: string;
  display_name: string;
  resolution: string;
  format: string;
  license_id: string;
  license_url: string;
  attribution: string;
  attribution_required: boolean;
  not_for_navigation: boolean;
  url: string | null;
  expected_sha256: string | null;
  size_bytes: number | null;
  note: string | null;
  cached: boolean;
  cache_region: string;
  cache_manifest: Record<string, unknown> | null;
}
export interface UploadResponse {
  path: string;
  filename: string;
  bytes: number;
  sha256: string;
}
export interface ModelInspectTable {
  kind: "table";
  format: "table";
  delimiter: string;
  header: boolean;
  columns: string[];
  preview: string[][];
  row_count_hint: number;
  suggested_columns: string[];
  warnings: string[];
}
export interface ModelInspectNetcdf {
  kind: "netcdf";
  format: string;
  dimensions: Record<string, number>;
  coordinates: { name: string; dims: string[]; shape: number[]; units?: string }[];
  variables: {
    name: string;
    dims: string[];
    shape: number[];
    units?: string;
    attrs: Record<string, string>;
  }[];
  global_attrs: Record<string, string>;
  warnings: string[];
}
export type ModelInspectResponse = ModelInspectTable | ModelInspectNetcdf;

export interface GeoDownloadJob {
  id: string;
  provider_id: string;
  bounds: [number, number, number, number] | null;
  status: "queued" | "downloading" | "validating" | "done" | "error";
  bytes_received: number;
  bytes_total: number | null;
  error_code: string | null;
  error_message: string | null;
  retryable: boolean;
  cache: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface GeoDownloadJobsResponse {
  jobs: GeoDownloadJob[];
}

export interface BuiltinGeoAsset {
  kind: string;
  file: string;
  version: string;
  resolution: "50m";
  source_url: string;
  bytes: number;
  sha256: string;
  license_id: string;
  license_url: string;
  attribution_text: string;
  attribution_required: boolean;
  not_for_navigation: boolean;
  bundled: boolean;
}
