from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from PIL import Image
from shapely import intersects_xy
from tests.helpers import make_grid_model, make_station_set

from seiscanvas.geo.readers import read_terrain  # noqa: F401
from seiscanvas.io.registry import ProjectData
from seiscanvas.project.config import default_project_config
from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.colormaps import resolve_colormap
from seiscanvas.render.engine import (
    _color_scale,
    _format_colorbar_tick_value,
    _format_colorbar_tick_values,
    _terrain_rgba,
    build_model_map_figure,
    build_section_figure,
    prepare_map_data,
    render_export_bytes,
    render_model_map,
    render_section_view,
)
from seiscanvas.render.geometry import lonlat_to_pixel
from seiscanvas.render.models import MapBounds
from seiscanvas.render.projection import (
    lonlat_to_projected_for,
    project_lonlat,
    projection_info,
    unproject_lonlat,
)


def _config(
    *,
    depth: float | None = None,
    mode: str | None = "absolute",
    region=(0.0, 10.0, 0.0, 10.0),
    reference: dict | None = None,
    colormap: dict | None = None,
    layers: list | None = None,
    section: dict | None = None,
    projection: str = "mercator",
    extra_top: dict | None = None,
) -> ProjectConfig:
    model = {
        "id": "synthetic",
        "name": "Synthetic",
        "path": "unused.dat",
        "format": "table",
        "columns": ["longitude", "latitude", "vs"],
        "units": {"vs": "km/s"},
        "representation": "absolute",
        "topology": "grid",
    }
    view = {"type": "map", "model": "synthetic", "parameter": "vs"}
    if depth is not None:
        view["depth"] = depth
    if mode is not None:
        view["mode"] = mode
    if reference is not None:
        model["reference"] = reference
    data = {
        "version": 1,
        "map": {"region": list(region), "projection": projection},
        "models": [model],
        "view": view,
        "colormap": {"name": "RdBu", **(colormap or {})},
        "layout": {"width_cm": 18.0},
        "layers": layers if layers is not None else [],
    }
    if section is not None:
        data["section"] = section
    if extra_top:
        data.update(extra_top)
    return ProjectConfig.model_validate(data)


def _data_2d(values=None, mask=None) -> ProjectData:
    lon = np.arange(0.0, 11.0)
    lat = np.arange(0.0, 11.0)
    if values is None:
        values = 2.0 + 0.3 * lon[np.newaxis, :] + 0.7 * lat[:, np.newaxis]
    model = make_grid_model(lon, lat, np.asarray(values), valid_mask=mask)
    return ProjectData(models={"synthetic": model}, stations={})


def _data_3d() -> tuple[ProjectData, Path]:
    lon = np.arange(0.0, 11.0)
    lat = np.arange(0.0, 11.0)
    depth = np.array([0.0, 10.0, 20.0])
    values = (
        2.0
        + 0.3 * lon[np.newaxis, np.newaxis, :]
        + 0.7 * lat[np.newaxis, :, np.newaxis]
        + 0.05 * depth[:, np.newaxis, np.newaxis]
    )
    model = make_grid_model(lon, lat, values, depths=depth)
    return ProjectData(models={"synthetic": model}, stations={}), Path("unused.dat")


def test_prepare_2d_linear_map_matches_analytic_field_and_scale() -> None:
    data = _data_2d()
    prep = prepare_map_data(_config(depth=None, mode="absolute"), data)
    lon, lat = np.meshgrid(prep.longitude_centers, prep.latitude_centers)
    expected = 2.0 + 0.3 * lon + 0.7 * lat
    np.testing.assert_allclose(prep.values, expected, atol=1e-12)
    assert prep.level_axis is None and prep.level is None
    assert prep.mask_result.method_used == "full"
    assert prep.color_scale.info.vmin == pytest.approx(float(np.nanmin(prep.values)))
    assert prep.color_scale.info.vmax == pytest.approx(float(np.nanmax(prep.values)))
    assert prep.color_scale.info.symmetric is False
    assert prep.values.shape == (240, 240)


