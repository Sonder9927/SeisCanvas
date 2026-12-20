"""Read explicit reference-speed profiles from files or NetCDF embeddings.

The Stage 1 explicit source was limited to inline scalar/per-level values.  This
module completes the design's "file, one-dimensional array, scalar or
model-embedded reference value" sources without inventing units or levels:

* a table file is read with its header, delimiter and selected value column;
* a NetCDF file can supply a 1-D reference variable;
* a NetCDF model source may contain an embedded variable such as
  ``vs_reference(depth)`` (current loaders intentionally skip non-spatial
  variables, so the original source is re-read only for this explicit request);
* levels must match the model's native depth/period levels after declared unit
  conversion, and value units must be velocity units convertible to the target.

All errors are ``ReferenceError`` so render/API callers report the same
user-facing ``reference_failed`` path as inline explicit references.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from seiscanvas.core.errors import DataValidationError, ReferenceError
from seiscanvas.core.model import SeismicModel
from seiscanvas.core.reference import ReferenceProfile
from seiscanvas.core.units import UnitError, convert_variable_values, unit_category
from seiscanvas.io.build import (
    convert_depth_coordinates,
    convert_period_coordinates,
    resolve_data_path,
)
from seiscanvas.io.inspect import inspect_table
from seiscanvas.io.tables import _canonical_coordinate, read_table_file


def _level_axis_name(model: SeismicModel) -> str | None:
    return model.level_axis


def _candidate_value_names(variable: str, requested: str | None) -> list[str]:
    if requested is not None:
        return [requested]
    return [f"{variable}_reference", f"{variable}_ref", variable, "reference"]


def _find_named(columns: list[str], candidates: list[str]) -> str | None:
    exact = set(columns)
    for candidate in candidates:
        if candidate in exact:
            return candidate
    folded = {column.casefold(): column for column in columns}
    for candidate in candidates:
        match = folded.get(candidate.casefold())
        if match is not None:
            return match
    return None


def _convert_levels(
    model: SeismicModel, raw_levels: np.ndarray, level_units: str | None, context: str
) -> np.ndarray:
    axis = _level_axis_name(model)
    if axis is None:
        raise ReferenceError(f"{context}: a level column is not valid for a model without depth/period")
    values = np.asarray(raw_levels, dtype=np.float64)
    if values.ndim != 1 or values.size == 0 or not np.all(np.isfinite(values)):
        raise ReferenceError(f"{context}: reference levels must be a non-empty finite 1-D array")
    if level_units is not None:
        try:
            if axis == "depth":
                converted, _ = convert_depth_coordinates(
                    values,
                    unit=level_units,
                    depth_positive=model.provenance.depth_positive,
                )
            else:
                converted, _ = convert_period_coordinates(values, unit=level_units)
        except DataValidationError as exc:
            raise ReferenceError(f"{context}: {exc}") from exc
        return converted
    native = np.asarray(model.level_values, dtype=np.float64)
    tolerance = 1e-9 * max(1.0, float(np.max(np.abs(native))))
    if values.size == native.size and np.allclose(values, native, rtol=0.0, atol=tolerance):
        return values
    raise ReferenceError(
        f"{context}: reference level units are not declared; set reference.level_units "
        f"or provide levels already in the model's native {axis} units"
    )


def _match_levels_to_model(model: SeismicModel, levels: np.ndarray, context: str) -> tuple[tuple[float, ...], np.ndarray]:
    native = model.level_values
    if native is None:
        raise ReferenceError(f"{context}: per-level values require a model with a depth/period axis")
    native = np.asarray(native, dtype=np.float64)
    ordered = np.argsort(levels, kind="stable")
    sorted_levels = np.asarray(levels, dtype=np.float64)[ordered]
    tolerance = 1e-9 * max(1.0, float(np.max(np.abs(native))))
    if sorted_levels.size != native.size:
        raise ReferenceError(
            f"{context}: reference levels ({sorted_levels.size}) do not match "
            f"the model's {native.size} native {model.level_axis} levels"
        )
    if np.any(np.diff(sorted_levels) <= tolerance):
        raise ReferenceError(f"{context}: reference levels contain duplicates")
    if not np.allclose(sorted_levels, native, rtol=0.0, atol=tolerance):
        raise ReferenceError(
            f"{context}: reference levels do not match the model's native "
            f"{model.level_axis} levels"
        )
    # The profile uses the model's canonical native levels (not the submitted order).
    return tuple(float(item) for item in native), ordered


def _convert_values(
    model: SeismicModel, variable: str, values: np.ndarray, units: str, context: str
) -> tuple[np.ndarray, str]:
    metadata = model.variable_metadata(variable)
    if metadata.representation not in {"absolute", "relative"}:
        raise ReferenceError(
            f"{context}: reference speed requires an absolute/relative velocity variable, "
            f"but {variable!r} is {metadata.representation!r}"
        )
    target_units = "km/s" if metadata.representation == "relative" else metadata.units
    if unit_category(units) != "velocity":
        raise ReferenceError(
            f"{context}: reference value unit {units!r} is not a velocity unit "
            f"(expected convertible to {target_units!r})"
        )
    try:
        converted, conversion = convert_variable_values(values, units, "absolute")
    except UnitError as exc:
        raise ReferenceError(f"{context}: {exc}") from exc
    if conversion.category != "velocity":
        raise ReferenceError(
            f"{context}: reference unit {units!r} is not a velocity unit"
        )
    if conversion.canonical != target_units:
        raise ReferenceError(
            f"{context}: reference value unit {units!r} converts to {conversion.canonical!r}, "
            f"but the target variable uses {target_units!r}"
        )
    return np.asarray(converted, dtype=np.float64), target_units



def _profile_from_converted(
    model: SeismicModel,
    variable: str,
    *,
    raw_levels: np.ndarray | None,
    level_units: str | None,
    raw_values: np.ndarray,
    value_units: str,
    context: str,
    integration_algorithm: str,
    notes: tuple[str, ...],
    region_requested: str,
) -> ReferenceProfile:
    level_axis = _level_axis_name(model)
    native = model.level_values
    ordered: np.ndarray | None = None
    levels: tuple[float, ...] | None = None
    values = np.asarray(raw_values, dtype=np.float64)
    if values.ndim != 1 or values.size == 0 or not np.all(np.isfinite(values)):
        raise ReferenceError(f"{context}: reference values must be a finite non-empty 1-D array")
    if level_axis is None:
        if raw_levels is not None:
            raise ReferenceError(f"{context}: a level column is not valid for a model without depth/period")
        if values.size != 1:
            raise ReferenceError(f"{context}: a 2-D model needs one scalar reference value")
        levels = None
    elif raw_levels is None:
        if values.size == 1:
            levels = None  # scalar reference applied to all native levels
        elif native is not None and values.size == native.size:
            levels = tuple(float(item) for item in native)
        else:
            raise ReferenceError(
                f"{context}: value count ({values.size}) does not match the model's "
                f"{native.size if native is not None else 0} native levels and no level column was found"
            )
    else:
        converted_levels = _convert_levels(model, raw_levels, level_units, context)
        if converted_levels.size != values.size:
            raise ReferenceError(
                f"{context}: number of levels ({converted_levels.size}) does not match values ({values.size})"
            )
        levels, ordered = _match_levels_to_model(model, converted_levels, context)
        values = values[ordered]
    converted, target_units = _convert_values(model, variable, values, value_units, context)
    if not np.all(np.isfinite(converted)):
        raise ReferenceError(f"{context}: reference values must be finite")
    return ReferenceProfile(
        model_id=model.id,
        variable=variable,
        units=target_units,
        method="explicit",
        weighting="explicit",
        region_requested=region_requested,
        region_used="explicit",
        region_reason=context,
        levels=levels,
        values=tuple(float(item) for item in converted),
        areas_m2=None,
        integration_algorithm=integration_algorithm,
        notes=notes,
    )


def _load_table(
    model: SeismicModel,
    variable: str,
    settings: Any,
    path: Path,
) -> ReferenceProfile:
    context = "external reference table"
    if settings.units is None:
        raise ReferenceError(
            f"{context} {path.name}: declare reference.units (for example 'km/s'); "
            "units are never guessed from a file name"
        )
    try:
        info = inspect_table(path)
    except DataValidationError as exc:
        raise ReferenceError(f"{context} {path.name}: {exc}") from exc
    columns = list(info["columns"])
    delimiter = str(info["delimiter"])
    candidates = _candidate_value_names(variable, settings.variable)
    level_axis = _level_axis_name(model)
    raw_levels = None
    if info["header"]:
        value_column = _find_named(columns, candidates)
        if value_column is None:
            raise ReferenceError(
                f"{context} {path.name}: no value column matching {candidates!r}; "
                f"available columns: {columns!r}"
            )
        level_column = next(
            (
                column
                for column in columns
                if _canonical_coordinate(str(column)) == level_axis
            ),
            None,
        )
        mapping: dict[str, str] = {str(value_column): "reference"}
        if level_column is not None:
            mapping[str(level_column)] = str(level_axis)
        try:
            table = read_table_file(
                path,
                header=True,
                delimiter=delimiter,
                columns=mapping,
                comment="#",
                allow_text=False,
            )
        except DataValidationError as exc:
            raise ReferenceError(f"{context} {path.name}: {exc}") from exc
        if level_column is not None:
            assert level_axis is not None
            raw_levels = np.asarray(table.columns[level_axis], dtype=np.float64)
    else:
        width = len(columns)
        if width == 2:
            if level_axis is None:
                raise ReferenceError(f"{context} {path.name}: level column given for a 2-D model")
            value_column = str(columns[1])
            try:
                table = read_table_file(
                    path,
                    header=False,
                    delimiter=delimiter,
                    columns=[str(level_axis), "reference"],
                    comment="#",
                    allow_text=False,
                )
            except DataValidationError as exc:
                raise ReferenceError(f"{context} {path.name}: {exc}") from exc
            raw_levels = np.asarray(table.columns[level_axis], dtype=np.float64)
        elif width == 1:
            value_column = str(columns[0])
            try:
                table = read_table_file(
                    path,
                    header=False,
                    delimiter=delimiter,
                    columns=["reference"],
                    comment="#",
                    allow_text=False,
                )
            except DataValidationError as exc:
                raise ReferenceError(f"{context} {path.name}: {exc}") from exc
        else:
            raise ReferenceError(
                f"{context} {path.name}: a headerless reference table must have one value column "
                "(native-level order) or two columns (level, value)"
            )
    summary = hashlib.sha256(path.read_bytes()).hexdigest()
    detail = f"external reference file {path.name}, column {value_column!r}, sha256 {summary}"
    return _profile_from_converted(
        model,
        variable,
        raw_levels=raw_levels,
        level_units=settings.level_units,
        raw_values=np.asarray(table.columns["reference"], dtype=np.float64),
        value_units=settings.units,
        context=context,
        integration_algorithm="explicit_external_file",
        notes=(detail,),
        region_requested=settings.region,
    )


def _read_netcdf_variable(
    path: Path,
    model: SeismicModel,
    variable: str,
    settings: Any,
    *,
    embedded: bool,
) -> ReferenceProfile:
    context = "embedded reference variable" if embedded else "external reference NetCDF"
    try:
        dataset = xr.open_dataset(path, engine="netcdf4")
    except Exception as exc:
        raise ReferenceError(f"{context} {path.name}: cannot open NetCDF: {exc}") from exc
    try:
        names = list(dataset.data_vars)
        candidates = _candidate_value_names(variable, settings.variable)
        value_name = _find_named(names, candidates)
        if value_name is None:
            raise ReferenceError(
                f"{context} {path.name}: no reference variable matching {candidates!r}; "
                f"available data variables: {names!r}"
            )
        data = dataset[value_name]
        if data.ndim > 1:
            raise ReferenceError(
                f"{context} {path.name}: reference variable {value_name!r} must be 1-D or scalar, "
                f"got dims {data.dims!r}"
            )
        units = settings.units or data.attrs.get("units")
        if units is None:
            raise ReferenceError(
                f"{context} {path.name}: variable {value_name!r} has no units attribute; "
                "set reference.units explicitly"
            )
        values = np.asarray(data.values, dtype=np.float64).reshape(-1)
        raw_levels: np.ndarray | None = None
        level_units = settings.level_units
        if data.ndim == 1:
            dim = str(data.dims[0])
            if dim not in dataset.coords:
                raise ReferenceError(
                    f"{context} {path.name}: reference variable dimension {dim!r} has no coordinate"
                )
            coordinate = dataset.coords[dim]
            raw_levels = np.asarray(coordinate.values, dtype=np.float64)
            if level_units is None:
                level_units = coordinate.attrs.get("units")
        elif data.ndim == 0:
            raw_levels = None
        return _profile_from_converted(
            model,
            variable,
            raw_levels=raw_levels,
            level_units=level_units,
            raw_values=values,
            value_units=str(units),
            context=context,
            integration_algorithm="explicit_embedded_variable" if embedded else "explicit_external_netcdf",
            notes=(f"{context}: {value_name!r} from {path.name}",),
            region_requested=settings.region,
        )
    finally:
        dataset.close()


def _load_embedded(model: SeismicModel, variable: str, settings: Any) -> ReferenceProfile:
    if model.level_axis not in {"depth", "period"}:
        raise ReferenceError("embedded reference variable requires a depth/period grid model")
    paths: list[Path] = []
    for source in model.provenance.sources:
        path = Path(source.path)
        if path.suffix.lower() in {".nc", ".cdf", ".grd", ".nc4"}:
            paths.append(path)
    if not paths:
        raise ReferenceError(
            "embedded reference.variable is only supported for NetCDF model sources "
            "(a table cannot carry a separate 1-D reference variable)"
        )
    # Common single-file case.  A multi-file model can still work if the files
    # contain the same level-conforming reference variable; try each and require
    # full coverage rather than silently dropping a level.
    matches: list[ReferenceProfile] = []
    errors: list[str] = []
    for path in paths:
        try:
            matches.append(_read_netcdf_variable(path, model, variable, settings, embedded=True))
        except ReferenceError as exc:
            errors.append(str(exc))
    if not matches:
        message = errors[0] if errors else "no matching embedded reference variable"
        raise ReferenceError(message)
    first = matches[0]
    if len(matches) > 1:
        # Merge per-level fragments only when they agree and cover every native
        # level exactly.  This keeps multi-file models deterministic.
        native = np.asarray(model.level_values, dtype=np.float64)
        combined: dict[float, float] = {}
        for match in matches:
            assert match.levels is not None
            for level, value in zip(match.levels, match.values, strict=True):
                key = round(float(level), 9)
                if key in combined and not np.isclose(combined[key], value, rtol=0, atol=1e-12):
                    raise ReferenceError(
                        f"embedded reference variable in {model.id!r} has conflicting values at level {level}"
                    )
                combined[key] = float(value)
        if len(combined) != native.size:
            raise ReferenceError(
                "embedded reference variables across model source files do not cover every native level"
            )
        for level in native:
            if round(float(level), 9) not in combined:
                raise ReferenceError(
                    f"embedded reference variables across model source files miss level {level}"
                )
        first = ReferenceProfile(
            model_id=first.model_id,
            variable=first.variable,
            units=first.units,
            method=first.method,
            weighting=first.weighting,
            region_requested=first.region_requested,
            region_used=first.region_used,
            region_reason=first.region_reason,
            levels=tuple(float(level) for level in native),
            values=tuple(combined[round(float(level), 9)] for level in native),
            areas_m2=None,
            integration_algorithm=first.integration_algorithm,
            notes=tuple(dict.fromkeys(item for match in matches for item in match.notes)),
        )
    return first


def load_explicit_reference_profile(
    model: SeismicModel,
    variable: str,
    settings: Any,
    base_dir: Path | None,
) -> ReferenceProfile:
    """Load an explicit file/embedded reference profile (not inline values)."""

    if variable not in model.variable_names:
        raise ReferenceError(f"unknown model variable {variable!r}")
    directory = base_dir if base_dir is not None else Path.cwd()
    if settings.path is not None:
        try:
            path = resolve_data_path(directory, settings.path)
        except DataValidationError as exc:
            raise ReferenceError(f"reference.path: {exc}") from exc
        if path.suffix.lower() in {".nc", ".cdf", ".grd", ".nc4"}:
            return _read_netcdf_variable(path, model, variable, settings, embedded=False)
        return _load_table(model, variable, settings, path)
    if settings.variable is not None:
        return _load_embedded(model, variable, settings)
    raise ReferenceError("internal: no explicit reference source")


__all__ = ["load_explicit_reference_profile"]
