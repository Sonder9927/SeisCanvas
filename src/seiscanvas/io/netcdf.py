"""NetCDF (and NetCDF-format GMT .grd) model adapter for Stage 1."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from seiscanvas.core.coordinates import unwrap_longitudes
from seiscanvas.core.errors import DataValidationError, TopologyError
from seiscanvas.core.model import (
    VALID_MASK_VAR,
    GridTopology,
    ModelProvenance,
    SeismicModel,
    VariableMetadata,
)
from seiscanvas.io.build import (
    axis_is_uniform,
    convert_depth_coordinates,
    convert_horizontal_coordinates,
    convert_period_coordinates,
    convert_variable_array,
    json_safe,
    resolve_data_path,
    source_record,
)
from seiscanvas.project.schema import ModelSettings

_AXIS_CANDIDATES: dict[str, tuple[str, ...]] = {
    "longitude": ("longitude", "lon", "long", "x"),
    "latitude": ("latitude", "lat", "y"),
    "depth": ("depth", "dep", "depth_km", "lev", "level"),
    "period": ("period", "per"),
}


@dataclass(frozen=True, slots=True)
class _AxisBinding:
    semantic: str
    source_name: str
    dim: str
    values: np.ndarray
    attrs: Mapping[str, Any]


def _resolve_axis(
    dataset: xr.Dataset,
    semantic: str,
    axis_map: Mapping[str, str],
) -> _AxisBinding | None:
    if semantic in axis_map:
        candidate = axis_map[semantic]
        if candidate not in dataset.variables:
            raise DataValidationError(
                f"axis_map.{semantic} refers to missing NetCDF variable {candidate!r}"
            )
        names = (candidate,)
        explicit = True
    else:
        names = _AXIS_CANDIDATES[semantic]
        explicit = False
    for name in names:
        if name not in dataset.variables:
            continue
        variable = dataset.variables[name]
        if variable.ndim != 1:
            if explicit:
                raise DataValidationError(
                    f"axis_map.{semantic} variable {name!r} must be one-dimensional"
                )
            continue
        raw = np.asarray(variable.values)
        try:
            values = np.asarray(raw, dtype=np.float64)
        except (TypeError, ValueError):
            if explicit:
                raise DataValidationError(
                    f"axis_map.{semantic} variable {name!r} is not numeric"
                ) from None
            continue
        return _AxisBinding(
            semantic=semantic,
            source_name=name,
            dim=str(variable.dims[0]),
            values=values,
            attrs=dict(dataset[name].attrs),
        )
    if explicit:
        raise DataValidationError(
            f"axis_map.{semantic} variable {axis_map[semantic]!r} is not a usable 1-D axis"
        )
    return None


def _normalise_source_array(
    variable: xr.Variable,
    *,
    source_dim_to_canonical: Mapping[str, str],
    canonical_order: tuple[str, ...],
    sort_orders: Mapping[str, np.ndarray],
    semantic: str = "variable",
) -> tuple[tuple[str, ...], np.ndarray]:
    unknown = [dim for dim in variable.dims if dim not in source_dim_to_canonical]
    if unknown:
        raise DataValidationError(f"NetCDF {semantic} has unsupported dimensions {unknown!r}")
    canonical_dims = tuple(
        name
        for name in canonical_order
        if name in {source_dim_to_canonical[dim] for dim in variable.dims}
    )
    source_order = tuple(
        next(dim for dim in variable.dims if source_dim_to_canonical[dim] == name)
        for name in canonical_dims
    )
    arr = np.asarray(variable.transpose(*source_order).values, dtype=np.float64)
    orders = [
        sort_orders[next(dim for dim in variable.dims if source_dim_to_canonical[dim] == name)]
        for name in canonical_dims
    ]
    if orders:
        arr = arr[np.ix_(*orders)]
    return canonical_dims, arr


def _sort_order(values: np.ndarray, label: str) -> np.ndarray:
    order = np.argsort(values, kind="stable")
    sorted_values = values[order]
    if np.any(np.diff(sorted_values) <= 0):
        raise DataValidationError(
            f"NetCDF {label} coordinate contains duplicate values after conversion; "
            "Stage 1 refuses to merge duplicate nodes"
        )
    return order


def _unit_from_settings_or_attrs(
    settings: ModelSettings, name: str, attrs: Mapping[str, Any]
) -> str | None:
    override = settings.variables.get(name)
    if override is not None and override.units is not None:
        return override.units
    if name in settings.units:
        return settings.units[name]
    candidate = attrs.get("units")
    return str(candidate) if isinstance(candidate, str) and candidate.strip() else None


def load_netcdf_model(settings: ModelSettings, base_dir: Path) -> SeismicModel:
    """Read a NetCDF or NetCDF-format GMT GRD file into the unified model."""

    if settings.path is None:
        raise DataValidationError(
            "multi-file NetCDF models are not supported in Stage 1; use one NetCDF path "
            "or a table model with [[models.files]]"
        )
    path = resolve_data_path(base_dir, settings.path)
    try:
        with xr.open_dataset(path, engine="netcdf4", decode_cf=True, mask_and_scale=True) as opened:
            dataset = opened.load()
    except Exception as exc:
        raise DataValidationError(f"cannot read NetCDF/NetCDF-GMT grid {path}: {exc}") from exc

    axis_map = dict(settings.axis_map)
    axis_bindings = {
        axis: _resolve_axis(dataset, axis, axis_map)
        for axis in ("longitude", "latitude", "depth", "period")
    }
    if axis_bindings["longitude"] is None or axis_bindings["latitude"] is None:
        raise DataValidationError(
            "NetCDF model requires recognizable longitude and latitude 1-D coordinates "
            "(use axis_map for non-standard names)"
        )
    if axis_bindings["depth"] is not None and axis_bindings["period"] is not None:
        raise DataValidationError(
            "NetCDF model provides both depth and period coordinates; Stage 1 supports one level axis"
        )
    lon_binding = axis_bindings["longitude"]
    lat_binding = axis_bindings["latitude"]
    assert lon_binding is not None and lat_binding is not None
    level_semantic: str | None = None
    level_binding: _AxisBinding | None = None
    for candidate in ("depth", "period"):
        if axis_bindings[candidate] is not None:
            level_semantic = candidate
            level_binding = axis_bindings[candidate]
            break

    excluded_sources = {
        binding.source_name for binding in axis_bindings.values() if binding is not None
    }
    reverse_variable_map = {
        source: canonical for canonical, source in settings.variable_map.items()
    }
    missing_mapped = sorted(
        source for source in reverse_variable_map if source not in dataset.data_vars
    )
    if missing_mapped:
        raise DataValidationError(
            f"variable_map source variable(s) not found in NetCDF: {missing_mapped!r}"
        )
    if len(set(settings.variable_map.values())) != len(settings.variable_map):
        raise DataValidationError("variable_map maps two canonical variables to the same source")
    for canonical in settings.variable_map:
        if canonical in {"longitude", "latitude", "depth", "period", VALID_MASK_VAR}:
            raise DataValidationError(f"variable_map canonical name {canonical!r} is reserved")

    scattered = lon_binding.dim == lat_binding.dim
    if scattered:
        if level_binding is not None:
            raise DataValidationError("3-D scattered NetCDF models are not supported in Stage 1")
        full_source_dims = {lon_binding.dim}
        canonical_order = ("point",)
    else:
        if level_binding is None:
            full_source_dims = {lon_binding.dim, lat_binding.dim}
            canonical_order = ("latitude", "longitude")
        else:
            full_source_dims = {lon_binding.dim, lat_binding.dim, level_binding.dim}
            canonical_order = (level_semantic, "latitude", "longitude")

    source_to_canonical_dim: dict[str, str] = {
        lon_binding.dim: "longitude",
        lat_binding.dim: "latitude",
    }
    if level_binding is not None:
        assert level_semantic is not None
        source_to_canonical_dim[level_binding.dim] = level_semantic
    if scattered:
        source_to_canonical_dim[lon_binding.dim] = "point"
    if len(set(source_to_canonical_dim)) != len(source_to_canonical_dim):
        raise DataValidationError("NetCDF coordinate dimensions conflict during canonical mapping")

    model_variable_sources: list[tuple[str, str]] = []
    notes: list[str] = []
    skipped: list[str] = []
    for source_name, variable in dataset.data_vars.items():
        if source_name in excluded_sources:
            continue
        if source_name == VALID_MASK_VAR:
            continue
        canonical = reverse_variable_map.get(source_name, source_name)
        if canonical in {"longitude", "latitude", "depth", "period", VALID_MASK_VAR}:
            raise DataValidationError(
                f"data variable name {canonical!r} conflicts with a reserved name"
            )
        if not np.issubdtype(variable.dtype, np.number):
            skipped.append(source_name)
            continue
        if set(variable.dims) != full_source_dims:
            if source_name in reverse_variable_map:
                raise DataValidationError(
                    f"variable_map source {source_name!r} has dims {variable.dims}; "
                    f"expected {sorted(full_source_dims)!r}"
                )
            skipped.append(source_name)
            continue
        model_variable_sources.append((canonical, source_name))
    if not model_variable_sources:
        raise DataValidationError(
            "NetCDF model has no numeric data variables spanning its full coordinate grid"
        )
    canonical_names = [item[0] for item in model_variable_sources]
    if len(set(canonical_names)) != len(canonical_names):
        raise DataValidationError("variable_map produces duplicate canonical variable names")
    variable_names = canonical_names
    if skipped:
        notes.append(
            "skipped non-model NetCDF data variables (not spanning the spatial dimensions): "
            + ", ".join(skipped)
        )

    if level_semantic == "depth":
        unit = settings.units.get("depth") or (
            level_binding.attrs.get("units") if level_binding is not None else None
        )
        if not unit:
            raise DataValidationError("depth coordinate has no units (config or CF attribute)")
        assert level_binding is not None
        level_values, level_transforms = convert_depth_coordinates(
            level_binding.values, unit=str(unit), depth_positive=settings.depth_positive
        )
    elif level_semantic == "period":
        unit = settings.units.get("period") or (
            level_binding.attrs.get("units") if level_binding is not None else None
        )
        if not unit:
            raise DataValidationError("period coordinate has no units (config or CF attribute)")
        assert level_binding is not None
        level_values, level_transforms = convert_period_coordinates(
            level_binding.values, unit=str(unit)
        )
    else:
        level_values = None
        level_transforms = ()

    lon_values, lat_values, horizontal_transforms = convert_horizontal_coordinates(
        lon_binding.values,
        lat_binding.values,
        crs_string=settings.crs,
        units=settings.units,
    )
    try:
        lon_values, (lon_min, lon_max) = unwrap_longitudes(lon_values)
    except TopologyError as exc:
        raise DataValidationError(str(exc)) from exc
    branch = (lon_min, lon_max)
    transformations = [*horizontal_transforms, *level_transforms]
    transformations.append(f"longitude branch: [{lon_min}, {lon_max}]")

    if scattered:
        sort_orders = {lon_binding.dim: np.lexsort((lat_values, lon_values))}
        canonical_coords = {
            "longitude": lon_values[sort_orders[lon_binding.dim]],
            "latitude": lat_values[sort_orders[lon_binding.dim]],
        }
        topology = GridTopology(
            kind="scattered",
            dims=("point",),
            coordinate_axes=("longitude", "latitude"),
            level_axis=None,
        )
    else:
        lon_order = _sort_order(lon_values, "longitude")
        lat_order = _sort_order(lat_values, "latitude")
        sort_orders = {lon_binding.dim: lon_order, lat_binding.dim: lat_order}
        canonical_coords = {
            "longitude": lon_values[lon_order],
            "latitude": lat_values[lat_order],
        }
        if level_binding is not None and level_values is not None:
            level_order = _sort_order(level_values, level_semantic or "level")
            sort_orders[level_binding.dim] = level_order
            canonical_coords[level_semantic] = level_values[level_order]
        if scattered:
            raise AssertionError("unreachable")
        dims = canonical_order
        uniform = axis_is_uniform(canonical_coords["longitude"]) and axis_is_uniform(
            canonical_coords["latitude"]
        )
        if level_semantic is not None:
            uniform = uniform and axis_is_uniform(canonical_coords[level_semantic])
        topology = GridTopology(
            kind="regular_grid" if uniform else "rectilinear_grid",
            dims=dims,
            coordinate_axes=dims,
            level_axis=level_semantic,
        )

    data_vars: dict[str, tuple[tuple[str, ...], np.ndarray, dict[str, Any]]] = {}
    metadata: dict[str, VariableMetadata] = {}
    for canonical, source_name in model_variable_sources:
        source_variable = dataset.variables[source_name]
        dims, values = _normalise_source_array(
            source_variable,
            source_dim_to_canonical=source_to_canonical_dim,
            canonical_order=canonical_order,
            sort_orders=sort_orders,
            semantic=source_name,
        )
        override = settings.variables.get(canonical)
        unit = _unit_from_settings_or_attrs(settings, canonical, source_variable.attrs)
        if unit is None:
            raise DataValidationError(
                f"NetCDF variable {canonical!r} has no units (config or CF attribute)"
            )
        representation = (
            override.representation
            if override is not None and override.representation is not None
            else settings.representation
        )
        quantity = (
            override.quantity
            if override is not None and override.quantity is not None
            else settings.quantity
        )
        converted, conversion = convert_variable_array(
            values, unit=unit, representation=representation
        )
        attrs = dict(source_variable.attrs)
        attrs["units"] = conversion.canonical
        if (
            attrs.get("units") == source_variable.attrs.get("units")
            and unit != conversion.canonical
        ):
            attrs["seiscanvas:original_units"] = unit
        data_vars[canonical] = (dims, converted, attrs)
        metadata[canonical] = VariableMetadata(
            name=canonical,
            units=conversion.canonical,
            representation=representation,  # type: ignore[arg-type]
            quantity=quantity,
            original_units=unit,
            original_representation=representation,
            conversion=conversion.conversion,
        )
        transformations.append(f"{canonical}: {conversion.conversion}")

    allowed_units = set(variable_names) | {"longitude", "latitude", "depth", "period"}
    unknown_units = sorted(set(settings.units) - allowed_units)
    if unknown_units:
        raise DataValidationError(f"units refers to unknown fields: {unknown_units!r}")
    unknown_overrides = sorted(set(settings.variables) - set(variable_names))
    if unknown_overrides:
        raise DataValidationError(
            f"variables overrides refer to unknown model variables: {unknown_overrides!r}"
        )

    if VALID_MASK_VAR in dataset.variables:
        native_mask = dataset[VALID_MASK_VAR]
        if not np.issubdtype(native_mask.dtype, np.bool_):
            if np.issubdtype(native_mask.dtype, np.number):
                mask_values = np.asarray(native_mask.transpose(*native_mask.dims).values)
                if np.issubdtype(mask_values.dtype, np.floating) and np.isnan(mask_values).any():
                    raise DataValidationError(
                        "valid_mask contains NaN; use explicit boolean values"
                    )
            else:
                raise DataValidationError("valid_mask must be boolean")
        mask_dims, mask_array = _normalise_source_array(
            dataset.variables[VALID_MASK_VAR],
            source_dim_to_canonical=source_to_canonical_dim,
            canonical_order=canonical_order,
            sort_orders=sort_orders,
            semantic="valid_mask",
        )
        mask_array = np.asarray(mask_array, dtype=bool)
        data_vars[VALID_MASK_VAR] = (mask_dims, mask_array, {"long_name": "valid mask"})

    coords = {
        name: (name, value.astype(np.float64, copy=False))
        for name, value in canonical_coords.items()
    }
    output_dataset = xr.Dataset(
        data_vars=data_vars,
        coords=coords,
        attrs=json_safe(dict(dataset.attrs)),
    )
    for name in canonical_coords:
        source_binding = {
            "longitude": lon_binding,
            "latitude": lat_binding,
            "depth": axis_bindings["depth"],
            "period": axis_bindings["period"],
        }[name]
        if source_binding is not None:
            attrs = dict(source_binding.attrs)
            if "units" in attrs and name in {"depth", "period"}:
                attrs["units"] = "km" if name == "depth" else "s"
            output_dataset[name].attrs = attrs
    notes.append(
        f"NetCDF grid read with {len(variable_names)} data variable(s); dims transposed "
        "to canonical order and axes sorted ascending"
    )
    fingerprint = source_record(path)
    provenance = ModelProvenance(
        sources=(fingerprint,),
        config=settings.model_dump(mode="json"),
        variables=metadata,
        longitude_branch=branch,
        transformations=tuple(transformations),
        notes=tuple(notes),
        source_crs=settings.crs,
        depth_positive=settings.depth_positive,
        depth_datum=settings.depth_datum,
        source_attrs=json_safe(dict(dataset.attrs)),
    )
    return SeismicModel(
        id=settings.id,
        name=settings.name,
        dataset=output_dataset,
        topology=topology,
        provenance=provenance,
    )


def load_netcdf_files_model(settings: ModelSettings, base_dir: Path) -> SeismicModel:
    """Read several 2-D NetCDF slices and combine them along one explicit level axis."""

    if settings.path is not None or not settings.files:
        raise DataValidationError("load_netcdf_files_model requires files and no path")
    pieces: list[SeismicModel] = []
    for entry in settings.files:
        fragment_settings = settings.model_copy(update={"path": entry.path, "files": ()})
        model = load_netcdf_model(fragment_settings, base_dir)
        declared_axis = (
            "period" if entry.period is not None else "depth" if entry.depth is not None else None
        )
        declared_raw = entry.period if entry.period is not None else entry.depth
        if declared_axis is not None:
            if model.level_axis not in (None, declared_axis):
                raise DataValidationError(
                    f"file {entry.path!r} has a {model.level_axis} axis but its file metadata "
                    f"declares {declared_axis}"
                )
            unit = settings.units.get(declared_axis)
            if unit is None:
                raise DataValidationError(
                    f"units.{declared_axis} is required to interpret the file-level "
                    f"{declared_axis} value for {entry.path!r}"
                )
            assert declared_raw is not None
            if declared_axis == "period":
                converted, _ = convert_period_coordinates([declared_raw], unit=unit)
            else:
                converted, _ = convert_depth_coordinates(
                    [declared_raw], unit=unit, depth_positive=settings.depth_positive
                )
            declared_value = float(converted[0])
            if model.level_axis == declared_axis:
                existing = model.level_values
                assert existing is not None
                if existing.size != 1 or not np.isclose(
                    existing[0], declared_value, rtol=1e-9, atol=1e-12
                ):
                    raise DataValidationError(
                        f"file {entry.path!r} contains level values {existing.tolist()!r} "
                        f"that disagree with file metadata {declared_value!r}"
                    )
            else:
                expanded = model.dataset.expand_dims({declared_axis: [declared_value]})
                dims = (declared_axis, "latitude", "longitude")
                expanded = expanded.transpose(*dims)
                uniform = axis_is_uniform(np.asarray(expanded[declared_axis].values)) and all(
                    axis_is_uniform(np.asarray(expanded[axis].values))
                    for axis in ("latitude", "longitude")
                )
                topology = GridTopology(
                    kind="regular_grid" if uniform else "rectilinear_grid",
                    dims=dims,
                    coordinate_axes=dims,
                    level_axis=declared_axis,
                )
                expanded[declared_axis].attrs = {
                    "units": "s" if declared_axis == "period" else "km"
                }
                model = model.with_dataset(expanded, topology=topology)
        elif model.level_axis is None:
            raise DataValidationError(
                f"file {entry.path!r} has no depth/period axis and no file-level level metadata"
            )
        pieces.append(model)

    axes = {piece.level_axis for piece in pieces}
    if len(axes) != 1 or None in axes:
        raise DataValidationError(
            "all NetCDF files in one model must use the same single depth/period level axis"
        )
    level_axis = next(iter(axes))
    assert level_axis is not None
    first = pieces[0]
    for piece in pieces[1:]:
        if piece.variable_names != first.variable_names:
            raise DataValidationError("multi-file NetCDF files have different variable sets")
        if piece.provenance.variables != first.provenance.variables:
            raise DataValidationError("multi-file NetCDF files have inconsistent variable metadata")
        if set(piece.dataset.data_vars) != set(first.dataset.data_vars):
            raise DataValidationError("multi-file NetCDF files have inconsistent data variables")
        for axis in ("latitude", "longitude"):
            if not np.array_equal(piece.dataset[axis].values, first.dataset[axis].values):
                raise DataValidationError(
                    f"multi-file NetCDF files have different {axis} coordinate arrays"
                )
        if piece.provenance.longitude_branch != first.provenance.longitude_branch:
            raise DataValidationError("multi-file NetCDF files use different longitude branches")
    levels_parts = []
    for piece in pieces:
        values = piece.level_values
        assert values is not None
        if values.size != 1:
            raise DataValidationError(
                "each file in a multi-file NetCDF model must contain exactly one level; "
                "use a single path for files containing multiple levels"
            )
        levels_parts.append(values)
    all_levels = np.concatenate(levels_parts)
    order = np.argsort(all_levels)
    sorted_levels = all_levels[order]
    if np.any(np.diff(sorted_levels) <= 0):
        raise DataValidationError(
            "multi-file NetCDF files contain duplicate/overlapping level values; "
            "Stage 1 refuses to merge them"
        )
    sorted_pieces = [pieces[int(index)] for index in order]
    combined = xr.concat(
        [piece.dataset for piece in sorted_pieces],
        dim=level_axis,
        data_vars="all",
        coords="minimal",
        compat="override",
        join="exact",
    )
    dims = (level_axis, "latitude", "longitude")
    combined = combined.transpose(*dims)
    uniform = all(
        axis_is_uniform(np.asarray(combined[axis].values))
        for axis in ("latitude", "longitude", level_axis)
    )
    topology = GridTopology(
        kind="regular_grid" if uniform else "rectilinear_grid",
        dims=dims,
        coordinate_axes=dims,
        level_axis=level_axis,
    )

    sources: list[Any] = []
    for piece in sorted_pieces:
        for source in piece.provenance.sources:
            levels = piece.level_values
            level_value = float(levels[0]) if levels is not None and levels.size == 1 else None
            sources.append(replace(source, level_axis=level_axis, level_value=level_value))
    transformations: list[str] = []
    notes: list[str] = []
    for piece in sorted_pieces:
        for item in piece.provenance.transformations:
            if item not in transformations:
                transformations.append(item)
        for item in piece.provenance.notes:
            if item not in notes:
                notes.append(item)
    notes.append(
        f"combined {len(sorted_pieces)} NetCDF files along {level_axis} using explicit file metadata"
    )
    provenance = ModelProvenance(
        sources=tuple(sources),
        config=settings.model_dump(mode="json"),
        variables=dict(first.provenance.variables),
        longitude_branch=first.provenance.longitude_branch,
        transformations=tuple(transformations),
        notes=tuple(notes),
        source_crs=first.provenance.source_crs,
        depth_positive=first.provenance.depth_positive,
        depth_datum=first.provenance.depth_datum,
        source_attrs={"files": [dict(piece.provenance.source_attrs) for piece in sorted_pieces]},
    )
    return SeismicModel(
        id=settings.id,
        name=settings.name,
        dataset=combined,
        topology=topology,
        provenance=provenance,
    )


__all__ = ["load_netcdf_files_model", "load_netcdf_model"]