def test_3d_level_selection_reports_native_vs_interpolated() -> None:
    data, _ = _data_3d()
    native = prepare_map_data(_config(depth=10.0, mode="absolute"), data)
    assert native.level == 10.0 and native.level_axis == "depth"
    assert native.level_interpolated is False
    interpolated = prepare_map_data(_config(depth=15.0, mode="absolute"), data)
    assert interpolated.level == 15.0
    assert interpolated.level_interpolated is True
    lon, lat = np.meshgrid(interpolated.longitude_centers, interpolated.latitude_centers)
    expected = 2.0 + 0.3 * lon + 0.7 * lat + 0.05 * 15.0
    np.testing.assert_allclose(interpolated.values, expected, atol=1e-12)
    automatic = prepare_map_data(_config(depth=None, mode="absolute"), data)
    assert automatic.level == 0.0 and automatic.requested_level is None


def test_map_figure_metadata_png_and_same_pixels_for_png_export() -> None:
    data, _ = _data_3d()
    config = _config(depth=10.0, mode="absolute")
    rendered = render_model_map(config, data, Path.cwd())
    assert rendered.png.startswith(b"\x89PNG\r\n\x1a\n")
    assert rendered.metadata.scientific is not None
    scientific = rendered.metadata.scientific
    assert scientific.model_id == "synthetic"
    assert scientific.variable == "vs"
    assert scientific.level == 10.0
    assert scientific.mask_method_used == "full"
    assert scientific.color_scale is not None
    assert scientific.color_scale.valid_values > 0
    assert rendered.metadata.basemap.status == "coordinate_frame_only"
    assert rendered.metadata.image.width_px == 1063
    bbox = rendered.metadata.axes_bbox_px
    assert 0 < bbox.left < bbox.right < rendered.metadata.image.width_px
    assert 0 < bbox.top < bbox.bottom < rendered.metadata.image.height_px
    with Image.open(io.BytesIO(rendered.png)) as image:
        assert image.size == (
            rendered.metadata.image.width_px,
            rendered.metadata.image.height_px,
        )
    export_bytes, export_meta = render_export_bytes(config, data, Path.cwd(), fmt="png", dpi=150)
    with Image.open(io.BytesIO(rendered.png)) as a, Image.open(io.BytesIO(export_bytes)) as b:
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    assert export_meta["image_metadata"] == rendered.metadata.model_dump(mode="json")
    for fmt, magic in (("pdf", b"%PDF-"), ("svg", b"<?xml")):
        payload, metadata = render_export_bytes(config, data, Path.cwd(), fmt=fmt, dpi=150)
        assert payload.startswith(magic)
        assert len(payload) > 5000
        assert metadata["format"] == fmt


def test_color_scale_modes_are_fixed_percentile_symmetric_and_constant_safe() -> None:
    cmap, colormap_info = resolve_colormap("RdBu")
    base = _config(depth=None, mode="relative")
    values = np.array([-5.0, 0.0, 5.0, np.nan])
    scale = _color_scale(
        base,
        values,
        mode="relative",
        units="%",
        colormap=cmap,
        colormap_info=colormap_info,
        slice_values=values,
    )
    assert scale.info.vmin == -5.0 and scale.info.vmax == 5.0
    assert scale.info.symmetric is True
    assert scale.info.valid_values == 3 and scale.info.missing_values == 1
    fixed = _config(
        depth=None,
        mode="relative",
        colormap={"range_mode": "fixed", "range": [-2.0, 2.0], "symmetric": True},
    )
    fixed_scale = _color_scale(
        fixed, values, mode="relative", units="%", colormap=cmap,
        colormap_info=colormap_info, slice_values=values,
    )
    assert fixed_scale.info.vmin == -2.0 and fixed_scale.info.vmax == 2.0
    assert fixed_scale.info.clamped_low == 1 and fixed_scale.info.clamped_high == 1
    percentile = _config(
        depth=None, mode="relative", colormap={"range_mode": "percentile", "symmetric": False, "percentile": [0, 50]}
    )
    pscale = _color_scale(
        percentile, values, mode="relative", units="%", colormap=cmap,
        colormap_info=colormap_info, slice_values=values,
    )
    assert pscale.info.vmin == pytest.approx(-5.0)
    assert pscale.info.vmax == pytest.approx(0.0)
    constant = np.array([7.0, 7.0, np.nan])
    constant_config = _config(depth=None, mode="absolute")
    cscale = _color_scale(
        constant_config, constant, mode="absolute", units="%", colormap=cmap,
        colormap_info=colormap_info, slice_values=constant,
    )
    assert cscale.info.vmin is not None and cscale.info.vmax is not None
    assert cscale.info.vmin < 7.0 < cscale.info.vmax


