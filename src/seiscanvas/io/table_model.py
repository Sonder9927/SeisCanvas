"""Table → SeismicModel adapter (single file and explicit multi-file levels)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xarray as xr

from seiscanvas.core.coordinates import unwrap_longitudes
from seiscanvas.core.errors import DataValidationError, TopologyError
from seiscanvas.core.model import (
    VALID_MASK_VAR,
    GridTopology,
    ModelProvenance,
    SeismicModel,
    SourceRecord,
    VariableMetadata,
)
from seiscanvas.io.build import (
    axis_is_uniform,
    convert_depth_coordinates,
    convert_horizontal_coordinates,
    convert_period_coordinates,
    convert_variable_array,
    resolve_data_path,
    source_record,
)
from seiscanvas.io.tables import TableColumns, read_table_file
from seiscanvas.project.schema import ModelSettings


@dataclass(frozen=True, slots=True)
class _TableSource:
    entry_path: str
    path: Path
    columns: dict[str, np.ndarray]
    line_numbers: tuple[int, ...]
    row_start: int
    row_end: int
    override_axis: str | None
    override_raw: float | None


def _effective_units(settings: ModelSettings, name: str) -> str | None:
    override = settings.variables.get(name)
    if override is not None and override.units is not None:
        return override.units
    return settings.units.get(name)


def _effective_representation(settings: ModelSettings, name: str) -> str:
    override = settings.variables.get(name)
    if override is not None and override.representation is not None:
        return override.representation
    return settings.representation


def _effective_quantity(settings: ModelSettings, name: str) -> str | None:
    override = settings.variables.get(name)
    if override is not None and override.quantity is not None:
        return override.quantity
    return settings.quantity


def _rows_equal(columns: dict[str, np.ndarray], names: list[str], left: int, right: int) -> bool:
    for name in names:
        a = columns[name][left]
        b = columns[name][right]
        if isinstance(a, (bool, np.bool_)):
            if bool(a) != bool(b):
                return False
            continue
        a_float = float(a)
        b_float = float(b)
        if math.isnan(a_float) and math.isnan(b_float):
            continue
        if a_float != b_float:
            return False
    return True


def _dedupe_coordinates(
    columns: dict[str, np.ndarray],
    coordinate_names: list[str],
    value_names: list[str],
) -> tuple[dict[str, np.ndarray], int, list[tuple[int, int]]]:
    """Collapse byte-identical duplicate nodes; reject any conflicting duplicate."""

    first: dict[tuple[float, ...], int] = {}
    kept: list[int] = []
    duplicates: list[tuple[int, int]] = []
    for index in range(len(next(iter(columns.values())))):
        key = tuple(float(columns[name][index]) for name in coordinate_names)
        if key in first:
            previous = first[key]
            if not _rows_equal(columns, value_names, previous, index):
                labels = ", ".join(
                    f"{name}={value!r}" for name, value in zip(coordinate_names, key, strict=True)
                )
                raise DataValidationError(
                    "duplicate coordinates with conflicting values at "
                    f"{labels} (rows {previous} and {index}); refusing to average conflicts"
                )
            duplicates.append((previous, index))
            continue
        first[key] = index
        kept.append(index)
    filtered = {name: values[np.asarray(kept, dtype=int)] for name, values in columns.items()}
    return filtered, len(duplicates), duplicates


def _source_table(
    entry_path: str,
    path: Path,
    line_numbers: tuple[int, ...],
    columns: dict[str, np.ndarray],
    row_start: int,
    row_end: int,
    override_axis: str | None,
    override_raw: float | None,
) -> _TableSource:
    return _TableSource(
        entry_path=entry_path,
        path=path,
        columns=columns,
        line_numbers=line_numbers,
        row_start=row_start,
        row_end=row_end,
        override_axis=override_axis,
        override_raw=override_raw,
    )


def load_table_model(settings: ModelSettings, base_dir: Path) -> SeismicModel:
    """Read one model from CSV/whitespace tables and build the unified model."""

    if settings.axis_map or settings.variable_map:
        raise DataValidationError("axis_map/variable_map apply to NetCDF models, not tables")
    entries = (
        [(settings.path, None, None)]
        if settings.path is not None
        else [
            (
                entry.path,
                "period"
                if entry.period is not None
                else "depth"
                if entry.depth is not None
                else None,
                entry.period if entry.period is not None else entry.depth,
            )
            for entry in settings.files
        ]
    )
    sources: list[_TableSource] = []
    columns_sets: list[tuple[str, ...]] = []
    combined_columns: dict[str, list[np.ndarray]] = {}
    row_start = 0
    for raw_path, override_axis, override_value in entries:
        assert raw_path is not None
        path = resolve_data_path(base_dir, raw_path)
        table: TableColumns = read_table_file(
            path,
            header=settings.header,
            delimiter=settings.delimiter,
            columns=settings.columns,
            comment=settings.comment,
            missing_values=settings.missing_values,
        )
        columns = dict(table.columns)
        if override_axis is not None:
            assert override_value is not None
            if not math.isfinite(float(override_value)):
                raise DataValidationError(f"file level for {raw_path!r} must be a finite number")
            if override_axis in columns:
                existing = np.asarray(columns[override_axis], dtype=np.float64)
                tolerance = 1e-9 * max(1.0, abs(float(override_value)))
                if np.isnan(existing).any() or not np.allclose(
                    existing, float(override_value), rtol=0, atol=tolerance
                ):
                    raise DataValidationError(
                        f"{path}: the {override_axis} column disagrees with the explicit "
                        f"file level {override_value!r}"
                    )
            else:
                columns[override_axis] = np.full(
                    len(table.line_numbers), float(override_value), dtype=np.float64
                )
        columns_sets.append(tuple(sorted(columns)))
        n_rows = len(table.line_numbers)
        sources.append(
            _TableSource(
                entry_path=raw_path,
                path=path,
                columns=columns,
                line_numbers=table.line_numbers,
                row_start=row_start,
                row_end=row_start + n_rows,
                override_axis=override_axis,
                override_raw=float(override_value) if override_value is not None else None,
            )
        )
        row_start += n_rows
        for name, values in columns.items():
            combined_columns.setdefault(name, []).append(np.asarray(values))

    if len(set(columns_sets)) != 1:
        raise DataValidationError(
            "multi-file model requires the same columns in every file; found " + repr(columns_sets)
        )
    columns = {name: np.concatenate(parts) for name, parts in combined_columns.items()}
    n_rows = next(iter(columns.values())).shape[0]
    if n_rows == 0:  # pragma: no cover - read_table_file rejects empty files
        raise DataValidationError("table model has no data rows")

    if "longitude" not in columns or "latitude" not in columns:
        raise DataValidationError("model table requires mapped longitude and latitude columns")
    axes_present = [axis for axis in ("depth", "period") if axis in columns]
    if len(axes_present) > 1:
        raise DataValidationError(
            "Stage 1 supports a 2-D model or one depth/period level axis, not both"
        )
    level_axis = axes_present[0] if axes_present else None
    variable_names = [
        name
        for name in columns
        if name not in {"longitude", "latitude", "depth", "period", VALID_MASK_VAR}
    ]
    if not variable_names:
        raise DataValidationError("model table has no value columns besides coordinates")
    unknown_overrides = sorted(set(settings.variables) - set(variable_names))
    if unknown_overrides:
        raise DataValidationError(
            f"variables overrides refer to unknown model variables: {unknown_overrides!r}"
        )
    allowed_units = set(variable_names) | {"longitude", "latitude", "depth", "period"}
    unknown_units = sorted(set(settings.units) - allowed_units)
    if unknown_units:
        raise DataValidationError(f"units refers to unknown fields: {unknown_units!r}")

    lon, lat, transformations = convert_horizontal_coordinates(
        columns["longitude"], columns["latitude"], crs_string=settings.crs, units=settings.units
    )
    try:
        lon, (lon_min, lon_max) = unwrap_longitudes(lon)
    except TopologyError as exc:
        raise DataValidationError(str(exc)) from exc
    if not np.all((lat >= -90) & (lat <= 90)):
        raise DataValidationError("latitude coordinates must be within [-90, 90]")
    columns["longitude"] = lon
    columns["latitude"] = lat
    branch = (lon_min, lon_max)
    transformations = list(transformations)
    transformations.append(f"longitude branch: [{lon_min}, {lon_max}]")

    if level_axis == "depth":
        unit = _effective_units(settings, "depth")
        if unit is None:
            raise DataValidationError("units.depth is required for a depth model")
        depth, depth_transforms = convert_depth_coordinates(
            columns["depth"], unit=unit, depth_positive=settings.depth_positive
        )
        columns["depth"] = depth
        transformations.extend(depth_transforms)
    elif level_axis == "period":
        unit = _effective_units(settings, "period")
        if unit is None:
            raise DataValidationError("units.period is required for a period model")
        period, period_transforms = convert_period_coordinates(columns["period"], unit=unit)
        columns["period"] = period
        transformations.extend(period_transforms)

    metadata: dict[str, VariableMetadata] = {}
    for name in variable_names:
        unit = _effective_units(settings, name)
        if unit is None:
            raise DataValidationError(f"units.{name} is required for variable {name!r}")
        representation = _effective_representation(settings, name)
        quantity = _effective_quantity(settings, name)
        converted, conversion = convert_variable_array(
            columns[name], unit=unit, representation=representation
        )
        columns[name] = converted
        metadata[name] = VariableMetadata(
            name=name,
            units=conversion.canonical,
            representation=representation,  # type: ignore[arg-type]
            quantity=quantity,
            original_units=unit,
            original_representation=representation,
            conversion=conversion.conversion,
        )
        transformations.append(f"{name}: {conversion.conversion}")

    value_names = (
        [*variable_names, VALID_MASK_VAR] if VALID_MASK_VAR in columns else list(variable_names)
    )
    coordinate_names = ["longitude", "latitude"]
    if level_axis is not None:
        coordinate_names.append(level_axis)
    source_levels: list[float | None] = []
    for source in sources:
        level_value: float | None = None
        if source.override_axis is not None:
            values = columns[source.override_axis][source.row_start : source.row_end]
            if values.size:
                level_value = float(values[0])
                tolerance = 1e-9 * max(1.0, abs(level_value))
                if not np.allclose(values, level_value, rtol=0, atol=tolerance):
                    raise DataValidationError(
                        f"{source.path}: a file declared with a single level contains "
                        "multiple level values after unit conversion"
                    )
        source_levels.append(level_value)
    columns, duplicate_count, duplicates = _dedupe_coordinates(
        columns, coordinate_names, value_names
    )
    n_rows = next(iter(columns.values())).size
    notes: list[str] = []
    if duplicate_count:
        notes.append(
            f"{duplicate_count} byte-identical duplicate rows were collapsed; "
            "conflicting duplicates would have raised an error"
        )
        transformations.append(f"duplicate_identical_rows_collapsed: {duplicate_count}")

    # Map each surviving row back to its source file for SourceRecord level values.
    # Rows were deduplicated after concatenation; attach level metadata only when
    # the source files explicitly declared a level (correctness does not depend on
    # the informational level_value).
    sources_out: list[SourceRecord] = []
    for source, level_value in zip(sources, source_levels, strict=True):
        fingerprint = source_record(
            source.path,
            level_axis=source.override_axis,
            level_value=level_value,
        )
        sources_out.append(fingerprint)

    topology_choice = settings.topology
    unique_counts: list[int] = []
    for name in coordinate_names:
        unique_counts.append(int(np.unique(columns[name]).size))
    is_full_grid = (
        n_rows == int(np.prod(unique_counts)) and n_rows == next(iter(columns.values())).size
    )
    if topology_choice == "auto":
        topology_choice = "grid" if is_full_grid else "scatter"
    if topology_choice == "scatter":
        if level_axis is not None:
            raise DataValidationError(
                "Stage 1 does not support scatter models with a depth/period coordinate; "
                "use a full rectilinear grid (set topology='grid' for missing nodes) "
                "or a 2-D scatter model"
            )
        # Deterministic point order.
        order = np.lexsort((columns["latitude"], columns["longitude"]))
        columns = {name: values[order] for name, values in columns.items()}
        dims = ("point",)
        coords = {
            "longitude": ("point", columns["longitude"]),
            "latitude": ("point", columns["latitude"]),
        }
        data_vars = {
            name: (dims, columns[name].astype(np.float64, copy=True)) for name in variable_names
        }
        if VALID_MASK_VAR in columns:
            data_vars[VALID_MASK_VAR] = (dims, columns[VALID_MASK_VAR].astype(bool, copy=True))
        dataset = xr.Dataset(data_vars=data_vars, coords=coords, attrs={})
        topology = GridTopology(
            kind="scattered",
            dims=("point",),
            coordinate_axes=("longitude", "latitude"),
            level_axis=None,
        )
        notes.append(
            "scattered topology uses Delaunay linear interpolation in the equal-area plane"
        )
    else:
        lon_values = np.unique(columns["longitude"])
        lat_values = np.unique(columns["latitude"])
        if lon_values.size < 2 or lat_values.size < 2:
            raise DataValidationError(
                "a rectilinear grid needs at least two distinct longitude and latitude nodes"
            )
        level_values = None
        if level_axis is not None:
            level_values = np.unique(columns[level_axis])
        dims = tuple(name for name in (level_axis, "latitude", "longitude") if name is not None)
        shape = (
            (level_values.size, lat_values.size, lon_values.size)
            if level_axis is not None
            else (lat_values.size, lon_values.size)
        )
        lon_index = {float(value): index for index, value in enumerate(lon_values)}
        lat_index = {float(value): index for index, value in enumerate(lat_values)}
        level_index = (
            {float(value): index for index, value in enumerate(level_values)}
            if level_values is not None
            else None
        )
        data_vars = {
            name: (dims, np.full(shape, np.nan, dtype=np.float64)) for name in variable_names
        }
        has_mask = VALID_MASK_VAR in columns
        if has_mask:
            data_vars[VALID_MASK_VAR] = (dims, np.zeros(shape, dtype=bool))
        for row in range(columns["longitude"].size):
            i = lon_index[float(columns["longitude"][row])]
            j = lat_index[float(columns["latitude"][row])]
            if level_index is not None:
                assert level_axis is not None
                k = level_index[float(columns[level_axis][row])]
                index = (k, j, i)
            else:
                index = (j, i)
            for name in variable_names:
                data_vars[name][1][index] = columns[name][row]
            if has_mask:
                data_vars[VALID_MASK_VAR][1][index] = bool(columns[VALID_MASK_VAR][row])
        coords: dict[str, object] = {
            "latitude": lat_values,
            "longitude": lon_values,
        }
        if level_axis is not None:
            coords[level_axis] = level_values
        dataset = xr.Dataset(data_vars=data_vars, coords=coords, attrs={})
        uniform = axis_is_uniform(lon_values) and axis_is_uniform(lat_values)
        if level_values is not None:
            uniform = uniform and axis_is_uniform(level_values)
        topology = GridTopology(
            kind="regular_grid" if uniform else "rectilinear_grid",
            dims=dims,
            coordinate_axes=dims,
            level_axis=level_axis,
        )
        if not is_full_grid:
            notes.append(
                f"missing grid nodes were left as NaN ({n_rows} of {int(np.prod(unique_counts))} "
                "Cartesian nodes present)"
            )
        notes.append("rows were reordered onto sorted rectilinear coordinate axes")

    provenance = ModelProvenance(
        sources=tuple(sources_out),
        config=settings.model_dump(mode="json"),
        variables=metadata,
        longitude_branch=branch,
        transformations=tuple(transformations),
        notes=tuple(notes),
        source_crs=settings.crs,
        depth_positive=settings.depth_positive,
        depth_datum=settings.depth_datum,
        source_attrs={},
    )
    return SeismicModel(
        id=settings.id,
        name=settings.name,
        dataset=dataset,
        topology=topology,
        provenance=provenance,
    )
