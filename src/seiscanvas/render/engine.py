"""Plot preparation and the Stage 2 Matplotlib/Cartopy rendering engine."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import cartopy.crs as ccrs
import numpy as np
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PolyCollection
from matplotlib.colors import LightSource, Normalize
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Patch, PathPatch
from matplotlib.ticker import FixedLocator, FuncFormatter
from pyproj import CRS
from shapely import intersects_xy
from shapely.geometry import Polygon

from seiscanvas.core.coordinates import align_longitudes_to_interval
from seiscanvas.core.errors import MaskError, ReferenceError, SamplingError, SectionError, UnitError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.core.masking import MaskResult, apply_mask, compute_display_mask
from seiscanvas.core.model import SeismicModel
from seiscanvas.core.reference import (
    ReferenceProfile,
    ReferenceSpec,
    absolute_to_relative,
    compute_reference,
    relative_to_absolute,
)
from seiscanvas.core.sections import geodesic_samples, vertical_section
from seiscanvas.core.slicing import horizontal_slice, native_levels
from seiscanvas.core.stations import station_convex_hull
from seiscanvas.core.units import convert_depth
from seiscanvas.geo.errors import GeoError
from seiscanvas.geo.readers import (
    read_area_features,
    read_earthquakes,
    read_line_features,
    read_terrain,
)
from seiscanvas.geo.resources import ResolvedResource, resolve_geographic_resources
from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.colormaps import ColormapError, resolve_colormap
from seiscanvas.render.models import (
    AxesBBoxPx,
    BasemapInfo,
    ColorScaleInfo,
    FontInfo,
    GraticuleInfo,
    ImageInfo,
    MapBounds,
    MapDataInfo,
    PreviewMetadata,
    ProjectionInfo,
    ReferenceInfo,
    RenderedLayerInfo,
    SectionBandScaleInfo,
    SectionColorScaleInfo,
    SectionInfo,
    SectionPreviewMetadata,
)
from seiscanvas.render.preview import (
    PREVIEW_DPI,
    PreviewRenderError,
    _contrast_colors,
    _format_degree,
    _nice_step,
    _resolve_font,
    _step_decimals,
    _tick_values,
)
from seiscanvas.render.projection import (
    ProjectionError,
    lonlat_to_projected_for,
    projection_info,
)
from seiscanvas.render.publication import (
    PUBLICATION_FONT_CHAIN,
    PublicationStyle,
    apply_axis_presentation,
)


@dataclass(slots=True)
class ColorScale:
    colormap: Any
    info: ColorScaleInfo


@dataclass(slots=True)
class MapPreparation:
    """All scientific inputs and derived values used by one map figure."""

    source_model: SeismicModel
    model: SeismicModel
    model_settings: Any
    variable: str
    units: str
    representation: str
    mode: str
    level_axis: str | None
    level: float | None
    requested_level: float | None
    level_interpolated: bool | None
    method: str
    longitude_edges: np.ndarray
    latitude_edges: np.ndarray
    longitude_centers: np.ndarray
    latitude_centers: np.ndarray
    values: np.ndarray
    reference: ReferenceProfile | None
    mask_result: MaskResult
    color_scale: ColorScale
    warnings: tuple[str, ...]

    @property
    def grid_shape(self) -> tuple[int, int]:
        return self.values.shape

    def map_data_info(self) -> MapDataInfo:
        return MapDataInfo(
            model_id=self.model.id,
            variable=self.variable,
            units=self.units,
            representation=self.representation,
            mode=self.mode,
            level_axis=self.level_axis,
            level=self.level,
            level_interpolated=self.level_interpolated,
            requested_level=self.requested_level,
            reference=reference_info(self.reference),
            color_scale=self.color_scale.info,
            mask_method_requested=self.mask_result.method_requested,
            mask_method_used=self.mask_result.method_used,
            mask_reason=self.mask_result.reason,
            grid_shape=self.grid_shape,
        )


def reference_info(profile: ReferenceProfile | None) -> ReferenceInfo | None:
    if profile is None:
        return None
    return ReferenceInfo(
        method=profile.method,
        region_requested=profile.region_requested,
        region_used=profile.region_used,
        region_reason=profile.region_reason,
        weighting=profile.weighting,
        units=profile.units,
        levels=list(profile.levels) if profile.levels is not None else None,
        values=[float(item) for item in profile.values],
        station_layer=profile.station_layer,
        station_ids=list(profile.station_ids),
        notes=list(profile.notes),
        integration_algorithm=profile.integration_algorithm,
    )


def _fail(code: str, message: str) -> PreviewRenderError:
    return PreviewRenderError(code, message)


def _bounds(config: ProjectConfig) -> MapBounds:
    west, east, south, north = (float(value) for value in config.map.region)
    return MapBounds(west=west, east=east, south=south, north=north)


def _find_model_settings(config: ProjectConfig, model_id: str):
    hit = next((settings for settings in config.models if settings.id == model_id), None)
    if hit is None:
        raise _fail("model_not_found", f"view.model references unknown model {model_id!r}")
    return hit


def _reference_policy(model_settings, variable: str):
    override = model_settings.variables.get(variable)
    if override is not None and override.reference is not None:
        return override.reference
    return model_settings.reference


def _selected_model(config: ProjectConfig, data, *, allow_missing: bool = False) -> tuple[SeismicModel | None, str | None]:
    view = config.view
    if view.model is None:
        if allow_missing:
            return None, None
        raise _fail("no_model", "the view has no selected model")
    model = data.models.get(view.model)
    if model is None:
        raise _fail("model_not_found", f"view.model references unknown model {view.model!r}")
    if view.parameter is None or view.parameter not in model.variable_names:
        raise _fail(
            "variable_not_found",
            f"view.parameter {view.parameter!r} is not a variable of model {view.model!r}",
        )
    return model, view.parameter


def _reference_for(
    model: SeismicModel,
    model_settings,
    variable: str,
    config: ProjectConfig,
    data,
    base_dir: Path | None = None,
) -> ReferenceProfile | None:
    policy = _reference_policy(model_settings, variable)
    if policy is None:
        return None
    if policy.method == "explicit" and (policy.path is not None or policy.variable is not None):
        from seiscanvas.io.reference_sources import load_explicit_reference_profile

        try:
            return load_explicit_reference_profile(model, variable, policy, base_dir)
        except ReferenceError as exc:
            raise _fail("reference_failed", str(exc)) from exc
    stations = None
    if policy.stations is not None:
        stations = data.stations.get(policy.stations)
        if stations is None:
            raise _fail(
                "reference_station_layer_missing",
                f"reference.stations {policy.stations!r} is not one of the loaded station layers",
            )
    try:
        return compute_reference(
            model,
            variable,
            ReferenceSpec.from_settings(policy),
            stations=stations,
            map_region=tuple(float(item) for item in config.map.region),
        )
    except (ReferenceError, MaskError, SamplingError) as exc:
        raise _fail("reference_failed", str(exc)) from exc


def _model_for_mode(
    model: SeismicModel,
    model_settings,
    variable: str,
    config: ProjectConfig,
    data,
    base_dir: Path | None = None,
) -> tuple[SeismicModel, ReferenceProfile | None, str, list[str]]:
    metadata = model.variable_metadata(variable)
    requested = config.view.mode
    if requested is None:
        mode = metadata.representation if metadata.representation in {"absolute", "relative"} else "absolute"
    else:
        mode = requested
    warnings: list[str] = []
    policy = _reference_policy(model_settings, variable)
    reference: ReferenceProfile | None = None

    if metadata.representation == "absolute":
        if policy is not None:
            reference = _reference_for(model, model_settings, variable, config, data, base_dir)
        if mode == "relative":
            if reference is None:
                raise _fail(
                    "reference_required",
                    f"relative view for absolute variable {variable!r} requires a reference policy",
                )
            try:
                return absolute_to_relative(model, variable, reference), reference, mode, warnings
            except ReferenceError as exc:
                raise _fail("relative_conversion_failed", str(exc)) from exc
        return model, reference, mode, warnings

    if metadata.representation == "relative":
        if mode == "absolute":
            if policy is None:
                raise _fail(
                    "reference_required",
                    f"absolute view for relative variable {variable!r} requires an absolute reference",
                )
            # Stage 1's inverse transform accepts a km/s reference profile. For an
            # explicit reference we can construct that profile directly; a
            # horizontal mean of percent anomalies is not an absolute Vref.
            if policy.method != "explicit":
                raise _fail(
                    "inverse_reference_not_supported",
                    "an inverse transform of a relative model requires explicit absolute "
                    "reference values; a horizontal mean of percent anomalies is not a Vref",
                )
            explicit = _reference_for(model, model_settings, variable, config, data, base_dir)
            assert explicit is not None
            absolute_reference = replace(explicit, units="km/s")
            try:
                return (
                    relative_to_absolute(model, variable, absolute_reference),
                    absolute_reference,
                    mode,
                    warnings,
                )
            except ReferenceError as exc:
                raise _fail("relative_conversion_failed", str(exc)) from exc
        return model, None, mode, warnings

    if mode == "relative":
        raise _fail(
            "unknown_representation",
            f"variable {variable!r} has unknown representation and cannot be converted to relative",
        )
    warnings.append(
        f"variable {variable!r} has unknown representation; showing values without a relative transform"
    )
    return model, None, mode, warnings


def _display_mask_inputs(config: ProjectConfig, data):
    mask_settings = config.mask
    stations = None
    if mask_settings.stations is not None:
        stations = data.stations.get(mask_settings.stations)
        if stations is None:
            raise _fail(
                "mask_station_layer_missing",
                f"mask.stations {mask_settings.stations!r} is not a loaded station layer",
            )
    polygon = None
    if mask_settings.polygon is not None:
        try:
            polygon = Polygon(mask_settings.polygon)
        except Exception as exc:
            raise _fail("invalid_mask_polygon", str(exc)) from exc
        if polygon.is_empty:
            raise _fail("invalid_mask_polygon", "mask.polygon is empty")
    return stations, polygon


def _display_mask(
    config: ProjectConfig,
    model: SeismicModel,
    variable: str,
    data,
) -> MaskResult:
    stations, polygon = _display_mask_inputs(config, data)
    try:
        return compute_display_mask(
            model,
            variable,
            config.mask.method,
            stations=stations,
            polygon=polygon,
        )
    except MaskError as exc:
        raise _fail("mask_failed", str(exc)) from exc


def _target_mask(
    config: ProjectConfig,
    data,
    model: SeismicModel,
    mask_result: MaskResult,
    mesh_lon: np.ndarray,
    mesh_lat: np.ndarray,
) -> np.ndarray:
    allowed = np.ones(mesh_lon.shape, dtype=bool)
    if mask_result.method_used == "station_hull":
        stations, _polygon = _display_mask_inputs(config, data)
        if stations is None:
            raise _fail("mask_failed", "display mask selected station_hull without a station layer")
        longitude = np.asarray(model.dataset["longitude"].values, dtype=float)
        try:
            hull = station_convex_hull(stations, (float(longitude.min()), float(longitude.max())))
        except MaskError as exc:
            raise _fail("mask_failed", str(exc)) from exc
        allowed &= np.asarray(intersects_xy(hull, mesh_lon, mesh_lat), dtype=bool)
    elif mask_result.method_used == "polygon":
        _stations, polygon = _display_mask_inputs(config, data)
        assert polygon is not None
        allowed &= np.asarray(intersects_xy(polygon, mesh_lon, mesh_lat), dtype=bool)
    return allowed


def _cell_edges(centers: np.ndarray) -> np.ndarray:
    if centers.size < 2:
        raise _fail("empty_slice", "a gridded slice needs at least two coordinates on each axis")
    midpoint = (centers[:-1] + centers[1:]) / 2.0
    first = centers[0] - (centers[1] - centers[0]) / 2.0
    last = centers[-1] + (centers[-1] - centers[-2]) / 2.0
    return np.concatenate(([first], midpoint, [last]))


def _target_axes(config: ProjectConfig, bounds: MapBounds) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    west, east, south, north = bounds.west, bounds.east, bounds.south, bounds.north
    spacing = config.interpolation.spacing
    if isinstance(spacing, (int, float)):
        n_lon = int(math.ceil((east - west) / float(spacing)))
        n_lat = int(math.ceil((north - south) / float(spacing)))
    else:
        longest = max(east - west, north - south)
        n_lon = int(round(240 * (east - west) / longest))
        n_lat = int(round(240 * (north - south) / longest))
    n_lon = max(2, min(600, n_lon))
    n_lat = max(2, min(600, n_lat))
    lon_edges = np.linspace(west, east, n_lon + 1)
    lat_edges = np.linspace(south, north, n_lat + 1)
    return (
        (lon_edges[:-1] + lon_edges[1:]) / 2.0,
        (lat_edges[:-1] + lat_edges[1:]) / 2.0,
        lon_edges,
        lat_edges,
    )


def _slice_for_map(
    config: ProjectConfig,
    model: SeismicModel,
    variable: str,
    level: float | None,
    bounds: MapBounds,
) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    bool | None,
]:
    method = config.interpolation.method
    if method == "none":
        if model.topology.is_scattered:
            raise _fail(
                "no_interpolation_scatter",
                "no-interpolation display on scattered data needs explicit node rendering; "
                "choose linear or nearest sampling",
            )
        try:
            array = horizontal_slice(model, variable, level, method="none")
        except SamplingError as exc:
            raise _fail("slice_failed", str(exc)) from exc
        lon = np.asarray(array["longitude"].values, dtype=float)
        lat = np.asarray(array["latitude"].values, dtype=float)
        values = np.asarray(array.values, dtype=float)
        lon_edges = _cell_edges(lon)
        lat_edges = _cell_edges(lat)
        interpolated = array.attrs.get("interpolated_level")
        return lon, lat, lon_edges, lat_edges, values, interpolated
    lon_centers, lat_centers, lon_edges, lat_edges = _target_axes(config, bounds)
    try:
        array = horizontal_slice(
            model,
            variable,
            level,
            longitudes=lon_centers,
            latitudes=lat_centers,
            method=method,
        )
    except SamplingError as exc:
        raise _fail("slice_failed", str(exc)) from exc
    return (
        lon_centers,
        lat_centers,
        lon_edges,
        lat_edges,
        np.asarray(array.values, dtype=float),
        array.attrs.get("interpolated_level"),
    )


def _range_values(
    config: ProjectConfig,
    model: SeismicModel,
    variable: str,
    mask_result: MaskResult,
) -> np.ndarray:
    try:
        masked = apply_mask(model.field(variable), mask_result.mask)
    except Exception:
        masked = model.field(variable)
    return np.asarray(masked.values, dtype=float)


def _color_scale(
    config: ProjectConfig,
    values_for_range: np.ndarray,
    *,
    mode: str,
    units: str,
    colormap,
    colormap_info: dict[str, Any],
    slice_values: np.ndarray,
) -> ColorScale:
    values = np.asarray(values_for_range, dtype=float)
    finite = values[np.isfinite(values)]
    cm = config.colormap
    vmin: float | None
    vmax: float | None
    if cm.range_mode == "fixed":
        assert cm.range is not None
        vmin, vmax = float(cm.range[0]), float(cm.range[1])
    elif finite.size == 0:
        vmin = vmax = None
    elif cm.range_mode == "percentile":
        low, high = np.nanpercentile(finite, cm.percentile)
        vmin, vmax = float(low), float(high)
    else:
        vmin, vmax = float(np.nanmin(finite)), float(np.nanmax(finite))
    symmetric_requested = cm.symmetric
    symmetric = (
        (mode == "relative")
        if symmetric_requested == "auto"
        else bool(symmetric_requested)
    )
    if vmin is not None and vmax is not None and cm.range_mode != "fixed" and symmetric:
        center = float(cm.center) if cm.center is not None else 0.0
        half = max(abs(vmin - center), abs(vmax - center))
        vmin, vmax = center - half, center + half
    if vmin is not None and vmax is not None and vmin == vmax:
        pad = max(abs(vmin) * 1e-6, 1e-9)
        vmin, vmax = vmin - pad, vmax + pad
    slice_finite = np.asarray(slice_values, dtype=float)
    clamped_low = int(np.sum(np.isfinite(slice_finite) & (slice_finite < vmin))) if vmin is not None else 0
    clamped_high = int(np.sum(np.isfinite(slice_finite) & (slice_finite > vmax))) if vmax is not None else 0
    info = ColorScaleInfo(
        colormap=cm.name,
        colormap_identifier=str(colormap_info.get("identifier", cm.name)),
        reverse=cm.reverse,
        vmin=vmin,
        vmax=vmax,
        center=cm.center,
        symmetric=symmetric,
        range_mode=cm.range_mode,
        scope=cm.scope,
        valid_values=int(finite.size),
        missing_values=int(values.size - finite.size),
        clamped_low=clamped_low,
        clamped_high=clamped_high,
        units=units,
    )
    return ColorScale(colormap=colormap, info=info)


def _choose_level(config: ProjectConfig, model: SeismicModel, variable: str) -> tuple[float | None, float | None]:
    view = config.view
    if model.level_axis is None:
        if view.depth is not None or view.period is not None:
            raise _fail("level_axis_mismatch", "a level was selected for a model without depth/period")
        return None, None
    if model.level_axis == "depth":
        if view.period is not None:
            raise _fail("level_axis_mismatch", "view.period is set but the selected model is a depth model")
        requested = view.depth
    else:
        if view.depth is not None:
            raise _fail("level_axis_mismatch", "view.depth is set but the selected model is a period model")
        requested = view.period
    if requested is not None:
        return float(requested), requested
    try:
        available = native_levels(model, variable)
    except SamplingError:
        available = model.level_values
    if available is None or available.size == 0:
        raise _fail("no_native_level", "the model has no native valid depth/period level to show")
    return float(available[0]), None


def _map_color_scale(
    config: ProjectConfig,
    transformed: SeismicModel,
    variable: str,
    mask_result: MaskResult,
    values: np.ndarray,
    units: str,
    base_dir: Path | None,
    *,
    mode: str,
) -> ColorScale:
    if config.colormap.scope == "model":
        range_values = _range_values(config, transformed, variable, mask_result)
    else:
        range_values = values
    try:
        colormap, colormap_info = resolve_colormap(
            config.colormap.name,
            reverse=config.colormap.reverse,
            cpt_path=config.colormap.cpt_path,
            cpt_id=config.colormap.cpt_id,
            base_dir=base_dir,
        )
    except ColormapError as exc:
        raise _fail(exc.code, exc.message) from exc
    return _color_scale(
        config,
        range_values,
        mode=mode,
        units=units,
        colormap=colormap,
        colormap_info=colormap_info,
        slice_values=values,
    )


def refresh_map_color_scale(
    preparation: MapPreparation,
    config: ProjectConfig,
    base_dir: Path | None,
) -> MapPreparation:
    """Rebuild only the colour scale for cached scientific map preparation.

    The model/fields/slice/mask/reference arrays are not changed.  A new colour
    map, range mode, centre/symmetry, reverse setting or colourbar setting
    therefore reuses scientific preparation and cannot change sampled values.
    """

    scale = _map_color_scale(
        config,
        preparation.model,
        preparation.variable,
        preparation.mask_result,
        preparation.values,
        preparation.units,
        base_dir,
        mode=preparation.mode,
    )
    return replace(preparation, color_scale=scale)


def prepare_map_data(
    config: ProjectConfig,
    data,
    base_dir: Path | None = None,
) -> MapPreparation:
    model, variable = _selected_model(config, data)
    assert model is not None and variable is not None
    model_settings = _find_model_settings(config, model.id)
    try:
        transformed, reference, mode, warnings = _model_for_mode(
            model, model_settings, variable, config, data, base_dir
        )
    except PreviewRenderError:
        raise
    metadata = transformed.variable_metadata(variable)
    level, requested_level = _choose_level(config, transformed, variable)
    bounds = _bounds(config)
    (
        lon_centers,
        lat_centers,
        lon_edges,
        lat_edges,
        values,
        interpolated,
    ) = _slice_for_map(config, transformed, variable, level, bounds)
    mask_result = _display_mask(config, transformed, variable, data)
    mesh_lon, mesh_lat = np.meshgrid(lon_centers, lat_centers)
    allowed = _target_mask(config, data, transformed, mask_result, mesh_lon, mesh_lat)
    # Preserve scientific NaNs from sampling while applying the display mask.
    values = np.asarray(values, dtype=float).copy()
    values[~allowed] = np.nan

    scale = _map_color_scale(
        config,
        transformed,
        variable,
        mask_result,
        values,
        metadata.units,
        base_dir,
        mode=mode,
    )
    if not np.any(np.isfinite(values)):
        warnings.append(
            "no valid sample falls inside the current map/mask; the coordinate frame is still shown"
        )
    return MapPreparation(
        source_model=model,
        model=transformed,
        model_settings=model_settings,
        variable=variable,
        units=metadata.units,
        representation=metadata.representation,
        mode=mode,
        level_axis=transformed.level_axis,
        level=level,
        requested_level=requested_level,
        level_interpolated=bool(interpolated) if interpolated is not None else None,
        method=config.interpolation.method,
        longitude_edges=lon_edges,
        latitude_edges=lat_edges,
        longitude_centers=lon_centers,
        latitude_centers=lat_centers,
        values=values,
        reference=reference,
        mask_result=mask_result,
        color_scale=scale,
        warnings=tuple(warnings),
    )


@lru_cache(maxsize=48)
def _cartopy_projection(definition: str):
    """Cartopy projection object used for map geometry transforms."""

    return ccrs.Projection(CRS.from_proj4(definition))


def _transform_cartopy(
    projection: ProjectionInfo, longitude: np.ndarray, latitude: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    points = _cartopy_projection(projection.definition).transform_points(
        ccrs.PlateCarree(), np.asarray(longitude, dtype=float), np.asarray(latitude, dtype=float)
    )
    return np.asarray(points[..., 0]), np.asarray(points[..., 1])


def _build_projection(
    config: ProjectConfig, bounds: MapBounds
) -> ProjectionInfo:
    try:
        return projection_info(
            bounds,
            config.map.projection,
            central_longitude=config.map.central_longitude,
            central_latitude=config.map.central_latitude,
            standard_parallels=config.map.standard_parallels,
        )
    except (ProjectionError, Exception) as exc:
        if isinstance(exc, PreviewRenderError):
            raise
        raise _fail("projection_failed", f"cannot project the map region: {exc}") from exc


def _colorbar_layout(
    position: str,
    *,
    dpi: int,
    margins: dict[str, float],
    axes_width: float,
    axes_height: float,
    width_px: int,
    height_px: int,
    style: PublicationStyle,
) -> dict[str, float]:
    """Return publication-sized colorbar geometry for the four positions.

    Width, length fraction and gap are all physical (cm or ratio), so changing
    preview DPI changes resolution only.  Horizontal bars are centred over or
    under the axes; vertical bars are centred along the axes height.
    """

    thickness = style.colorbar_width_cm / 2.54 * dpi
    gap = style.colorbar_gap_cm / 2.54 * dpi
    bar_height = axes_height * style.colorbar_length_ratio
    bar_bottom = margins["bottom"] + (axes_height - bar_height) / 2.0
    if position == "right":
        geometry = {
            "colorbar_left": float(margins["left"] + axes_width + gap),
            "colorbar_width": float(thickness),
            "colorbar_bottom": float(bar_bottom),
            "colorbar_height": float(bar_height),
        }
    elif position == "left":
        # Reserve label room to the left of the bar exactly as before; the
        # bar width/length themselves remain publication-configurable.
        geometry = {
            "colorbar_left": float(margins["left"] - 0.86 * dpi),
            "colorbar_width": float(thickness),
            "colorbar_bottom": float(bar_bottom),
            "colorbar_height": float(bar_height),
        }
    else:
        bar_width = axes_width * style.colorbar_length_ratio
        if position == "top":
            bar_bottom = margins["bottom"] + axes_height + gap
        elif position == "bottom":
            bar_bottom = 0.55 * dpi
        else:  # pragma: no cover - Literal schema prevents this
            raise _fail("invalid_colorbar_position", f"unsupported colorbar position {position!r}")
        geometry = {
            "colorbar_left": float(margins["left"] + (axes_width - bar_width) / 2.0),
            "colorbar_width": float(bar_width),
            "colorbar_bottom": float(bar_bottom),
            "colorbar_height": float(thickness),
        }
    if (
        geometry["colorbar_left"] < 0
        or geometry["colorbar_bottom"] < 0
        or geometry["colorbar_left"] + geometry["colorbar_width"] > width_px
        or geometry["colorbar_bottom"] + geometry["colorbar_height"] > height_px
    ):
        raise _fail("preview_too_small", "the layout has no room for the selected colorbar position")
    return geometry


def _colorbar_side_style(colorbar, position: str) -> str:
    """Apply tick/label side for a position and return its orientation."""

    if position in {"left", "right"}:
        if position == "left":
            colorbar.ax.yaxis.set_ticks_position("left")
            colorbar.ax.yaxis.set_label_position("left")
        return "vertical"
    if position == "top":
        colorbar.ax.xaxis.set_ticks_position("top")
        colorbar.ax.xaxis.set_label_position("top")
    elif position == "bottom":
        colorbar.ax.xaxis.set_ticks_position("bottom")
        colorbar.ax.xaxis.set_label_position("bottom")
    return "horizontal"


def _colorbar_tick_labels(colorbar, position: str):
    if position in {"left", "right"}:
        return colorbar.ax.get_yticklabels()
    return colorbar.ax.get_xticklabels()


def _format_colorbar_tick_value(value: float, decimals: int) -> str:
    """Format one tick at a fixed precision, trimming zeros and negative zero."""

    text = f"{float(value):.{decimals}f}"
    if text.startswith("-") and float(text) == 0.0:
        text = text[1:]
    text = text.rstrip("0").rstrip(".")
    return text or "0"


def _format_colorbar_tick_values(values) -> list[str]:
    """Use at most two decimals; increase precision only if neighbours collide.

    This is label formatting only. It never changes tick locations, the
    mappable norm, the colorbar range or any scientific value.
    """

    numbers = [float(value) for value in values]
    if not numbers:
        return []
    for decimals in range(2, 16):
        labels = [_format_colorbar_tick_value(value, decimals) for value in numbers]
        if all(first != second for first, second in zip(labels, labels[1:], strict=False)):
            return labels
    # Pathological near-identical ticks: fall back to general precision while
    # still avoiding a negative zero label.
    return [
        "0" if value == 0.0 else f"{value:.15g}" for value in numbers
    ]


def _apply_colorbar_tick_label_format(colorbar, position: str) -> None:
    axis = colorbar.ax.yaxis if position in {"left", "right"} else colorbar.ax.xaxis
    decimals = 2
    labels = _format_colorbar_tick_values(colorbar.get_ticks())
    if labels:
        # Recover the chosen precision by finding the first d whose output
        # matches; no tick locator or value is modified.
        for candidate in range(2, 16):
            if labels == [
                _format_colorbar_tick_value(float(value), candidate)
                for value in colorbar.get_ticks()
            ]:
                decimals = candidate
                break
        else:
            axis.set_major_formatter(FuncFormatter(lambda value, _pos: "0" if float(value) == 0.0 else f"{float(value):.15g}"))
            return
    axis.set_major_formatter(
        FuncFormatter(lambda value, _pos: _format_colorbar_tick_value(float(value), decimals))
    )


def _map_layout(
    config: ProjectConfig,
    projection: ProjectionInfo,
    *,
    dpi: int,
    has_colorbar: bool,
) -> dict[str, float]:
    width_px = int(round(config.layout.width_cm / 2.54 * dpi))
    style = PublicationStyle.from_settings(config.style)
    margins_in = {"left": 0.85, "right": 0.36, "top": 0.50, "bottom": 0.80}
    if has_colorbar:
        position = config.colormap.colorbar_position
        if position == "right":
            margins_in["right"] = 1.30
        elif position == "left":
            margins_in["left"] = 1.55
        elif position == "top":
            margins_in["top"] = 1.15
        elif position == "bottom":
            margins_in["bottom"] = 1.55
    margins = {name: int(round(inches * dpi)) for name, inches in margins_in.items()}
    axes_width = width_px - margins["left"] - margins["right"]
    if axes_width < 80:
        raise _fail("preview_too_small", "layout.width_cm is too small for map labels/colorbar")
    x_span = projection.x_max - projection.x_min
    y_span = projection.y_max - projection.y_min
    if x_span <= 0 or y_span <= 0:
        raise _fail("projection_failed", "the projection has a degenerate extent")
    axes_height = axes_width / (x_span / y_span)
    if axes_height < 80:
        raise _fail(
            "preview_too_small",
            "the map region is too flat for readable coordinate labels at this width",
        )
    height_px = int(round(margins["top"] + axes_height + margins["bottom"]))
    if height_px > 6000:
        raise _fail(
            "preview_too_large",
            "the map region is too tall for an interactive preview",
        )
    top_margin = height_px - margins["bottom"] - axes_height
    if top_margin < 0:
        height_px = int(math.ceil(margins["top"] + axes_height + margins["bottom"]))
        top_margin = height_px - margins["bottom"] - axes_height
    result: dict[str, float] = {
        "width_px": float(width_px),
        "height_px": float(height_px),
        "left": float(margins["left"]),
        "bottom": float(margins["bottom"]),
        "width": float(axes_width),
        "height": float(axes_height),
        "top": float(top_margin),
    }
    if has_colorbar:
        result.update(
            _colorbar_layout(
                config.colormap.colorbar_position,
                dpi=dpi,
                margins=margins,
                axes_width=axes_width,
                axes_height=axes_height,
                width_px=width_px,
                height_px=height_px,
                style=style,
            )
        )
    return result


def _projected_edges(prep: MapPreparation, projection: ProjectionInfo) -> tuple[np.ndarray, np.ndarray]:
    lon, lat = np.meshgrid(prep.longitude_edges, prep.latitude_edges)
    x, y = _transform_cartopy(projection, lon, lat)
    return np.asarray(x, dtype=float), np.asarray(y, dtype=float)


def _projected_centers(prep: MapPreparation, projection: ProjectionInfo) -> tuple[np.ndarray, np.ndarray]:
    lon, lat = np.meshgrid(prep.longitude_centers, prep.latitude_centers)
    x, y = _transform_cartopy(projection, lon, lat)
    return np.asarray(x, dtype=float), np.asarray(y, dtype=float)


def _layer_label(layer) -> str:
    if getattr(layer, "name", None):
        return str(layer.name)
    return {
        "topography": "地形",
        "coastline": "海岸线",
        "land": "陆地",
        "ocean": "海洋",
        "lake": "湖泊",
        "boundary": "国界与行政区划",
        "station": "台站",
        "fault": "断裂",
        "earthquake": "地震",
    }.get(layer.type, layer.type)


def _zorder(layer, default: int) -> int:
    return int(layer.zorder) if getattr(layer, "zorder", None) is not None else default


def _terrain_rgba(
    layer,
    config: ProjectConfig,
    values: np.ndarray,
) -> tuple[Any, Any]:
    import matplotlib

    name = layer.colormap
    try:
        colormap = matplotlib.colormaps[name]
    except (KeyError, TypeError):
        colormap = matplotlib.colormaps["Greys"]
    if layer.reverse:
        colormap = colormap.reversed()
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return colormap, Normalize(0, 1)
    vmin, vmax = float(finite.min()), float(finite.max())
    if vmin == vmax:
        pad = max(abs(vmin) * 1e-6, 1e-9)
        vmin, vmax = vmin - pad, vmax + pad
    return colormap, Normalize(vmin, vmax)


def _draw_area_geometries(
    geometries,
    *,
    projection: ProjectionInfo,
    axes,
    color: str,
    alpha: float,
    zorder: float,
    bounds: MapBounds,
    edgecolor: str | None = None,
    linewidth: float = 0.0,
    linestyle: str = "solid",
) -> int:
    """Project Natural Earth polygons (including holes) and fill them once."""

    from cartopy.mpl.path import shapely_to_path
    from matplotlib.path import Path
    from shapely.affinity import translate
    from shapely.geometry import box

    target_box = box(bounds.west, bounds.south, bounds.east, bounds.north)
    mid = (bounds.west + bounds.east) / 2.0
    paths: list[Path] = []
    for geometry in geometries:
        shift = round((mid - float(geometry.centroid.x)) / 360.0) * 360.0
        candidate = translate(geometry, xoff=shift) if shift else geometry
        if not candidate.intersects(target_box):
            continue
        converted = shapely_to_path(candidate)
        candidate_paths = converted if isinstance(converted, (list, tuple)) else [converted]
        for path in candidate_paths:
            vertices = np.asarray(path.vertices, dtype=float)
            if vertices.shape[0] < 3:
                continue
            x, y = _transform_cartopy(projection, vertices[:, 0], vertices[:, 1])
            finite = np.isfinite(x) & np.isfinite(y)
            # Drop blocks that cannot be rendered by the active projection.
            if np.count_nonzero(finite) < 3:
                continue
            paths.append(
                Path(
                    np.column_stack([np.where(finite, x, np.nan), np.where(finite, y, np.nan)]),
                    path.codes,
                )
            )
    if not paths:
        return 0
    # PathPatch respects polygon holes from shapely via the nonzero winding rule.
    axes.add_patch(
        PathPatch(
            Path.make_compound_path(*paths),
            facecolor=color,
            edgecolor=edgecolor or "none",
            linewidth=linewidth if edgecolor is not None else 0.0,
            linestyle=linestyle if edgecolor is not None else "solid",
            alpha=alpha,
            zorder=zorder,
            antialiased=True,
            joinstyle="round",
        )
    )
    return len(paths)


def _visible_lines(
    lines: list[np.ndarray],
    bounds: MapBounds,
) -> list[np.ndarray]:
    """Align lines to the map longitude branch and clip by rectangles in lon/lat."""

    interval = (bounds.west, bounds.east)
    margin = max(bounds.east - bounds.west, bounds.north - bounds.south) * 0.12 + 0.5
    output: list[np.ndarray] = []
    for line in lines:
        if line.ndim != 2 or line.shape[0] < 2:
            continue
        aligned = align_longitudes_to_interval(line[:, 0], interval)
        inside = (
            (aligned >= bounds.west - margin)
            & (aligned <= bounds.east + margin)
            & (line[:, 1] >= bounds.south - margin)
            & (line[:, 1] <= bounds.north + margin)
        )
        if not np.any(inside):
            continue
        # Split into contiguous pieces of inside vertices (+ one neighbour on
        # each side) so a global coastline does not streak through a local map.
        indices = np.flatnonzero(inside)
        starts = np.concatenate(([0], np.flatnonzero(np.diff(indices) > 1) + 1))
        ends = np.concatenate((starts[1:], [indices.size]))
        for start, stop in zip(starts, ends, strict=False):
            i0 = max(0, int(indices[start]) - 1)
            i1 = min(line.shape[0], int(indices[stop - 1]) + 2)
            piece = np.column_stack([aligned[i0:i1], line[i0:i1, 1]])
            if piece.shape[0] >= 2:
                output.append(piece)
    return output


def _draw_resource_layers(
    *,
    config: ProjectConfig,
    prep: MapPreparation,
    projection: ProjectionInfo,
    axes,
    data,
    base_dir: Path,
    x_edges: np.ndarray,
    y_edges: np.ndarray,
    mesh_lon: np.ndarray,
    mesh_lat: np.ndarray,
    warnings: list[str],
) -> tuple[list[RenderedLayerInfo], BasemapInfo, bool, bool]:
    style = PublicationStyle.from_settings(config.style)
    _annotation_family, annotation_path, _annotation_substituted = _resolve_font(
        config.style.font_family
    )
    annotation_font = style.annotation_font(annotation_path)
    resolved = resolve_geographic_resources(config, base_dir=base_dir)
    layer_infos: list[RenderedLayerInfo] = []
    terrain_drawn = False
    coastline_drawn = False
    basemap_drawn = False
    for layer in config.layers:
        if layer.type == "topography":
            resource: ResolvedResource | None = resolved.get(layer.id)
            status = resource.status if resource else "unavailable"
            detail = resource.reason if resource else None
            if resource is not None and resource.status == "available" and resource.path is not None:
                try:
                    grid = read_terrain(resource.path)
                    sampled = grid.sample(mesh_lon, mesh_lat)
                    if np.any(np.isfinite(sampled)):
                        cmap, norm = _terrain_rgba(layer, config, sampled)
                        masked = np.ma.masked_invalid(sampled)
                        if layer.visible:
                            axes.pcolormesh(
                                x_edges,
                                y_edges,
                                masked,
                                cmap=cmap,
                                norm=norm,
                                shading="flat",
                                alpha=float(layer.alpha),
                                zorder=_zorder(layer, 4),
                                antialiased=False,
                                rasterized=True,
                            )
                            if layer.hillshade:
                                try:
                                    shade = LightSource(azdeg=315, altdeg=45).hillshade(
                                        np.where(np.isfinite(sampled), sampled, np.nanmin(sampled))
                                    )
                                    axes.pcolormesh(
                                        x_edges,
                                        y_edges,
                                        np.ma.masked_invalid(shade),
                                        cmap="gray",
                                        norm=Normalize(0.0, 1.0),
                                        shading="flat",
                                        alpha=float(layer.alpha) * 0.25,
                                        zorder=_zorder(layer, 4) + 0.1,
                                        antialiased=False,
                                        rasterized=True,
                                    )
                                except Exception:
                                    warnings.append("terrain hillshade could not be computed; elevation colours are shown")
                            terrain_drawn = True
                            detail = resource.reason
                        else:
                            detail = "hidden"
                    else:
                        status = "unavailable"
                        detail = "terrain has no finite samples in this view"
                        warnings.append(f"terrain layer {layer.id!r}: no finite samples in this view")
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"terrain layer {layer.id!r} could not be read: {exc}")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id,
                    type=layer.type,
                    name=_layer_label(layer),
                    visible=layer.visible,
                    zorder=layer.zorder,
                    status=status,
                    detail=detail,
                )
            )
        elif layer.type == "coastline":
            resource = resolved.get(layer.id)
            status = resource.status if resource else "unavailable"
            detail = resource.reason if resource else None
            if resource is not None and resource.status == "available" and resource.path is not None:
                try:
                    lines = read_line_features(resource.path)
                    if layer.visible:
                        for piece in _visible_lines(lines, _bounds(config)):
                            x, y = _transform_cartopy(
                                projection, piece[:, 0], piece[:, 1]
                            )
                            axes.plot(
                                x,
                                y,
                                color=layer.color,
                                linewidth=layer.linewidth,
                                linestyle=layer.linestyle,
                                alpha=layer.alpha,
                                zorder=_zorder(layer, 20),
                                solid_capstyle="round",
                            )
                        coastline_drawn = True
                    else:
                        detail = "hidden"
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"coastline layer {layer.id!r} could not be read: {exc}")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id,
                    type=layer.type,
                    name=_layer_label(layer),
                    visible=layer.visible,
                    zorder=layer.zorder,
                    status=status,
                    detail=detail,
                )
            )
        elif layer.type in {"land", "ocean", "lake"}:
            resource = resolved.get(layer.id)
            status = resource.status if resource else "unavailable"
            detail = resource.reason if resource else None
            if resource is not None and resource.status == "available" and resource.path is not None:
                try:
                    geometries = read_area_features(resource.path)
                    if layer.visible:
                        drawn = _draw_area_geometries(
                            geometries,
                            projection=projection,
                            axes=axes,
                            color=layer.color,
                            alpha=float(layer.alpha),
                            zorder=_zorder(layer, {"ocean": 1.0, "land": 2.0, "lake": 3.0}[layer.type]),
                            bounds=_bounds(config),
                            edgecolor=layer.edgecolor if layer.type == "lake" else None,
                            linewidth=float(layer.linewidth) if layer.type == "lake" else 0.0,
                            linestyle=layer.linestyle if layer.type == "lake" else "solid",
                        )
                        if drawn:
                            basemap_drawn = True
                            detail = resource.reason
                        else:
                            detail = "no area feature intersects the mapped region"
                    else:
                        detail = "hidden"
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"{layer.type} layer {layer.id!r} could not be read: {exc}")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id, type=layer.type, name=_layer_label(layer),
                    visible=layer.visible, zorder=layer.zorder, status=status, detail=detail,
                )
            )
        elif layer.type == "boundary":
            resource = resolved.get(layer.id)
            status = resource.status if resource else "unavailable"
            detail = resource.reason if resource else None
            if resource is not None and resource.status == "available" and resource.path is not None:
                try:
                    lines = read_line_features(resource.path)
                    if layer.visible:
                        for piece in _visible_lines(lines, _bounds(config)):
                            x, y = _transform_cartopy(projection, piece[:, 0], piece[:, 1])
                            axes.plot(
                                x, y, color=layer.color, linewidth=layer.linewidth,
                                linestyle=layer.linestyle, alpha=layer.alpha,
                                zorder=_zorder(layer, 18), solid_capstyle="round",
                            )
                    else:
                        detail = "hidden"
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"boundary layer {layer.id!r} could not be read: {exc}")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id, type=layer.type, name=_layer_label(layer),
                    visible=layer.visible, zorder=layer.zorder, status=status, detail=detail,
                )
            )
        elif layer.type == "station":
            station_set = data.stations.get(layer.id)
            status = "available" if station_set is not None else "unavailable"
            detail = "loaded" if station_set is not None else "station layer was not loaded"
            if station_set is not None and layer.visible:
                longitude = align_longitudes_to_interval(
                    np.asarray([station.longitude for station in station_set.stations], dtype=float),
                    (float(config.map.region[0]), float(config.map.region[1])),
                )
                latitude = np.asarray(
                    [station.latitude for station in station_set.stations], dtype=float
                )
                x, y = _transform_cartopy(projection, longitude, latitude)
                axes.scatter(
                    x,
                    y,
                    s=float(layer.size) ** 2,
                    c=layer.color,
                    alpha=layer.alpha,
                    edgecolors=config.style.background,
                    linewidths=style.minor_tick_width,
                    zorder=_zorder(layer, 30),
                )
                if layer.show_labels:
                    for index, station in enumerate(station_set.stations):
                        if station.station:
                            axes.annotate(
                                station.station,
                                xy=(float(x[index]), float(y[index])),
                                xytext=(3, 3),
                                textcoords="offset points",
                                fontproperties=annotation_font,
                                color="#1e293b",
                                zorder=_zorder(layer, 30) + 0.1,
                            )
            if station_set is not None and not layer.visible:
                detail = "hidden; still available to reference-speed policy"
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id,
                    type=layer.type,
                    name=_layer_label(layer),
                    visible=layer.visible,
                    zorder=layer.zorder,
                    status=status,
                    detail=detail,
                )
            )
        elif layer.type == "fault":
            path = Path(layer.path)
            if not path.is_absolute():
                path = base_dir / path
            status = "available"
            detail = "loaded"
            if path.is_file():
                try:
                    lines = read_line_features(path, fmt=layer.format)
                    if layer.visible:
                        fault_zorder = _zorder(layer, 25)
                        for piece in _visible_lines(lines, _bounds(config)):
                            x, y = _transform_cartopy(projection, piece[:, 0], piece[:, 1])
                            if layer.halo:
                                # Optional thin white under-stroke; point units
                                # keep it proportional at every export DPI.
                                axes.plot(
                                    x,
                                    y,
                                    color="#ffffff",
                                    linewidth=float(layer.linewidth) + 0.6,
                                    linestyle=layer.linestyle,
                                    alpha=layer.alpha,
                                    zorder=fault_zorder - 0.01,
                                    solid_capstyle="round",
                                    solid_joinstyle="round",
                                )
                            axes.plot(
                                x,
                                y,
                                color=layer.color,
                                linewidth=layer.linewidth,
                                linestyle=layer.linestyle,
                                alpha=layer.alpha,
                                zorder=fault_zorder,
                                solid_capstyle="round",
                                solid_joinstyle="round",
                            )
                    else:
                        detail = "hidden"
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"fault layer {layer.id!r} could not be read: {exc}")
            else:
                status = "unavailable"
                detail = "local_file_missing"
                warnings.append(f"fault layer {layer.id!r}: local file is missing")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id,
                    type=layer.type,
                    name=_layer_label(layer),
                    visible=layer.visible,
                    zorder=layer.zorder,
                    status=status,
                    detail=detail,
                )
            )
        elif layer.type == "earthquake":
            path = Path(layer.path)
            if not path.is_absolute():
                path = base_dir / path
            status = "available"
            detail = "loaded"
            if path.is_file():
                try:
                    quakes = read_earthquakes(
                        path,
                        header=layer.header,
                        delimiter=layer.delimiter,
                        columns=layer.columns,
                        comment=layer.comment,
                        missing_values=layer.missing_values,
                    )
                    if layer.visible:
                        x, y = _transform_cartopy(
                            projection, quakes.longitude, quakes.latitude
                        )
                        magnitude = np.nan_to_num(quakes.magnitude, nan=0.0)
                        sizes = (float(layer.size) + np.clip(magnitude, 0.0, 9.0) * 3.0) ** 2
                        axes.scatter(
                            x,
                            y,
                            s=sizes,
                            facecolors="none",
                            edgecolors=layer.color,
                            alpha=layer.alpha,
                            linewidths=0.9,
                            zorder=_zorder(layer, 31),
                        )
                    else:
                        detail = "hidden"
                except (GeoError, OSError, ValueError) as exc:
                    status = "error"
                    detail = str(exc)
                    warnings.append(f"earthquake layer {layer.id!r} could not be read: {exc}")
            else:
                status = "unavailable"
                detail = "local_file_missing"
                warnings.append(f"earthquake layer {layer.id!r}: local file is missing")
            layer_infos.append(
                RenderedLayerInfo(
                    id=layer.id,
                    type=layer.type,
                    name=_layer_label(layer),
                    visible=layer.visible,
                    zorder=layer.zorder,
                    status=status,
                    detail=detail,
                )
            )
    if terrain_drawn and basemap_drawn:
        basemap = BasemapInfo(status="terrain_and_basemap", reason="local_files_or_bundled_or_validated_cache")
    elif terrain_drawn and coastline_drawn:
        basemap = BasemapInfo(status="terrain_and_coastline", reason="local_files_or_validated_cache")
    elif terrain_drawn:
        basemap = BasemapInfo(status="terrain", reason="local_files_or_validated_cache")
    elif basemap_drawn and coastline_drawn:
        basemap = BasemapInfo(status="basemap_and_coastline", reason="bundled_or_local_files_or_validated_cache")
    elif basemap_drawn:
        basemap = BasemapInfo(status="basemap", reason="bundled_or_local_files_or_validated_cache")
    elif coastline_drawn:
        basemap = BasemapInfo(status="coastline_only", reason="bundled_or_local_files_or_validated_cache")
    else:
        basemap = BasemapInfo(status="coordinate_frame_only", reason="no_local_resource")
    return layer_infos, basemap, terrain_drawn, coastline_drawn


@dataclass(slots=True)
class RenderedMap:
    png: bytes
    metadata: PreviewMetadata
    preparation: MapPreparation


def _draw_graticule(
    axes,
    config: ProjectConfig,
    bounds: MapBounds,
    projection: ProjectionInfo,
    longitude_values: tuple[float, ...],
    latitude_values: tuple[float, ...],
    grid_color: str,
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    style = PublicationStyle.from_settings(config.style)
    longitude_samples = np.linspace(bounds.west, bounds.east, 121)
    latitude_samples = np.linspace(bounds.south, bounds.north, 121)
    for longitude in longitude_values:
        x, y = _transform_cartopy(
            projection,
            np.full(latitude_samples.shape, longitude),
            latitude_samples,
        )
        valid = np.isfinite(x) & np.isfinite(y)
        if np.any(valid):
            axes.plot(
                x[valid],
                y[valid],
                color=grid_color,
                linewidth=style.grid_line_width,
                alpha=style.grid_alpha,
                zorder=0.5,
            )
    for latitude in latitude_values:
        x, y = _transform_cartopy(
            projection,
            longitude_samples,
            np.full(longitude_samples.shape, latitude),
        )
        valid = np.isfinite(x) & np.isfinite(y)
        if np.any(valid):
            axes.plot(
                x[valid],
                y[valid],
                color=grid_color,
                linewidth=style.grid_line_width,
                alpha=style.grid_alpha,
                zorder=0.5,
            )
    mid_latitude = (bounds.south + bounds.north) / 2.0
    mid_longitude = (bounds.west + bounds.east) / 2.0
    x_ticks: list[float] = []
    for value in longitude_values:
        try:
            x, _ = lonlat_to_projected_for(projection, value, mid_latitude)
        except ProjectionError:
            continue
        if projection.x_min <= x <= projection.x_max:
            x_ticks.append(x)
    y_ticks: list[float] = []
    for value in latitude_values:
        try:
            _, y = lonlat_to_projected_for(projection, mid_longitude, value)
        except ProjectionError:
            continue
        if projection.y_min <= y <= projection.y_max:
            y_ticks.append(y)
    return tuple(x_ticks), tuple(y_ticks)


def _draw_section_on_map(
    axes,
    config: ProjectConfig,
    model: SeismicModel,
    projection: ProjectionInfo,
    warnings: list[str],
) -> None:
    if config.section is None or config.view.type not in ("map", "split", "section"):
        return
    if model.level_axis != "depth":
        warnings.append("section is configured but the selected model has no depth axis")
        return
    longitude = np.asarray(model.dataset["longitude"].values, dtype=float)
    interval = (float(longitude.min()), float(longitude.max()))
    try:
        profile = geodesic_samples(
            config.section.start,
            config.section.end,
            samples=min(config.section.samples, 201),
            longitude_interval=interval,
        )
    except SectionError as exc:
        warnings.append(f"section line could not be drawn: {exc}")
        return
    x, y = _transform_cartopy(projection, profile.longitude, profile.latitude)
    style = PublicationStyle.from_settings(config.style)
    axes.plot(
        x,
        y,
        color="#111827",
        linewidth=style.section_line_width,
        linestyle=(0, (4, 2)),
        zorder=40,
    )
    axes.scatter(
        [x[0], x[-1]],
        [y[0], y[-1]],
        s=style.section_marker_size,
        c=["#111827", "#ffffff"],
        edgecolors="#111827",
        linewidths=style.major_tick_width,
        zorder=41,
    )


def build_model_map_figure(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
    preparation: MapPreparation | None = None,
) -> tuple[Figure, PreviewMetadata, MapPreparation]:
    """Build the single scientific map figure used by preview and export."""

    prep = preparation if preparation is not None else prepare_map_data(config, data, base_dir)
    prep = refresh_map_color_scale(prep, config, base_dir)
    bounds = _bounds(config)
    projection = _build_projection(config, bounds)
    scale = prep.color_scale
    has_colorbar = bool(
        config.colormap.show_colorbar
        and scale.info.vmin is not None
        and scale.info.vmax is not None
    )
    layout = _map_layout(config, projection, dpi=dpi, has_colorbar=has_colorbar)
    width_px = int(layout["width_px"])
    height_px = int(layout["height_px"])
    style = PublicationStyle.from_settings(config.style)
    try:
        family, font_path, substituted = _resolve_font(config.style.font_family)
    except Exception as exc:
        raise _fail("font_failed", str(exc)) from exc
    foreground, grid_color, spine_color = _contrast_colors(config.style.background)
    figure = Figure(
        figsize=(width_px / dpi, height_px / dpi),
        dpi=dpi,
        facecolor=config.style.background,
        edgecolor=config.style.background,
    )
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_axes(
        (
            layout["left"] / width_px,
            layout["bottom"] / height_px,
            layout["width"] / width_px,
            layout["height"] / height_px,
        ),
        facecolor=config.style.background,
    )
    axes.set_xlim(projection.x_min, projection.x_max)
    axes.set_ylim(projection.y_min, projection.y_max)
    axes.set_aspect("equal", adjustable="box", anchor="C")
    axes.set_autoscale_on(False)
    font_properties = style.axis_label_font(font_path)
    tick_properties = style.tick_font(font_path)
    title_properties = style.title_font(font_path)
    base_properties = FontProperties(fname=font_path, size=style.base_size)
    warnings: list[str] = list(prep.warnings)
    x_edges, y_edges = _projected_edges(prep, projection)
    mesh_lon, mesh_lat = np.meshgrid(prep.longitude_centers, prep.latitude_centers)

    lon_step = _nice_step(bounds.east - bounds.west, target_ticks=style.tick_target)
    lat_step = _nice_step(bounds.north - bounds.south, target_ticks=style.tick_target)
    lon_values = _tick_values(bounds.west, bounds.east, lon_step)
    lat_values = _tick_values(bounds.south, bounds.north, lat_step)
    lon_decimals = _step_decimals(lon_step)
    lat_decimals = _step_decimals(lat_step)
    x_ticks, y_ticks = _draw_graticule(
        axes,
        config,
        bounds,
        projection,
        lon_values,
        lat_values,
        grid_color,
    )
    axes.xaxis.set_major_locator(FixedLocator(list(x_ticks)))
    axes.yaxis.set_major_locator(FixedLocator(list(y_ticks)))
    axes.set_xticklabels(
        [_format_degree(value, lon_decimals, axis="lon") for value in lon_values][: len(x_ticks)]
    )
    axes.set_yticklabels(
        [_format_degree(value, lat_decimals, axis="lat") for value in lat_values][: len(y_ticks)]
    )
    for label in (*axes.get_xticklabels(), *axes.get_yticklabels()):
        label.set_fontproperties(tick_properties)
        label.set_color(foreground)
    axes.set_xlabel("Longitude", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    axes.set_ylabel("Latitude", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    apply_axis_presentation(axes, style, foreground=foreground, spine_color=spine_color)
    axes.set_axisbelow(False)

    mappable = None
    finite_values = np.isfinite(prep.values)
    if np.any(finite_values):
        vmin = scale.info.vmin
        vmax = scale.info.vmax
        assert vmin is not None and vmax is not None
        cmap = scale.colormap.with_extremes(bad=(0.0, 0.0, 0.0, 0.0))
        mappable = axes.pcolormesh(
            x_edges,
            y_edges,
            np.ma.masked_invalid(prep.values),
            shading="flat",
            cmap=cmap,
            norm=Normalize(vmin=vmin, vmax=vmax),
            zorder=10,
            antialiased=False,
            rasterized=True,
        )
    else:
        warnings.append("no finite model values to draw in the current view")
        axes.text(
            0.5,
            0.5,
            "No valid model samples in this view",
            transform=axes.transAxes,
            ha="center",
            va="center",
            fontproperties=base_properties,
            color=foreground,
            zorder=15,
            bbox={"facecolor": config.style.background, "edgecolor": "none", "alpha": 0.8},
        )

    layer_infos, basemap, _terrain_drawn, _coastline_drawn = _draw_resource_layers(
        config=config,
        prep=prep,
        projection=projection,
        axes=axes,
        data=data,
        base_dir=base_dir,
        x_edges=x_edges,
        y_edges=y_edges,
        mesh_lon=mesh_lon,
        mesh_lat=mesh_lat,
        warnings=warnings,
    )
    _draw_section_on_map(axes, config, prep.source_model, projection, warnings)

    if has_colorbar and mappable is not None:
        position = config.colormap.colorbar_position
        cax = figure.add_axes(
            (
                layout["colorbar_left"] / width_px,
                layout["colorbar_bottom"] / height_px,
                layout["colorbar_width"] / width_px,
                layout["colorbar_height"] / height_px,
            )
        )
        colorbar = figure.colorbar(
            mappable,
            cax=cax,
            orientation="vertical" if position in {"left", "right"} else "horizontal",
            extend=config.colormap.extend,
            ticks=list(config.colormap.ticks) if config.colormap.ticks is not None else None,
        )
        label = (
            config.colormap.colorbar_label
            if config.colormap.colorbar_label is not None
            else f"{prep.variable} ({prep.units})"
        )
        colorbar.set_label(
            label,
            fontproperties=style.colorbar_label_font(font_path),
            color=foreground,
            labelpad=style.colorbar_label_pad,
        )
        _colorbar_side_style(colorbar, position)
        colorbar.ax.tick_params(
            colors=foreground,
            width=style.major_tick_width,
            length=style.major_tick_length,
            pad=style.tick_label_pad,
        )
        colorbar.outline.set_edgecolor(spine_color)
        colorbar.outline.set_linewidth(style.colorbar_outline_width)
        for label_item in _colorbar_tick_labels(colorbar, position):
            label_item.set_fontproperties(style.colorbar_tick_font(font_path))
        _apply_colorbar_tick_label_format(colorbar, position)

    title = f"{prep.variable} ({prep.units})"
    if prep.level is not None and prep.level_axis is not None:
        level_unit = "km" if prep.level_axis == "depth" else "s"
        title += f" · {prep.level_axis} {prep.level:g} {level_unit}"
    axes.set_title(title, fontproperties=title_properties, color=foreground, pad=style.title_pad)

    canvas.draw()
    _thin_crowded_axis_labels(axes)
    renderer = canvas.get_renderer()
    window_bbox = axes.get_window_extent(renderer)
    actual_width, actual_height = canvas.get_width_height()
    if (actual_width, actual_height) != (width_px, height_px):
        raise _fail(
            "render_size_mismatch",
            f"canvas size {actual_width}x{actual_height} differs from requested "
            f"{width_px}x{height_px}",
        )
    metadata = PreviewMetadata(
        schema_version=1,
        image=ImageInfo(width_px=width_px, height_px=height_px, dpi=dpi),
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
        basemap=basemap,
        scientific=prep.map_data_info(),
        layers=layer_infos,
        warnings=list(dict.fromkeys(warnings)),
    )
    return figure, metadata, prep


def _thin_crowded_axis_labels(axes) -> None:
    """Hide only tick labels whose text boxes collide at a narrow figure width.

    This changes neither ticks/grid lines nor data; it prevents adjacent
    longitude labels from printing on top of each other at 8–9 cm widths.
    The first of each non-overlapping sequence is kept and later colliding
    labels are made invisible.  Geometry comes from the actual renderer, so
    the decision is independent of DPI and font metrics.
    """

    figure = axes.figure
    renderer = figure.canvas.get_renderer()
    for axis_name, labels in (
        ("x", axes.get_xticklabels()),
        ("y", axes.get_yticklabels()),
    ):
        candidates = []
        for label in labels:
            if not label.get_visible() or not label.get_text().strip():
                continue
            try:
                box = label.get_window_extent(renderer)
            except Exception:
                continue
            if axis_name == "x":
                low, high = (float(box.x0), float(box.x1))
            else:
                low, high = (float(box.y0), float(box.y1))
            candidates.append((label, low, high))
        candidates.sort(key=lambda item: (item[1], item[2]))
        last_high: float | None = None
        for label, low, high in candidates:
            if last_high is not None and low <= last_high + 4.0:
                label.set_visible(False)
            else:
                last_high = high


def _wrap_text_to_width(text: str, fontproperties, renderer, max_width: float) -> str:
    """Wrap one horizontal colorbar label to a rendered pixel width."""

    def width(value: str) -> float:
        return float(renderer.get_text_width_height_descent(value, fontproperties, False)[0])

    if "\n" in text or width(text) <= max_width:
        return text
    separator = text.find(" · ")
    if separator > 0:
        first = text[:separator] + " ·"
        second = text[separator + 3 :]
        if width(first) <= max_width and width(second) <= max_width:
            return first + "\n" + second
    words = text.split()
    if len(words) < 2:
        return text
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if width(candidate) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    lines.append(current)
    return "\n".join(lines)


def _wrap_crowded_horizontal_colorbar_labels(axes_list) -> bool:
    """Wrap adjacent horizontal split-band labels that would overlap.

    Only the drawn text changes (the configured/metadata label is unchanged).
    The available width comes from the rendered label extents and the distance
    between adjacent colorbar centres, so it follows the real font metrics.
    """

    if len(axes_list) < 2:
        return False
    figure = axes_list[0].figure
    renderer = figure.canvas.get_renderer()
    extents = [ax.xaxis.label.get_window_extent(renderer) for ax in axes_list]
    collides = any(
        min(first.x1, second.x1) - max(first.x0, second.x0) > 2.0
        for first, second in zip(extents, extents[1:], strict=False)
    )
    if not collides:
        return False
    centers = sorted(
        (ax.get_window_extent(renderer).x0 + ax.get_window_extent(renderer).x1) / 2.0
        for ax in axes_list
    )
    max_width = min(
        right - left for left, right in zip(centers, centers[1:], strict=False)
    ) - 0.10 * figure.dpi
    changed = False
    for ax in axes_list:
        label = ax.xaxis.label
        text = label.get_text()
        wrapped = _wrap_text_to_width(text, label.get_fontproperties(), renderer, max_width)
        if wrapped != text:
            label.set_text(wrapped)
            changed = True
    return changed


def _figure_png(canvas: FigureCanvasAgg, width_px: int, height_px: int) -> bytes:
    buffer = io.BytesIO()
    canvas.print_png(buffer)
    png = buffer.getvalue()
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 24:
        raise _fail("invalid_png", "Matplotlib did not return a valid PNG")
    header_width = int.from_bytes(png[16:20], "big")
    header_height = int.from_bytes(png[20:24], "big")
    if (header_width, header_height) != (width_px, height_px):
        raise _fail(
            "render_size_mismatch",
            f"PNG size {header_width}x{header_height} differs from canvas {width_px}x{height_px}",
        )
    return png


def render_model_map(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
    preparation: MapPreparation | None = None,
) -> RenderedMap:
    figure, metadata, prep = build_model_map_figure(
        config, data, base_dir, dpi=dpi, preparation=preparation
    )
    canvas = figure.canvas
    assert isinstance(canvas, FigureCanvasAgg)
    png = _figure_png(canvas, metadata.image.width_px, metadata.image.height_px)
    return RenderedMap(png=png, metadata=metadata, preparation=prep)


def _section_layout(
    config: ProjectConfig,
    *,
    dpi: int,
    total_km: float,
    depth_span: float,
    has_colorbar: bool,
    colorbar_position: str | None = None,
    split_colorbar_positions: tuple[str, ...] = (),
    min_colorbar_label_height_px: float = 0.0,
) -> dict[str, float]:
    width_px = int(round(config.layout.width_cm / 2.54 * dpi))
    style = PublicationStyle.from_settings(config.style)
    margins_in = {"left": 0.85, "right": 0.36, "top": 0.55, "bottom": 0.80}
    if has_colorbar and split_colorbar_positions:
        # Split-mode bands choose their own side; reserve room for every side
        # that has a visible bar. Extra vertical bars need room for their own
        # tick labels and rotated label before the next bar starts.
        counts = {
            side: split_colorbar_positions.count(side)
            for side in ("left", "right", "top", "bottom")
        }
        if counts["right"]:
            margins_in["right"] = 1.30 + (counts["right"] - 1) * (
                style.colorbar_width_cm / 2.54 + 0.55
            )
        if counts["left"]:
            margins_in["left"] = 1.55 + (counts["left"] - 1) * (
                style.colorbar_width_cm / 2.54 + 0.55
            )
        if counts["top"]:
            margins_in["top"] = 1.15
        if counts["bottom"]:
            margins_in["bottom"] = 1.55
    elif has_colorbar:
        position = colorbar_position or config.colormap.colorbar_position
        if position == "right":
            margins_in["right"] = 1.30
        elif position == "left":
            margins_in["left"] = 1.55
        elif position == "top":
            margins_in["top"] = 1.15
        elif position == "bottom":
            margins_in["bottom"] = 1.55
    margins = {name: int(round(inches * dpi)) for name, inches in margins_in.items()}
    axes_width = width_px - margins["left"] - margins["right"]
    if axes_width < 80:
        raise _fail("preview_too_small", "layout.width_cm is too small for section labels")
    aspect = config.section.aspect if config.section is not None else "auto"
    if isinstance(aspect, (int, float)):
        axes_height = axes_width * float(aspect)
    else:
        data_ratio = depth_span / total_km if total_km > 0 else 0.5
        axes_height = axes_width * max(0.15, min(4.0, data_ratio))
    if axes_height < 80:
        raise _fail("preview_too_small", "the section is too shallow to draw at this width")
    height_px = int(round(margins["top"] + axes_height + margins["bottom"]))
    if height_px > 6000:
        raise _fail("preview_too_large", "the section figure is too tall")
    top_margin = height_px - margins["bottom"] - axes_height
    if top_margin < 0:
        height_px = int(math.ceil(margins["top"] + axes_height + margins["bottom"]))
        top_margin = height_px - margins["bottom"] - axes_height
    # A rotated colorbar label is centred on the bar.  At 8–9 cm a dual-bar
    # section can otherwise squeeze the axes so short that a long label extends
    # past the figure's top edge.  Grow only the physical height (never the
    # physical width or any data) until the measured label fits with a small
    # safety margin.  TextPath uses the same resolved font and point size as
    # the actual colorbar label.
    if min_colorbar_label_height_px > axes_height + 2.0 * top_margin - 8.0:
        needed = min_colorbar_label_height_px - 2.0 * top_margin + 0.10 * dpi
        if needed > axes_height:
            axes_height = float(needed)
            height_px = int(math.ceil(margins["top"] + axes_height + margins["bottom"]))
            if height_px > 6000:
                raise _fail("preview_too_large", "the section figure is too tall")
            top_margin = height_px - margins["bottom"] - axes_height
    layout: dict[str, float] = {
        "width_px": float(width_px),
        "height_px": float(height_px),
        "left": float(margins["left"]),
        "bottom": float(margins["bottom"]),
        "width": float(axes_width),
        "height": float(axes_height),
        "top": float(top_margin),
    }
    if has_colorbar and not split_colorbar_positions:
        layout.update(
            _colorbar_layout(
                colorbar_position or config.colormap.colorbar_position,
                dpi=dpi,
                margins=margins,
                axes_width=axes_width,
                axes_height=axes_height,
                width_px=width_px,
                height_px=height_px,
                style=style,
            )
        )
    return layout


@dataclass(slots=True)
class _SectionPartition:
    mode: str
    upper_mask: np.ndarray
    lower_mask: np.ndarray
    unpartitioned_mask: np.ndarray
    boundary_depths_km: np.ndarray
    boundary_depth_km: float | None
    boundary_valid_samples: int
    boundary_missing_samples: int
    moho_model: str | None
    moho_variable: str | None
    moho_depth_datum: str | None
    warnings: list[str]


def _datum_key(value: str | None) -> str:
    return " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())


def _section_split_partition(
    config: ProjectConfig,
    data,
    profile,
    values: np.ndarray,
    transformed: SeismicModel,
) -> _SectionPartition:
    """Resolve the scientific upper/lower masks without changing sampled speeds."""

    split = config.section_color_scale
    depth_values = np.asarray(profile.depths_km, dtype=float)
    sample_count = len(profile.distance_km)
    depth_column = depth_values[:, None]
    warnings: list[str] = []

    if split.mode == "split_depth":
        boundary = split.boundary_depth
        if boundary is None or not math.isfinite(boundary):
            raise _fail("section_split_boundary_invalid", "section split boundary depth must be finite")
        low = float(np.nanmin(depth_values))
        high = float(np.nanmax(depth_values))
        if not (low < boundary < high):
            raise _fail(
                "section_split_boundary_out_of_range",
                f"section split boundary {boundary:g} km is outside the valid interior of the "
                f"section depth range {low:g}–{high:g} km",
            )
        boundary_depths = np.full(sample_count, float(boundary), dtype=float)
        upper = depth_column < boundary_depths[None, :]
        lower = depth_column >= boundary_depths[None, :]
        unpartitioned = np.isfinite(values) & ~(upper | lower)
        return _SectionPartition(
            mode="split_depth",
            upper_mask=upper,
            lower_mask=lower,
            unpartitioned_mask=unpartitioned,
            boundary_depths_km=boundary_depths,
            boundary_depth_km=float(boundary),
            boundary_valid_samples=sample_count,
            boundary_missing_samples=0,
            moho_model=None,
            moho_variable=None,
            moho_depth_datum=None,
            warnings=warnings,
        )

    if split.mode != "split_moho":
        raise _fail("section_color_scale_mode_invalid", f"unsupported section colour mode {split.mode!r}")
    assert split.moho_variable
    moho_model = data.models.get(split.moho_model) if split.moho_model is not None else None
    if moho_model is None:
        raise _fail(
            "section_moho_model_missing",
            f"section_color_scale.moho_model references unavailable model {split.moho_model!r}",
        )
    if moho_model.level_axis is not None:
        raise _fail(
            "section_moho_model_not_2d",
            "a Moho depth model must be a 2-D scalar surface (no depth or period axis); "
            f"model {moho_model.id!r} has a {moho_model.level_axis!r} axis",
        )
    if split.moho_variable not in moho_model.variable_names:
        raise _fail(
            "section_moho_variable_missing",
            f"model {moho_model.id!r} has no variable {split.moho_variable!r}; "
            f"available: {list(moho_model.variable_names)!r}",
        )
    velocity_datum = transformed.provenance.depth_datum
    moho_datum = moho_model.provenance.depth_datum
    if _datum_key(velocity_datum) in {"", "unspecified", "unknown"} or _datum_key(moho_datum) in {
        "",
        "unspecified",
        "unknown",
    }:
        raise _fail(
            "section_moho_depth_datum_required",
            "split_moho requires an explicit, matching depth_datum on both the velocity model "
            f"and the Moho model (got {velocity_datum!r} and {moho_datum!r})",
        )
    if _datum_key(velocity_datum) != _datum_key(moho_datum):
        raise _fail(
            "section_moho_depth_datum_mismatch",
            f"Moho depth datum {moho_datum!r} does not match velocity depth datum {velocity_datum!r}",
        )
    moho_settings = _find_model_settings(config, moho_model.id)
    moho_metadata = moho_model.variable_metadata(split.moho_variable)
    unit = moho_metadata.original_units or moho_metadata.units
    if not unit:
        raise _fail(
            "section_moho_units_missing",
            f"Moho variable {split.moho_variable!r} needs an explicit depth unit (for example km or m)",
        )
    try:
        sampled = sample_points(
            moho_model,
            split.moho_variable,
            profile.longitude,
            profile.latitude,
            method="linear",
        )
        moho_depths, _conversion = convert_depth(sampled, unit)
    except (SamplingError, UnitError, ValueError) as exc:
        raise _fail("section_moho_sample_failed", f"could not sample the Moho surface: {exc}") from exc
    moho_depths = np.asarray(moho_depths, dtype=float)
    if moho_depths.shape != (sample_count,):
        raise _fail(
            "section_moho_sample_failed",
            "Moho interpolation did not return one depth per section sample",
        )
    if moho_settings.depth_positive == "up":
        moho_depths = -moho_depths
    nonpositive = np.isfinite(moho_depths) & (moho_depths <= 0.0)
    if np.any(nonpositive):
        warnings.append(
            f"{int(nonpositive.sum())} non-positive Moho depths were treated as missing "
            "(Moho depths must be positive downward in km)"
        )
    valid_boundary = np.isfinite(moho_depths) & (moho_depths > 0.0)
    effective_boundary = np.where(valid_boundary, moho_depths, np.nan)
    upper = depth_column < effective_boundary[None, :]
    lower = depth_column >= effective_boundary[None, :]
    unpartitioned = np.isfinite(values) & ~(upper | lower)
    boundary_valid = int(valid_boundary.sum())
    boundary_missing = sample_count - boundary_valid
    if boundary_missing:
        warnings.append(
            f"Moho is missing at {boundary_missing}/{sample_count} section samples; "
            f"{int(unpartitioned.sum())} valid speed samples are unpartitioned (hatched) "
            "and excluded from both colour ranges"
        )
    return _SectionPartition(
        mode="split_moho",
        upper_mask=upper,
        lower_mask=lower,
        unpartitioned_mask=unpartitioned,
        boundary_depths_km=effective_boundary,
        boundary_depth_km=None,
        boundary_valid_samples=boundary_valid,
        boundary_missing_samples=boundary_missing,
        moho_model=moho_model.id,
        moho_variable=split.moho_variable,
        moho_depth_datum=moho_datum,
        warnings=warnings,
    )


def _section_band_scale(
    config: ProjectConfig,
    band,
    values: np.ndarray,
    mask: np.ndarray,
    *,
    mode: str,
    units: str,
    base_dir: Path,
):
    """Build one independent section band scale from only that band's valid samples."""

    try:
        colormap, colormap_info = resolve_colormap(
            band.name,
            reverse=band.reverse,
            cpt_path=band.cpt_path,
            cpt_id=band.cpt_id,
            base_dir=base_dir,
        )
    except ColormapError as exc:
        raise _fail(exc.code, exc.message) from exc
    region_values = np.where(mask, values, np.nan)
    band = band.model_copy(update={"scope": "current_slice"})
    band_config = config.model_copy(update={"colormap": band})
    scale = _color_scale(
        band_config,
        region_values,
        mode=mode,
        units=units,
        colormap=colormap,
        colormap_info=colormap_info,
        slice_values=region_values,
    )
    valid = int(np.isfinite(region_values).sum())
    total = int(mask.sum())
    info = scale.info.model_copy(
        update={"valid_values": valid, "missing_values": max(0, total - valid)}
    )
    return replace(scale, info=info), total