def test_relative_mode_computes_vref_and_centres_auto_scale_at_zero() -> None:
    data = _data_2d()
    config = _config(
        depth=None,
        mode="relative",
        reference={"method": "horizontal_mean", "region": "model", "weighting": "arithmetic"},
    )
    prep = prepare_map_data(config, data)
    assert prep.mode == "relative" and prep.units == "%" and prep.representation == "relative"
    assert prep.reference is not None
    vref = prep.reference.values[0]
    assert vref == pytest.approx(float(np.mean(data.models["synthetic"].dataset["vs"].values)))
    lon, lat = np.meshgrid(prep.longitude_centers, prep.latitude_centers)
    expected = (2.0 + 0.3 * lon + 0.7 * lat - vref) / vref * 100.0
    np.testing.assert_allclose(prep.values, expected, atol=1e-10)
    assert prep.color_scale.info.symmetric is True
    assert prep.color_scale.info.vmin == pytest.approx(-prep.color_scale.info.vmax)
    assert prep.color_scale.info.vmin < 0 < prep.color_scale.info.vmax


def test_valid_mask_hole_and_station_hull_mask_make_target_cells_transparent() -> None:
    lon = np.arange(0.0, 11.0)
    lat = np.arange(0.0, 11.0)
    values = 2.0 + 0.3 * lon[np.newaxis, :] + 0.7 * lat[:, np.newaxis]
    mask = np.ones(values.shape, dtype=bool)
    mask[5, 5] = False
    data = _data_2d(values, mask)
    prep = prepare_map_data(_config(depth=None, mode="absolute"), data)
    assert prep.mask_result.method_used == "valid_mask"
    assert prep.values.shape[0] == prep.values.shape[1]
    missing = ~np.isfinite(prep.values)
    assert np.any(missing)
    # The hole must stay transparent; it is not filled by an average of neighbours.
    assert not np.isfinite(prep.values[int(np.argmin(np.abs(prep.latitude_centers - 5.0))), int(np.argmin(np.abs(prep.longitude_centers - 5.0)))])

    stations = make_station_set([(2, 2), (8, 2), (8, 8), (2, 8)])
    data_with_stations = ProjectData(models=data.models, stations={"stations": stations})
    config = _config(
        depth=None,
        mode="absolute",
        layers=[{"id": "stations", "type": "station", "path": "unused.csv"}],
        extra_top={"mask": {"method": "station_hull", "stations": "stations"}},
    )
    hull = _station_hull()
    prep = prepare_map_data(config, data_with_stations)
    assert prep.mask_result.method_used == "station_hull"
    mesh_lon, mesh_lat = np.meshgrid(prep.longitude_centers, prep.latitude_centers)
    inside = intersects_xy(hull, mesh_lon, mesh_lat)
    assert np.all(np.isfinite(prep.values) <= inside)
    assert np.any(np.isfinite(prep.values))
    assert np.any(np.isnan(prep.values))