def _section_band_label(
    band,
    key: str,
    mode: str,
    variable: str,
    units: str,
    boundary_depth: float | None,
) -> str:
    if band.colorbar_label:
        return band.colorbar_label
    variable_unit = f"{variable} ({units})" if units else variable
    if mode == "split_moho":
        return f"{'Crust' if key == 'upper' else 'Mantle'} · {variable_unit}"
    comparison = "<" if key == "upper" else ">="
    zone = "Upper" if key == "upper" else "Lower"
    boundary = "" if boundary_depth is None else f" ({comparison}{boundary_depth:g} km)"
    return f"{zone}{boundary} · {variable_unit}"


def _split_section_colorbar_layouts(
    positions: list[str],
    *,
    dpi: int,
    margins: dict[str, float],
    axes_width: float,
    axes_height: float,
    style: PublicationStyle,
    width_px: float | None = None,
    height_px: float | None = None,
) -> list[dict[str, float]]:
    """Place visible split colorbars according to each band's position.

    Left/right bars are vertical and sit side by side along the axes so their
    rotated zone labels fit. Top/bottom bars are horizontal and share one
    centred row: together they use ``axes_width * colorbar_length_ratio``,
    separated by 0.55 in. Geometry is returned in the same order as
    ``positions``.
    """

    if not positions:
        return []
    bar_width = style.colorbar_width_cm / 2.54 * dpi
    gap = style.colorbar_gap_cm / 2.54 * dpi
    between = 0.55 * dpi
    total_height = axes_height * style.colorbar_length_ratio
    vertical_bottom = margins["bottom"] + (axes_height - total_height) / 2.0
    geometry: list[dict[str, float] | None] = [None] * len(positions)

    for side in ("left", "right", "top", "bottom"):
        indices = [index for index, value in enumerate(positions) if value == side]
        if not indices:
            continue
        if side in {"left", "right"}:
            for order, index in enumerate(indices):
                if side == "right":
                    left = (
                        margins["left"] + axes_width + gap + order * (bar_width + between)
                    )
                else:
                    left = (
                        margins["left"]
                        - 0.86 * dpi
                        - (len(indices) - 1) * (bar_width + between)
                        + order * (bar_width + between)
                    )
                geometry[index] = {
                    "colorbar_left": float(left),
                    "colorbar_width": float(bar_width),
                    "colorbar_bottom": float(vertical_bottom),
                    "colorbar_height": float(total_height),
                }
            continue
        available = axes_width * style.colorbar_length_ratio
        horizontal_width = (available - (len(indices) - 1) * between) / len(indices)
        if horizontal_width <= 0:
            raise _fail(
                "preview_too_small",
                "the layout has no room for side-by-side horizontal colorbars",
            )
        start = margins["left"] + (axes_width - available) / 2.0
        bottom = margins["bottom"] + axes_height + gap if side == "top" else 0.55 * dpi
        for order, index in enumerate(indices):
            geometry[index] = {
                "colorbar_left": float(start + order * (horizontal_width + between)),
                "colorbar_width": float(horizontal_width),
                "colorbar_bottom": float(bottom),
                "colorbar_height": float(bar_width),
            }

    placed = [item for item in geometry if item is not None]
    assert len(placed) == len(positions)
    if width_px is not None and height_px is not None:
        for item in placed:
            if (
                item["colorbar_left"] < 0
                or item["colorbar_bottom"] < 0
                or item["colorbar_left"] + item["colorbar_width"] > width_px
                or item["colorbar_bottom"] + item["colorbar_height"] > height_px
            ):
                raise _fail(
                    "preview_too_small",
                    "the layout has no room for the selected colorbar position",
                )
    return placed


def _draw_unpartitioned_section(
    axes,
    profile,
    partition: _SectionPartition,
    style: PublicationStyle,
    font_path: str,
) -> None:
    """Hatch valid speed samples where a missing Moho value gives no zone."""

    mask = partition.unpartitioned_mask
    if not np.any(mask):
        return
    # QuadMesh/pcolormesh does not draw hatch patterns (Matplotlib 3.11);
    # build actual hatched quads on the same nearest-cell edges instead.
    x_edges = _cell_edges(np.asarray(profile.distance_km, dtype=float))
    y_edges = _cell_edges(np.asarray(profile.depths_km, dtype=float))
    rows, columns = np.nonzero(mask)
    if rows.size:
        x0, x1 = x_edges[columns], x_edges[columns + 1]
        y0, y1 = y_edges[rows], y_edges[rows + 1]
        vertices = np.stack(
            (
                np.column_stack([x0, y0]),
                np.column_stack([x1, y0]),
                np.column_stack([x1, y1]),
                np.column_stack([x0, y1]),
            ),
            axis=1,
        )
        axes.add_collection(
            PolyCollection(
                vertices,
                facecolors="#d9dee4",
                edgecolors="#64748b",
                linewidths=0.0,
                hatch="////",
                alpha=0.78,
                zorder=11,
            )
        )
    legend = axes.legend(
        handles=[Patch(facecolor="#d9dee4", edgecolor="#64748b", hatch="////", label="No Moho partition")],
        loc="lower right",
        frameon=True,
        framealpha=0.88,
        borderpad=0.25,
        handlelength=1.2,
        handletextpad=0.4,
        prop=style.annotation_font(font_path),
    )
    legend.set_zorder(30)