def _station_hull():
    from shapely.geometry import Polygon

    return Polygon([(2, 2), (8, 2), (8, 8), (2, 8)])


def test_projection_extents_roundtrip_and_central_points_for_all_supported() -> None:
    bounds = MapBounds(west=0.0, east=10.0, south=0.0, north=10.0)
    for name in ("mercator", "plate_carree", "lambert_conformal", "orthographic"):
        info = projection_info(bounds, name)
        assert info.name == name and info.x_min < info.x_max and info.y_min < info.y_max
        assert info.definition
        x, y = project_lonlat(info, np.array([2.0, 5.0, 8.0]), np.array([2.0, 5.0, 8.0]))
        lon, lat = unproject_lonlat(info, x, y)
        np.testing.assert_allclose(lon, [2.0, 5.0, 8.0], atol=1e-9)
        np.testing.assert_allclose(lat, [2.0, 5.0, 8.0], atol=1e-9)
    for name in ("lambert_conformal", "orthographic"):
        info = projection_info(bounds, name)
        x, y = lonlat_to_projected_for(info, 5.0, 5.0)
        assert x == pytest.approx(0.0, abs=1e-6)
        assert y == pytest.approx(0.0, abs=1e-6)


def test_dateline_model_map_renders_for_mercator_and_plate_carree() -> None:
    lon = np.array([178.0, 179.0, 180.0, 181.0, 182.0])
    lat = np.array([-2.0, -1.0, 0.0, 1.0, 2.0])
    values = 5.0 + 0.1 * lon[np.newaxis, :] + 0.2 * lat[:, np.newaxis]
    model = make_grid_model(lon, lat, values)
    data = ProjectData(models={"synthetic": model}, stations={})
    for projection in ("mercator", "plate_carree", "lambert_conformal"):
        config = _config(
            depth=None,
            mode="absolute",
            region=(178.0, 182.0, -2.0, 2.0),
            projection=projection,
        )
        rendered = render_model_map(config, data, Path.cwd())
        assert rendered.metadata.map_bounds.west == 178.0
        assert rendered.metadata.scientific.color_scale.valid_values > 0
        assert np.any(np.isfinite(rendered.preparation.values))


def test_local_terrain_and_coastline_layers_are_drawn_and_reported(tmp_path: Path) -> None:
    data, _ = _data_3d()
    lon = np.linspace(0.0, 10.0, 21)
    lat = np.linspace(0.0, 10.0, 21)
    terrain = xr.Dataset(
        {"z": (("latitude", "longitude"), np.add.outer(lat, lon))},
        coords={"latitude": lat, "longitude": lon},
    )
    terrain.to_netcdf(tmp_path / "terrain.nc")
    (tmp_path / "coast.geojson").write_text(
        '{"type":"MultiLineString","coordinates":[[[0,0],[10,10]],[[0,3],[10,7]]]}',
        encoding="utf-8",
    )
    config = _config(
        depth=10.0,
        mode="absolute",
        layers=[
            {"id": "topography", "type": "topography", "source": "file", "path": "terrain.nc"},
            {"id": "coastline", "type": "coastline", "source": "file", "path": "coast.geojson"},
        ],
    )
    rendered = render_model_map(config, data, tmp_path)
    assert rendered.metadata.basemap.status == "terrain_and_coastline"
    statuses = {layer.id: layer.status for layer in rendered.metadata.layers}
    assert statuses["topography"] == "available"
    assert statuses["coastline"] == "available"
    assert rendered.metadata.layers[0].detail == "local_file"