@dataclass(slots=True)
class RenderedSection:
    png: bytes
    metadata: SectionPreviewMetadata
    profile: Any


def build_section_figure(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
) -> tuple[Figure, SectionPreviewMetadata]:
    if config.section is None:
        raise _fail("section_not_configured", "no [section] endpoints are configured")
    model, variable = _selected_model(config, data)
    assert model is not None and variable is not None
    if model.level_axis != "depth":
        raise _fail("section_requires_depth", "vertical sections require a depth model")
    model_settings = _find_model_settings(config, model.id)
    try:
        transformed, reference, mode, warnings = _model_for_mode(
            model, model_settings, variable, config, data, base_dir
        )
    except PreviewRenderError:
        raise
    metadata = transformed.variable_metadata(variable)
    try:
        profile = vertical_section(
            transformed,
            variable,
            config.section.start,
            config.section.end,
            depth_range=config.section.depth_range,
            samples=config.section.samples,
            method=config.interpolation.method,
        )
    except SectionError as exc:
        raise _fail("section_failed", str(exc)) from exc
    mask_result = _display_mask(config, transformed, variable, data)
    allowed = _target_mask(
        config,
        data,
        transformed,
        mask_result,
        profile.longitude[np.newaxis, :],
        profile.latitude[np.newaxis, :],
    )
    raw_values = np.asarray(profile.values, dtype=float)
    raw_valid_samples = int(np.isfinite(raw_values).sum())
    values = raw_values.copy()
    values[:, ~allowed[0]] = np.nan
    valid_samples = int(np.isfinite(values).sum())
    depth_span = float(profile.depths_km[-1] - profile.depths_km[0])

    split_mode = config.section_color_scale.mode
    split_partition: _SectionPartition | None = None
    split_details: dict[str, tuple] = {}
    split_warnings: list[str] = []
    split_colorbar_count = 0
    split_colorbar_positions: list[str] = []
    split_info: SectionColorScaleInfo | None = None
    scale = None
    if split_mode == "uniform":
        if config.colormap.scope == "model":
            range_values = _range_values(config, transformed, variable, mask_result)
        else:
            range_values = values
        try:
            colormap, colormap_info = resolve_colormap(
                config.colormap.name,
                reverse=config.colormap.reverse,
                cpt_path=config.colormap.cpt_path,
                cpt_id=config.colormap.cpt_id,
                base_dir=base_dir,
            )
        except ColormapError as exc:
            raise _fail(exc.code, exc.message) from exc
        scale = _color_scale(
            config,
            range_values,
            mode=mode,
            units=metadata.units,
            colormap=colormap,
            colormap_info=colormap_info,
            slice_values=values,
        )
    else:
        split_partition = _section_split_partition(
            config, data, profile, values, transformed
        )
        warnings.extend(split_partition.warnings)
        split_warnings.extend(split_partition.warnings)
        for key in ("upper", "lower"):
            band = getattr(config.section_color_scale, key)
            band_mask = (
                split_partition.upper_mask if key == "upper" else split_partition.lower_mask
            )
            band_scale, total = _section_band_scale(
                config,
                band,
                values,
                band_mask,
                mode=mode,
                units=metadata.units,
                base_dir=base_dir,
            )
            label = _section_band_label(
                band,
                key,
                split_mode,
                variable,
                metadata.units,
                split_partition.boundary_depth_km,
            )
            band_info = SectionBandScaleInfo(
                **band_scale.info.model_dump(),
                key=key,
                label=label,
                show_colorbar=band.show_colorbar,
                sample_count=total,
            )
            split_details[key] = (band, band_scale, label, band_info, band_mask)
            if band_info.valid_values == 0:
                message = f"{label}: no finite samples in this region; no valid auto range or colorbar"
                warnings.append(message)
                split_warnings.append(message)
        split_colorbar_positions = [
            band.colorbar_position
            for band, band_scale, _label, _info, _mask in split_details.values()
            if band.show_colorbar
            and band_scale.info.vmin is not None
            and band_scale.info.vmax is not None
        ]
        split_colorbar_count = len(split_colorbar_positions)

    if not np.any(np.isfinite(values)):
        warnings.append("the section has no finite values in the selected depth/model domain")

    if split_mode == "uniform":
        has_colorbar = bool(
            config.colormap.show_colorbar
            and scale is not None
            and scale.info.vmin is not None
            and scale.info.vmax is not None
        )
        layout = _section_layout(
            config,
            dpi=dpi,
            total_km=max(profile.total_km, 1e-9),
            depth_span=max(depth_span, 1e-9),
            has_colorbar=has_colorbar,
        )
    else:
        has_colorbar = split_colorbar_count > 0
        from matplotlib.textpath import TextPath

        _label_family, label_font_path, _label_substituted = _resolve_font(config.style.font_family)
        _section_style = PublicationStyle.from_settings(config.style)
        _labels = [
            label
            for band, band_scale, label, _info, _mask in split_details.values()
            if band.show_colorbar
            and band_scale.info.vmin is not None
            and band_scale.info.vmax is not None
            and band.colorbar_position in {"left", "right"}
        ]
        _label_height_px = max(
            (
                float(
                    TextPath(
                        (0.0, 0.0),
                        label,
                        prop=FontProperties(
                            fname=label_font_path, size=_section_style.colorbar_label_size
                        ),
                    ).get_extents().width
                )
                / 72.0
                * dpi
                for label in _labels
            ),
            default=0.0,
        )
        layout = _section_layout(
            config,
            dpi=dpi,
            total_km=max(profile.total_km, 1e-9),
            depth_span=max(depth_span, 1e-9),
            has_colorbar=has_colorbar,
            split_colorbar_positions=tuple(split_colorbar_positions),
            min_colorbar_label_height_px=_label_height_px,
        )
        assert split_partition is not None
        split_info = SectionColorScaleInfo(
            mode=split_mode,
            upper=split_details["upper"][3],
            lower=split_details["lower"][3],
            boundary_depth_km=split_partition.boundary_depth_km,
            boundary_depths_km=(
                [
                    float(value) if np.isfinite(value) else None
                    for value in split_partition.boundary_depths_km
                ]
                if split_mode == "split_moho"
                else None
            ),
            boundary_valid_samples=split_partition.boundary_valid_samples,
            boundary_missing_samples=split_partition.boundary_missing_samples,
            unpartitioned_samples=int(split_partition.unpartitioned_mask.sum()),
            moho_model=split_partition.moho_model,
            moho_variable=split_partition.moho_variable,
            moho_depth_datum=split_partition.moho_depth_datum,
            boundary_visible=config.section_color_scale.boundary_visible,
            boundary_color=config.section_color_scale.boundary_color,
            boundary_linewidth=config.section_color_scale.boundary_linewidth,
            boundary_linestyle=config.section_color_scale.boundary_linestyle,
            warnings=list(dict.fromkeys(split_warnings)),
        )

    width_px = int(layout["width_px"])
    height_px = int(layout["height_px"])
    style = PublicationStyle.from_settings(config.style)
    family, font_path, substituted = _resolve_font(config.style.font_family)
    foreground, grid_color, spine_color = _contrast_colors(config.style.background)
    figure = Figure(
        figsize=(width_px / dpi, height_px / dpi),
        dpi=dpi,
        facecolor=config.style.background,
        edgecolor=config.style.background,
    )
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_axes(
        (
            layout["left"] / width_px,
            layout["bottom"] / height_px,
            layout["width"] / width_px,
            layout["height"] / height_px,
        ),
        facecolor=config.style.background,
    )
    font_properties = style.axis_label_font(font_path)
    tick_properties = style.tick_font(font_path)
    base_properties = FontProperties(fname=font_path, size=style.base_size)
    axes.set_xlim(0.0, profile.total_km)
    axes.set_ylim(float(profile.depths_km[-1]), float(profile.depths_km[0]))
    axes.set_autoscale_on(False)

    mappable = None
    band_mappables: dict[str, Any] = {}
    horizontal_colorbar_axes: list[Any] = []
    if split_mode == "uniform":
        if np.any(np.isfinite(values)):
            assert scale is not None
            assert scale.info.vmin is not None and scale.info.vmax is not None
            mappable = axes.pcolormesh(
                profile.distance_km,
                profile.depths_km,
                np.ma.masked_invalid(values),
                shading="nearest",
                cmap=scale.colormap.with_extremes(bad=(0, 0, 0, 0)),
                norm=Normalize(scale.info.vmin, scale.info.vmax),
                zorder=10,
                antialiased=False,
                rasterized=True,
            )
        else:
            axes.text(
                0.5,
                0.5,
                "No valid section values",
                transform=axes.transAxes,
                ha="center",
                va="center",
                fontproperties=base_properties,
                color=foreground,
            )
    else:
        assert split_partition is not None
        for key in ("upper", "lower"):
            band, band_scale, _label, _info, band_mask = split_details[key]
            band_values = np.where(band_mask, values, np.nan)
            if not np.any(np.isfinite(band_values)):
                continue
            assert band_scale.info.vmin is not None and band_scale.info.vmax is not None
            band_mappables[key] = axes.pcolormesh(
                profile.distance_km,
                profile.depths_km,
                np.ma.masked_invalid(band_values),
                shading="nearest",
                cmap=band_scale.colormap.with_extremes(bad=(0, 0, 0, 0)),
                norm=Normalize(band_scale.info.vmin, band_scale.info.vmax),
                zorder=10,
                antialiased=False,
                rasterized=True,
            )
        if not np.any(np.isfinite(values)):
            axes.text(
                0.5,
                0.5,
                "No valid section values",
                transform=axes.transAxes,
                ha="center",
                va="center",
                fontproperties=base_properties,
                color=foreground,
            )
        elif not band_mappables:
            axes.text(
                0.5,
                0.5,
                "No partitionable section values",
                transform=axes.transAxes,
                ha="center",
                va="center",
                fontproperties=base_properties,
                color=foreground,
            )
        _draw_unpartitioned_section(axes, profile, split_partition, style, font_path)

    # Light horizontal guides make depth reading easier without obscuring data.
    for depth in profile.depths_km:
        axes.axhline(
            float(depth),
            color=grid_color,
            linewidth=style.grid_line_width,
            alpha=style.grid_alpha,
            zorder=1,
        )
    x_step = _nice_step(max(profile.total_km, 1e-9), target_ticks=style.tick_target)
    y_step = _nice_step(max(depth_span, 1e-9), target_ticks=style.tick_target)
    x_ticks = _tick_values(0.0, profile.total_km, x_step)
    y_ticks = _tick_values(float(profile.depths_km[0]), float(profile.depths_km[-1]), y_step)
    axes.set_xticks(list(x_ticks))
    axes.set_yticks(list(y_ticks))
    axes.set_xticklabels([f"{value:g}" for value in x_ticks])
    axes.set_yticklabels([f"{value:g}" for value in y_ticks])
    for label in (*axes.get_xticklabels(), *axes.get_yticklabels()):
        label.set_fontproperties(tick_properties)
        label.set_color(foreground)
    axes.set_xlabel("Distance (km)", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    axes.set_ylabel("Depth (km)", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    apply_axis_presentation(axes, style, foreground=foreground, spine_color=spine_color)

    if split_partition is not None and config.section_color_scale.boundary_visible:
        line_style = config.section_color_scale.boundary_linestyle
        line_width = config.section_color_scale.boundary_linewidth
        line_color = config.section_color_scale.boundary_color
        if split_mode == "split_depth":
            axes.axhline(
                float(split_partition.boundary_depths_km[0]),
                color=line_color,
                linewidth=line_width,
                linestyle=line_style,
                zorder=25,
            )
        else:
            axes.plot(
                profile.distance_km,
                split_partition.boundary_depths_km,
                color=line_color,
                linewidth=line_width,
                linestyle=line_style,
                zorder=25,
            )

    def style_colorbar(colorbar, label: str, position: str) -> None:
        colorbar.set_label(
            label,
            fontproperties=style.colorbar_label_font(font_path),
            color=foreground,
            labelpad=style.colorbar_label_pad,
        )
        _colorbar_side_style(colorbar, position)
        colorbar.ax.tick_params(
            colors=foreground,
            width=style.major_tick_width,
            length=style.major_tick_length,
            pad=style.tick_label_pad,
        )
        colorbar.outline.set_edgecolor(spine_color)
        colorbar.outline.set_linewidth(style.colorbar_outline_width)
        for label_item in _colorbar_tick_labels(colorbar, position):
            label_item.set_fontproperties(style.colorbar_tick_font(font_path))
        _apply_colorbar_tick_label_format(colorbar, position)

    if split_mode == "uniform":
        if has_colorbar and mappable is not None:
            assert scale is not None
            position = config.colormap.colorbar_position
            cax = figure.add_axes(
                (
                    layout["colorbar_left"] / width_px,
                    layout["colorbar_bottom"] / height_px,
                    layout["colorbar_width"] / width_px,
                    layout["colorbar_height"] / height_px,
                )
            )
            colorbar = figure.colorbar(
                mappable,
                cax=cax,
                orientation="vertical" if position in {"left", "right"} else "horizontal",
                extend=config.colormap.extend,
                ticks=list(config.colormap.ticks) if config.colormap.ticks is not None else None,
            )
            label = (
                config.colormap.colorbar_label
                if config.colormap.colorbar_label is not None
                else f"{variable} ({metadata.units})"
            )
            style_colorbar(colorbar, label, position)
    elif split_colorbar_count:
        assert split_partition is not None
        visible_keys = [
            key
            for key in ("upper", "lower")
            if split_details[key][0].show_colorbar
            and split_details[key][1].info.vmin is not None
            and key in band_mappables
        ]
        visible_positions = [
            split_details[key][0].colorbar_position for key in visible_keys
        ]
        geometries = _split_section_colorbar_layouts(
            visible_positions,
            dpi=dpi,
            margins={"left": float(layout["left"]), "bottom": float(layout["bottom"])},
            axes_width=float(layout["width"]),
            axes_height=float(layout["height"]),
            style=style,
            width_px=float(layout["width_px"]),
            height_px=float(layout["height_px"]),
        )
        for key, position, geometry in zip(
            visible_keys, visible_positions, geometries, strict=True
        ):
            band, band_scale, label, _band_info, _mask = split_details[key]
            cax = figure.add_axes(
                (
                    geometry["colorbar_left"] / width_px,
                    geometry["colorbar_bottom"] / height_px,
                    geometry["colorbar_width"] / width_px,
                    geometry["colorbar_height"] / height_px,
                )
            )
            colorbar = figure.colorbar(
                band_mappables[key],
                cax=cax,
                orientation=("vertical" if position in {"left", "right"} else "horizontal"),
                extend=band.extend,
                ticks=list(band.ticks) if band.ticks is not None else None,
            )
            style_colorbar(colorbar, label, position)
            if position in {"top", "bottom"}:
                horizontal_colorbar_axes.append(cax)

    axes.set_title(
        f"{variable} ({metadata.units}) · A–A′",
        fontproperties=style.title_font(font_path),
        color=foreground,
        pad=style.title_pad,
    )
    canvas.draw()
    _thin_crowded_axis_labels(axes)
    if horizontal_colorbar_axes and _wrap_crowded_horizontal_colorbar_labels(
        horizontal_colorbar_axes
    ):
        canvas.draw()
        _thin_crowded_axis_labels(axes)
    renderer = canvas.get_renderer()
    window_bbox = axes.get_window_extent(renderer)
    actual_width, actual_height = canvas.get_width_height()
    if (actual_width, actual_height) != (width_px, height_px):
        raise _fail("render_size_mismatch", "section canvas size differs from its metadata")
    final_warnings = list(dict.fromkeys(warnings))
    metadata_out = SectionPreviewMetadata(
        schema_version=1,
        image=ImageInfo(width_px=width_px, height_px=height_px, dpi=dpi),
        axes_bbox_px=AxesBBoxPx(
            left=float(window_bbox.x0),
            top=float(height_px - window_bbox.y1),
            right=float(window_bbox.x1),
            bottom=float(height_px - window_bbox.y0),
        ),
        section=SectionInfo(
            model_id=transformed.id,
            variable=variable,
            units=metadata.units,
            representation=metadata.representation,
            mode=mode,
            start=profile.start,
            end=profile.end,
            total_km=profile.total_km,
            depths_km=[float(value) for value in profile.depths_km],
            depth_range=config.section.depth_range,
            samples=len(profile.distance_km),
            distance_km=[float(value) for value in profile.distance_km],
            reference=reference_info(reference),
            mask_method_requested=mask_result.method_requested,
            mask_method_used=mask_result.method_used,
            mask_reason=mask_result.reason,
            mask_station_layer=mask_result.station_layer,
            raw_valid_samples=raw_valid_samples,
            valid_samples=valid_samples,
            masked_samples=raw_valid_samples - valid_samples,
            warnings=final_warnings,
        ),
        color_scale=scale.info if scale is not None else None,
        section_color_scale=split_info,
        font=FontInfo(requested=config.style.font_family, resolved=family, substituted=substituted),
        warnings=final_warnings,
    )
    return figure, metadata_out

def render_section_view(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
) -> RenderedSection:
    figure, metadata = build_section_figure(config, data, base_dir, dpi=dpi)
    canvas = figure.canvas
    assert isinstance(canvas, FigureCanvasAgg)
    png = _figure_png(canvas, metadata.image.width_px, metadata.image.height_px)
    return RenderedSection(png=png, metadata=metadata, profile=None)


@dataclass(slots=True)
class RenderedCoordinateMap:
    png: bytes
    metadata: PreviewMetadata


def build_coordinate_map_figure(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
) -> tuple[Figure, PreviewMetadata]:
    """Build a map with graticule and any available geographic layers, no model values."""

    bounds = _bounds(config)
    projection = _build_projection(config, bounds)
    layout = _map_layout(config, projection, dpi=dpi, has_colorbar=False)
    width_px = int(layout["width_px"])
    height_px = int(layout["height_px"])
    style = PublicationStyle.from_settings(config.style)
    family, font_path, substituted = _resolve_font(config.style.font_family)
    foreground, grid_color, spine_color = _contrast_colors(config.style.background)
    figure = Figure(
        figsize=(width_px / dpi, height_px / dpi),
        dpi=dpi,
        facecolor=config.style.background,
        edgecolor=config.style.background,
    )
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_axes(
        (
            layout["left"] / width_px,
            layout["bottom"] / height_px,
            layout["width"] / width_px,
            layout["height"] / height_px,
        ),
        facecolor=config.style.background,
    )
    axes.set_xlim(projection.x_min, projection.x_max)
    axes.set_ylim(projection.y_min, projection.y_max)
    axes.set_aspect("equal", adjustable="box", anchor="C")
    axes.set_autoscale_on(False)
    font_properties = style.axis_label_font(font_path)
    tick_properties = style.tick_font(font_path)
    lon_step = _nice_step(bounds.east - bounds.west, target_ticks=style.tick_target)
    lat_step = _nice_step(bounds.north - bounds.south, target_ticks=style.tick_target)
    lon_values = _tick_values(bounds.west, bounds.east, lon_step)
    lat_values = _tick_values(bounds.south, bounds.north, lat_step)
    lon_decimals = _step_decimals(lon_step)
    lat_decimals = _step_decimals(lat_step)
    x_ticks, y_ticks = _draw_graticule(
        axes, config, bounds, projection, lon_values, lat_values, grid_color
    )
    axes.xaxis.set_major_locator(FixedLocator(list(x_ticks)))
    axes.yaxis.set_major_locator(FixedLocator(list(y_ticks)))
    axes.set_xticklabels(
        [_format_degree(value, lon_decimals, axis="lon") for value in lon_values][: len(x_ticks)]
    )
    axes.set_yticklabels(
        [_format_degree(value, lat_decimals, axis="lat") for value in lat_values][: len(y_ticks)]
    )
    for label in (*axes.get_xticklabels(), *axes.get_yticklabels()):
        label.set_fontproperties(tick_properties)
        label.set_color(foreground)
    axes.set_xlabel("Longitude", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    axes.set_ylabel("Latitude", fontproperties=font_properties, color=foreground, labelpad=style.axis_label_pad)
    apply_axis_presentation(axes, style, foreground=foreground, spine_color=spine_color)
    lon_centers, lat_centers, lon_edges, lat_edges = _target_axes(config, bounds)
    mesh_lon, mesh_lat = np.meshgrid(lon_centers, lat_centers)
    x_edges, y_edges = _transform_cartopy(
        projection, *np.meshgrid(lon_edges, lat_edges)
    )
    warnings: list[str] = []
    layer_infos, basemap, _t, _c = _draw_resource_layers(
        config=config,
        prep=None,  # type: ignore[arg-type]
        projection=projection,
        axes=axes,
        data=data,
        base_dir=base_dir,
        x_edges=np.asarray(x_edges, dtype=float),
        y_edges=np.asarray(y_edges, dtype=float),
        mesh_lon=mesh_lon,
        mesh_lat=mesh_lat,
        warnings=warnings,
    )
    canvas.draw()
    window_bbox = axes.get_window_extent(canvas.get_renderer())
    metadata = PreviewMetadata(
        schema_version=1,
        image=ImageInfo(width_px=width_px, height_px=height_px, dpi=dpi),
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
        basemap=basemap,
        layers=layer_infos,
        warnings=list(dict.fromkeys(warnings)),
    )
    return figure, metadata


def render_coordinate_map(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    dpi: int = PREVIEW_DPI,
) -> RenderedCoordinateMap:
    figure, metadata = build_coordinate_map_figure(config, data, base_dir, dpi=dpi)
    canvas = figure.canvas
    assert isinstance(canvas, FigureCanvasAgg)
    png = _figure_png(canvas, metadata.image.width_px, metadata.image.height_px)
    return RenderedCoordinateMap(png=png, metadata=metadata)


def render_export_bytes(
    config: ProjectConfig,
    data,
    base_dir: Path,
    *,
    target: str = "map",
    fmt: str | None = None,
    dpi: int | None = None,
    preparation: MapPreparation | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Render one export with the same figure-building path as the preview."""

    format_name = (fmt or config.export.format).lower()
    if format_name not in {"png", "pdf", "svg"}:
        raise _fail("unsupported_export_format", f"export format {format_name!r} is not supported")
    export_dpi = int(dpi or config.export.dpi)
    if target == "section":
        figure, metadata = build_section_figure(config, data, base_dir, dpi=export_dpi)
    elif target == "map":
        if config.view.model is None:
            figure, metadata = build_coordinate_map_figure(config, data, base_dir, dpi=export_dpi)
        else:
            figure, metadata, _prep = build_model_map_figure(
                config, data, base_dir, dpi=export_dpi, preparation=preparation
            )
    else:
        raise _fail("unsupported_export_target", f"export target {target!r} is not map/section")
    buffer = io.BytesIO()
    try:
        # Keep publication exports editable and font-faithful without changing
        # Matplotlib's process-global defaults for interactive preview calls.
        with rc_context(
            {
                "pdf.fonttype": 42,
                "ps.fonttype": 42,
                "svg.fonttype": "none",
                # SVG keeps editable <text>; make its declared family the
                # publication fallback list instead of Matplotlib's generic
                # DejaVu default.
                "font.family": "sans-serif",
                "font.sans-serif": [
                    config.style.font_family,
                    *PUBLICATION_FONT_CHAIN,
                ],
            }
        ):
            figure.savefig(
                buffer,
                format=format_name,
                dpi=export_dpi,
                facecolor=config.style.background,
                edgecolor="none",
            )
    except Exception as exc:
        raise _fail("export_failed", f"could not write {format_name.upper()}: {exc}") from exc
    data_bytes = buffer.getvalue()
    if not data_bytes:
        raise _fail("export_failed", "the exporter returned an empty file")
    return data_bytes, {
        "format": format_name,
        "dpi": export_dpi,
        "target": target,
        "image_metadata": metadata.model_dump(mode="json"),
    }


def _is_native_node(prep: MapPreparation, longitude: float, latitude: float) -> bool:
    if prep.method != "linear" or prep.level_interpolated:
        return prep.method != "linear"
    if prep.model.topology.is_grid:
        lon_nodes = np.asarray(prep.model.dataset["longitude"].values, dtype=float)
        lat_nodes = np.asarray(prep.model.dataset["latitude"].values, dtype=float)
        if not (
            np.any(np.isclose(lon_nodes, longitude, rtol=0.0, atol=1e-10))
            and np.any(np.isclose(lat_nodes, latitude, rtol=0.0, atol=1e-10))
        ):
            return False
        return True
    if prep.model.topology.is_scattered:
        point_lon = np.asarray(prep.model.dataset["longitude"].values, dtype=float)
        point_lat = np.asarray(prep.model.dataset["latitude"].values, dtype=float)
        return bool(
            np.any(
                np.isclose(point_lon, longitude, rtol=0.0, atol=1e-10)
                & np.isclose(point_lat, latitude, rtol=0.0, atol=1e-10)
            )
        )
    return False


def evaluate_map_values(
    prep: MapPreparation,
    config: ProjectConfig,
    data,
    longitudes: np.ndarray,
    latitudes: np.ndarray,
) -> tuple[np.ndarray, list[str], list[str | None]]:
    """Evaluate model values at query points using the same preparation as the map."""

    longitude_array = np.asarray(longitudes, dtype=float)
    latitude_array = np.asarray(latitudes, dtype=float)
    shape = longitude_array.shape
    if longitude_array.size == 0:
        return np.empty(shape, dtype=float), [], []
    flat_lon = longitude_array.ravel()
    flat_lat = latitude_array.ravel()
    try:
        sampled = sample_points(
            prep.model,
            prep.variable,
            flat_lon,
            flat_lat,
            levels=prep.level if prep.level is not None else None,
            method=prep.method,
        )
    except SamplingError:
        sampled = np.full(flat_lon.shape, np.nan, dtype=float)
    try:
        allowed = _target_mask(
            config, data, prep.model, prep.mask_result, flat_lon, flat_lat
        )
    except PreviewRenderError:
        allowed = np.zeros(flat_lon.shape, dtype=bool)
    values = np.asarray(sampled, dtype=float).copy()
    values[~allowed] = np.nan
    statuses: list[str] = []
    sources: list[str | None] = []
    for lon_value, lat_value, value in zip(flat_lon, flat_lat, values, strict=True):
        if not np.isfinite(value):
            statuses.append("unavailable")
            sources.append(None)
        else:
            statuses.append("ok")
            sources.append(
                "node"
                if prep.method in {"nearest", "none"} or _is_native_node(prep, float(lon_value), float(lat_value))
                else "interpolated"
            )
    return values.reshape(shape), statuses, sources