def test_section_preview_metadata_depth_direction_and_export(tmp_path: Path) -> None:
    data, _ = _data_3d()
    config = _config(
        depth=10.0,
        mode="absolute",
        section={
            "start": [1.0, 1.0],
            "end": [9.0, 9.0],
            "depth_range": [0.0, 20.0],
            "samples": 31,
        },
    )
    figure, metadata = build_section_figure(config, data, tmp_path)
    assert metadata.section.depths_km == [0.0, 10.0, 20.0]
    assert metadata.section.samples == 31
    assert metadata.section.total_km > 0
    assert metadata.section.depth_range == (0.0, 20.0)
    assert metadata.section.reference is None
    axes = figure.axes[0]
    assert axes.get_ylim() == (20.0, 0.0)  # depth increases downward
    assert axes.get_xlim()[0] == 0.0
    rendered = render_section_view(config, data, tmp_path)
    with Image.open(io.BytesIO(rendered.png)) as image:
        assert image.size == (metadata.image.width_px, metadata.image.height_px)
    assert metadata.color_scale is not None
    for fmt, magic in (("png", b"\x89PNG"), ("pdf", b"%PDF"), ("svg", b"<?xml")):
        payload, extra = render_export_bytes(
            config, data, tmp_path, target="section", fmt=fmt, dpi=150
        )
        assert payload.startswith(magic)
        assert extra["target"] == "section"


def test_no_valid_samples_still_render_an_honest_empty_map() -> None:
    data = _data_2d()
    config = _config(depth=None, mode="absolute", region=(100.0, 110.0, 0.0, 10.0))
    rendered = render_model_map(config, data, Path.cwd())
    assert rendered.metadata.scientific is not None
    assert rendered.metadata.scientific.color_scale.vmin is None
    assert any("no valid sample" in item for item in rendered.metadata.warnings)
    assert rendered.png.startswith(b"\x89PNG")


def test_cpt_file_controls_the_rendered_colour_scale_and_keeps_source_hash(tmp_path: Path) -> None:
    cpt_path = tmp_path / "demo.cpt"
    cpt_path.write_text("2 255 0 0 12 0 0 255\n", encoding="utf-8")
    data = _data_2d()
    config = _config(
        depth=None,
        mode="absolute",
        colormap={"name": "demo", "cpt_path": "demo.cpt"},
    )
    prep = prepare_map_data(config, data, tmp_path)
    assert prep.color_scale.info.colormap_identifier == "cpt:demo"
    assert prep.color_scale.colormap(0.0)[0] > prep.color_scale.colormap(0.0)[2]
    assert prep.color_scale.colormap(1.0)[2] > prep.color_scale.colormap(1.0)[0]
    assert math.isclose(
        float(prep.color_scale.info.vmin), float(np.nanmin(prep.values)), abs_tol=1e-6
    )
    assert math.isclose(
        float(prep.color_scale.info.vmax), float(np.nanmax(prep.values)), abs_tol=1e-6
    )


def test_missing_model_cells_are_transparent_and_valid_cells_are_opaque() -> None:
    lon = np.arange(0.0, 11.0)
    lat = np.arange(0.0, 11.0)
    values = 2.0 + 0.3 * lon[np.newaxis, :] + 0.7 * lat[:, np.newaxis]
    mask = np.ones(values.shape, dtype=bool)
    mask[5, 5] = False
    data = _data_2d(values, mask)
    rendered = render_model_map(_config(depth=None, mode="absolute"), data, Path.cwd())
    prep = rendered.preparation
    assert prep is not None
    missing_indices = np.argwhere(~np.isfinite(prep.values))
    assert len(missing_indices) > 0
    idx = missing_indices[len(missing_indices) // 2]
    lon_value = float(prep.longitude_centers[idx[1]])
    lat_value = float(prep.latitude_centers[idx[0]])
    point = lonlat_to_pixel(rendered.metadata, lon_value, lat_value)
    with Image.open(io.BytesIO(rendered.png)) as image:
        rgba = image.convert("RGBA").getpixel((round(point.x), round(point.y)))
    # Missing value does not paint the model layer; the opaque white page shows.
    assert rgba[:3] == (255, 255, 255) and rgba[3] == 255
    valid_point = lonlat_to_pixel(rendered.metadata, 1.02, 1.02)
    with Image.open(io.BytesIO(rendered.png)) as image:
        valid_rgba = image.convert("RGBA").getpixel((round(valid_point.x), round(valid_point.y)))
    assert valid_rgba[:3] != (255, 255, 255) and valid_rgba[3] == 255


def test_station_and_fault_layers_are_drawn_and_reported(tmp_path: Path) -> None:
    data, _ = _data_3d()
    station_set = make_station_set(
        [(1, 1), (4, 2), (8, 7)], names=["SY-01", "SY-02", "SY-03"]
    )
    data = ProjectData(models=data.models, stations={"stations": station_set})
    (tmp_path / "fault.geojson").write_text(
        '{"type":"LineString","coordinates":[[1,9],[9,1]]}', encoding="utf-8"
    )
    config = _config(
        depth=10.0,
        mode="absolute",
        layers=[
            {
                "id": "stations",
                "type": "station",
                "path": "unused.csv",
                "size": 8,
                "show_labels": True,
            },
            {"id": "faults", "type": "fault", "path": "fault.geojson", "color": "#ff0000"},
        ],
    )
    rendered = render_model_map(config, data, tmp_path)
    by_id = {layer.id: layer for layer in rendered.metadata.layers}
    assert by_id["stations"].status == "available"
    assert by_id["faults"].status == "available"
    assert rendered.metadata.scientific is not None
    baseline = render_model_map(
        _config(depth=10.0, mode="absolute", layers=[]), data, tmp_path
    )
    assert rendered.png != baseline.png


def test_default_terrain_colormap_and_fault_color_are_light_grey_and_black(
    tmp_path: Path,
) -> None:
    data, _ = _data_3d()
    default = default_project_config()
    topography = next(layer for layer in default.layers if layer.type == "topography")
    cmap, _norm = _terrain_rgba(topography, default, np.array([0.0, 1000.0]))
    assert cmap.name == "Greys"
    fallback, _norm = _terrain_rgba(
        topography.model_copy(update={"colormap": "unknown-terrain-cmap"}),
        default,
        np.array([0.0, 1000.0]),
    )
    assert fallback.name == "Greys"
    (tmp_path / "fault.geojson").write_text(
        '{"type":"LineString","coordinates":[[1,9],[9,1]]}', encoding="utf-8"
    )
    config = _config(
        depth=10.0,
        mode="absolute",
        layers=[{"id": "faults", "type": "fault", "path": "fault.geojson"}],
    )
    figure, _metadata, _prep = build_model_map_figure(config, data, tmp_path)
    assert any(line.get_color() == "#000000" for line in figure.axes[0].lines)


def test_default_geographic_line_hierarchy_lake_outline_and_fault_halo(tmp_path: Path) -> None:
    from matplotlib import colors as mcolors
    from matplotlib.patches import PathPatch

    data, _ = _data_3d()
    (tmp_path / "coast.geojson").write_text(
        '{"type":"LineString","coordinates":[[1,1],[9,9]]}', encoding="utf-8"
    )
    (tmp_path / "boundary.geojson").write_text(
        '{"type":"LineString","coordinates":[[2,2],[8,8]]}', encoding="utf-8"
    )
    (tmp_path / "fault.geojson").write_text(
        '{"type":"LineString","coordinates":[[1,9],[9,1]]}', encoding="utf-8"
    )
    (tmp_path / "lake.geojson").write_text(
        '{"type":"Polygon","coordinates":[[[2,2],[4,2],[4,4],[2,4],[2,2]]]}',
        encoding="utf-8",
    )
    layers = [
        {"id": "coast", "type": "coastline", "source": "file", "path": "coast.geojson"},
        {"id": "country", "type": "boundary", "admin_level": "country", "source": "file", "path": "boundary.geojson"},
        {"id": "admin1", "type": "boundary", "admin_level": "admin1", "source": "file", "path": "boundary.geojson"},
        {"id": "lake", "type": "lake", "source": "file", "path": "lake.geojson"},
        {"id": "faults", "type": "fault", "path": "fault.geojson"},
    ]
    config = _config(depth=10.0, mode="absolute", layers=layers)
    figure, metadata, _prep = build_model_map_figure(config, data, tmp_path, dpi=150)
    axes = figure.axes[0]

    def line(color: str, width: float):
        return next(
            line for line in axes.lines
            if mcolors.to_hex(line.get_color()) == color and line.get_linewidth() == pytest.approx(width)
        )

    coastline = line("#454545", 0.5)
    country = line("#777777", 0.35)
    admin1 = line("#999999", 0.25)
    fault = line("#000000", 0.85)
    assert coastline.get_linestyle() == "-" and coastline.get_zorder() == 20
    assert country.get_linestyle() == "--" and country.get_zorder() == 18
    assert admin1.get_linestyle() == "--" and admin1.get_zorder() == 18
    assert fault.get_linestyle() == "-" and fault.get_zorder() == 25
    assert max(collection.get_zorder() for collection in axes.collections) <= fault.get_zorder()
    assert fault.get_zorder() > country.get_zorder() and fault.get_zorder() > coastline.get_zorder()

    lake = next(
        patch for patch in axes.patches
        if isinstance(patch, PathPatch) and patch.get_zorder() == 3
    )
    assert mcolors.to_hex(lake.get_edgecolor()) == "#808080"
    assert lake.get_linewidth() == pytest.approx(0.3)
    assert lake.get_linestyle() == "solid"
    statuses = {item.id: item.status for item in metadata.layers}
    assert statuses["lake"] == "available" and statuses["country"] == "available"

    # linewidth is in points, so the same style number survives a DPI change.
    hi_dpi_figure, _metadata, _prep = build_model_map_figure(config, data, tmp_path, dpi=300)
    hi_lines = hi_dpi_figure.axes[0].lines
    assert next(
        item for item in hi_lines
        if mcolors.to_hex(item.get_color()) == "#000000"
    ).get_linewidth() == pytest.approx(0.85)

    # The optional thin white under-stroke is off by default and opt-in only.
    assert not any(mcolors.to_hex(item.get_color()) == "#ffffff" for item in axes.lines)
    halo_layers = list(config.layers)
    halo_layers[-1] = halo_layers[-1].model_copy(update={"halo": True})
    halo_config = config.model_copy(update={"layers": tuple(halo_layers)})
    halo_figure, _metadata, _prep = build_model_map_figure(halo_config, data, tmp_path, dpi=150)
    halo_axes = halo_figure.axes[0]
    halo_lines = [
        item for item in halo_axes.lines
        if mcolors.to_hex(item.get_color()) == "#ffffff"
    ]
    assert len(halo_lines) == 1
    assert halo_lines[0].get_linewidth() == pytest.approx(0.85 + 0.6)
    assert halo_lines[0].get_zorder() == pytest.approx(25 - 0.01)
    assert next(
        item for item in halo_axes.lines if mcolors.to_hex(item.get_color()) == "#000000"
    ).get_zorder() == 25


def test_colorbar_tick_label_formatting_precision_and_negative_zero() -> None:
    assert _format_colorbar_tick_value(1.0, 2) == "1"
    assert _format_colorbar_tick_value(1.25, 2) == "1.25"
    assert _format_colorbar_tick_value(1.2, 2) == "1.2"
    assert _format_colorbar_tick_value(-0.004, 2) == "0"
    assert _format_colorbar_tick_value(-0.5, 2) == "-0.5"
    assert _format_colorbar_tick_values([1.0, 1.25, 1.5]) == ["1", "1.25", "1.5"]
    assert _format_colorbar_tick_values([0.0, 0.004, 0.008]) == ["0", "0.004", "0.008"]
    assert _format_colorbar_tick_values([-0.001, 0.0, 0.001]) == ["-0.001", "0", "0.001"]
    assert _format_colorbar_tick_values([-0.004, 0.01]) == ["0", "0.01"]


def _ytick_label_texts(axes) -> list[str]:
    return [label.get_text() for label in axes.get_yticklabels() if label.get_text()]


def test_colorbar_label_formatting_applies_to_map_and_section_without_moving_ticks(
    tmp_path: Path,
) -> None:
    data, _ = _data_3d()
    ticks = (0.0, 0.004, 0.008)
    colormap = {
        "name": "RdBu",
        "range_mode": "fixed",
        "range": (-1.0, 2.0),
        "ticks": ticks,
    }
    map_config = _config(depth=10.0, mode="absolute", colormap=colormap)
    map_figure, map_metadata, _ = build_model_map_figure(map_config, data, tmp_path)
    map_figure.canvas.draw()
    map_colorbar = map_figure.axes[1]
    assert _ytick_label_texts(map_colorbar) == ["0", "0.004", "0.008"]
    np.testing.assert_array_equal(map_colorbar.get_yticks(), np.asarray(ticks))
    assert map_metadata.scientific.color_scale.vmin == -1.0
    assert map_metadata.scientific.color_scale.vmax == 2.0

    section_config = _config(
        depth=10.0,
        mode="absolute",
        colormap=colormap,
        section={"start": [1.0, 1.0], "end": [9.0, 9.0], "depth_range": [0.0, 20.0], "samples": 31},
    )
    section_figure, section_metadata = build_section_figure(section_config, data, tmp_path)
    section_figure.canvas.draw()
    section_colorbar = section_figure.axes[1]
    assert _ytick_label_texts(section_colorbar) == ["0", "0.004", "0.008"]
    np.testing.assert_array_equal(section_colorbar.get_yticks(), np.asarray(ticks))
    assert section_metadata.color_scale.vmin == -1.0
    assert section_metadata.color_scale.vmax == 2.0

    # The export path uses the same figure builder, so SVG carries the same labels.
    svg, _ = render_export_bytes(map_config, data, tmp_path, fmt="svg", dpi=150)
    assert b">0.004<" in svg and b">0.008<" in svg


def test_colorbar_label_formatting_applies_to_both_split_bands(tmp_path: Path) -> None:
    data, _ = _data_3d()
    upper_ticks = (2.0, 2.004, 2.008)
    lower_ticks = (5.0, 5.004, 5.008)
    config = _config(
        depth=10.0,
        mode="absolute",
        section={"start": [1.0, 1.0], "end": [9.0, 9.0], "depth_range": [0.0, 20.0], "samples": 31},
        extra_top={
            "section_color_scale": {
                "mode": "split_depth",
                "boundary_depth": 10.0,
                "upper": {"name": "RdBu", "range_mode": "fixed", "range": [2.0, 4.0], "symmetric": False, "ticks": upper_ticks},
                "lower": {"name": "coolwarm", "range_mode": "fixed", "range": [4.0, 6.0], "symmetric": False, "ticks": lower_ticks},
            }
        },
    )
    figure, metadata = build_section_figure(config, data, tmp_path)
    figure.canvas.draw()
    assert _ytick_label_texts(figure.axes[1]) == ["2", "2.004", "2.008"]
    assert _ytick_label_texts(figure.axes[2]) == ["5", "5.004", "5.008"]
    np.testing.assert_array_equal(figure.axes[1].get_yticks(), np.asarray(upper_ticks))
    np.testing.assert_array_equal(figure.axes[2].get_yticks(), np.asarray(lower_ticks))
    assert metadata.section_color_scale is not None
    assert metadata.section_color_scale.upper.vmin == 2.0
    assert metadata.section_color_scale.lower.vmax == 6.0
