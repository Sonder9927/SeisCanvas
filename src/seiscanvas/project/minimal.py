"""Resolution of intentionally minimal SeisCanvas project documents.

The input document is still the normal v1 schema: this module never introduces
another project format.  It only fills fields the user intentionally omitted,
either from deterministic path rules or from explicit scientific metadata in
the referenced data.  Scientific meaning that cannot be established safely is
recorded in ``ModelSettings.resolution_errors`` and that model is not loaded by
the best-effort Web loader.  The strict CLI validation still fails on it.
"""

from __future__ import annotations

import copy
import hashlib
import math
import re
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from seiscanvas.core.errors import DataValidationError
from seiscanvas.project.schema import ProjectConfig

_NETCDF_SUFFIXES = {".nc", ".nc4", ".cdf"}
_GRID_SUFFIXES = {".grd"}
_TABLE_SUFFIXES = {".csv", ".tsv", ".txt", ".dat", ".xyz", ".asc"}
_STANDARD_COLUMNS = {
    "longitude": "longitude",
    "lon": "longitude",
    "long": "longitude",
    "latitude": "latitude",
    "lat": "latitude",
    "depth": "depth",
    "dep": "depth",
    "period": "period",
    "per": "period",
}
_NONSTANDARD_COORDINATE_HEADERS = {"x", "y", "z", "stlo", "stla"}
_REPRESENTATIONS = {"absolute", "relative", "unknown"}
_AXIS_METADATA = {
    "longitude": ({"longitude"}, "X", "longitude"),
    "latitude": ({"latitude"}, "Y", "latitude"),
    "depth": ({"depth", "height"}, "Z", "depth"),
    "period": ({"period"}, "T", "period"),
}


def _append_error(model: dict[str, Any], message: str) -> None:
    current = model.get("resolution_errors", ())
    if isinstance(current, str):
        current = (current,)
    errors = list(current or ())
    if message not in errors:
        errors.append(message)
    model["resolution_errors"] = tuple(errors)


def _file_from_model(model: Mapping[str, Any]) -> str | None:
    path = model.get("path")
    if isinstance(path, str) and path:
        return path
    files = model.get("files")
    if isinstance(files, list):
        for entry in files:
            if isinstance(entry, Mapping) and isinstance(entry.get("path"), str):
                return str(entry["path"])
    return None


def _source_stem(value: str | None) -> str:
    if not value:
        return "model"
    return Path(value).stem or "model"


def _slug(value: str) -> str:
    text = re.sub(r"[\s/\\:]+", "-", value.strip()).strip("-.")
    return text or "model"


def _path_from_base(base_dir: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else base_dir / path


def _infer_format(path: Path) -> tuple[str | None, str | None]:
    suffix = path.suffix.lower()
    if suffix in _NETCDF_SUFFIXES:
        return "netcdf", None
    if suffix in _GRID_SUFFIXES:
        return "gmt_grd", None
    if suffix in _TABLE_SUFFIXES:
        return "table", None
    try:
        with path.open("rb") as handle:
            head = handle.read(512)
    except OSError as exc:
        return None, f"cannot inspect {path}: {exc}"
    if head.startswith(b"\x89HDF") or head.startswith((b"CDF\x01", b"CDF\x02")):
        return "netcdf", None
    if b"\x00" not in head:
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if any(separator in head for separator in (b",", b"\t", b";", b" ")):
                return "table", None
    return None, (
        f"cannot determine model format from {path}; add format = "
        "'table' | 'netcdf' | 'gmt_grd'"
    )



def _assign_structural_defaults(
    document: dict[str, Any], *, base_dir: Path, source_name: str | None
) -> dict[str, Any]:
    notes: dict[str, Any] = {"auto_view": False, "auto_region": False, "messages": []}
    raw_models = document.get("models", [])
    raw_layers = document.get("layers", [])
    if not isinstance(raw_models, list) or not isinstance(raw_layers, list):
        return notes
    models = [item for item in raw_models if isinstance(item, dict)]
    layers = [item for item in raw_layers if isinstance(item, dict)]

    had_version = "version" in document
    minimal_document = not had_version
    if minimal_document:
        document["version"] = 1

    project = document.get("project")
    if project is None and "project" not in document:
        project = {}
        document["project"] = project
    if isinstance(project, dict) and "name" not in project:
        project["name"] = Path(source_name).stem if source_name else "Untitled"

    had_region = isinstance(document.get("map"), dict) and "region" in document["map"]
    had_view = "view" in document
    # A legacy-complete document is the original, fully explicit project
    # surface: v1 declared, an explicit view table, and an explicit map region.
    # This compatibility switch deliberately does NOT inspect model id/name:
    # adding labels to a minimal shorthand can never disable science validation.
    legacy_complete = bool(had_version and had_view and had_region and models)
    model_flags = [not legacy_complete for _ in models]
    notes["legacy_complete"] = legacy_complete

    explicit_ids = {
        str(item["id"])
        for item in [*models, *layers]
        if isinstance(item.get("id"), str) and item.get("id")
    }
    used = set(explicit_ids)
    model_bases: list[str] = []
    model_paths: list[str] = []
    for item in models:
        first = _file_from_model(item)
        model_paths.append(first or "")
        model_bases.append(_slug(_source_stem(first) if first else str(item.get("name") or "model")))
    # Count all bases (including existing IDs) so a duplicate stem always gets a
    # deterministic path-hash suffix instead of order-dependent IDs.
    all_model_bases = [str(item.get("id") or base) for item, base in zip(models, model_bases, strict=True)]
    base_counts = Counter(all_model_bases)
    for item, base, path in zip(models, model_bases, model_paths, strict=True):
        if "id" in item:
            continue
        candidate = base
        if candidate in used or base_counts[base] > 1:
            digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:8]
            candidate = f"{base}-{digest}"
        suffix = 2
        while candidate in used:
            candidate = f"{base}-{suffix}"
            suffix += 1
        item["id"] = candidate
        used.add(candidate)

    for item, _flag in zip(models, model_flags, strict=True):
        if "name" not in item:
            first = _file_from_model(item)
            item["name"] = _source_stem(first) if first else str(item["id"])

    layer_bases: list[str] = []
    layer_paths: list[str] = []
    for item in layers:
        path = item.get("path") if isinstance(item.get("path"), str) else None
        layer_bases.append(
            _slug(f"{item.get('type') or 'layer'}-{_source_stem(path)}" if path else str(item.get("type") or "layer"))
        )
        layer_paths.append(path or "")
    all_layer_bases = [str(item.get("id") or base) for item, base in zip(layers, layer_bases, strict=True)]
    layer_counts = Counter(all_layer_bases)
    for item, base, path in zip(layers, layer_bases, layer_paths, strict=True):
        if "id" in item:
            continue
        candidate = base
        if candidate in used or layer_counts[base] > 1:
            digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:8]
            candidate = f"{base}-{digest}"
        suffix = 2
        while candidate in used:
            candidate = f"{base}-{suffix}"
            suffix += 1
        item["id"] = candidate
        used.add(candidate)

    mask = document.get("mask")
    if isinstance(mask, dict) and mask.get("method") == "station_hull" and not mask.get("stations"):
        station_layers = [item for item in layers if item.get("type") == "station"]
        if len(station_layers) == 1:
            mask["stations"] = station_layers[0].get("id")
            notes["messages"].append(
                f"mask.stations={mask['stations']!r} from the sole station layer"
            )

    seen_paths: dict[str, str] = {}
    for item, flag in zip(models, model_flags, strict=True):
        first = _file_from_model(item)
        if flag:
            if first is not None:
                if first in seen_paths and seen_paths[first] != str(item["id"]):
                    _append_error(
                        item,
                        f"duplicate model path {first!r} (already used by model "
                        f"{seen_paths[first]!r}); remove the duplicate or use a distinct path",
                    )
                else:
                    seen_paths[first] = str(item["id"])
            if "format" not in item:
                path = _path_from_base(base_dir, first) if first is not None else None
                fmt: str | None = None
                reason: str | None = None
                if path is None:
                    reason = "no model path is available to determine format; add format"
                else:
                    fmt, reason = _infer_format(path)
                if fmt is None:
                    _append_error(item, reason or "cannot determine model format; add format")
                else:
                    item["format"] = fmt
            _resolve_minimal_model(
                item, base_dir=base_dir, format_hint=item.get("format", "table")
            )
        else:
            # Legacy-complete documents keep the old defaults for fields they
            # omit.  Only the safe header/delimiter inspection is shared.
            if item.get("format") == "table":
                _resolve_table_defaults(item, base_dir=base_dir, strict=False)
    notes["auto_view"] = not had_view and bool(models)
    notes["auto_region"] = not had_region and bool(models)
    notes["minimal_document"] = minimal_document
    return notes


def _resolve_minimal_model(
    model: dict[str, Any], *, base_dir: Path, format_hint: Any
) -> None:
    if format_hint == "table":
        _resolve_table_defaults(model, base_dir=base_dir, strict=True)
    elif format_hint in {"netcdf", "gmt_grd"}:
        _resolve_netcdf_defaults(model, base_dir=base_dir)



def _table_roles(columns: Any) -> set[str]:
    from seiscanvas.io.tables import _canonical_coordinate

    if isinstance(columns, dict):
        raw_roles = [str(value).strip() for value in columns.values()]
    elif isinstance(columns, (list, tuple)):
        raw_roles = [str(value).strip() for value in columns]
    else:
        return set()
    roles: set[str] = set()
    for role in raw_roles:
        if role in {"ignore", "_", "-", ""}:
            continue
        roles.add(_canonical_coordinate(role) or role)
    return roles


def _resolve_table_defaults(model: dict[str, Any], *, base_dir: Path, strict: bool) -> None:
    first = _file_from_model(model)
    if first is None:
        return
    path = _path_from_base(base_dir, first)
    if not path.exists():
        # Let load_model report its established "data file does not exist"
        # diagnostic; there is no layout to inspect.
        return
    if "header" not in model or "delimiter" not in model:
        try:
            from seiscanvas.io.inspect import inspect_table

            preview = inspect_table(path)
        except Exception as exc:  # clear diagnostic; loading is still the final authority
            _append_error(model, f"cannot determine table header/delimiter: {exc}")
        else:
            if "header" not in model:
                model["header"] = bool(preview["header"])
            if "delimiter" not in model:
                model["delimiter"] = str(preview["delimiter"])
    if not strict:
        # Legacy/full explicit model blocks keep their existing column rules;
        # only an omitted delimiter/header is safely inspected.
        return
    # Only a strictly standard coordinate header is auto-mapped.  Aliases such
    # as x/y/z/stlo/stla are useful suggestions but are not accepted as proof
    # of coordinate meaning for a minimal config.
    if "columns" not in model:
        if model.get("header") is not True:
            _append_error(
                model,
                "table columns are ambiguous: a headerless table requires an explicit "
                "columns = [longitude, latitude, ...] list",
            )
        else:
            try:
                from seiscanvas.io.inspect import inspect_table

                labels = list(inspect_table(path)["columns"])
            except Exception:
                labels = []
            mapping: dict[str, str] = {}
            missing: list[str] = []
            ambiguous: list[str] = []
            for label in labels:
                lower = str(label).strip().lower()
                canonical = _STANDARD_COLUMNS.get(lower)
                if canonical is not None:
                    mapping[label] = canonical
                elif lower in _NONSTANDARD_COORDINATE_HEADERS:
                    ambiguous.append(label)
                else:
                    mapping[label] = label
            if "longitude" not in mapping.values():
                missing.append("longitude")
            if "latitude" not in mapping.values():
                missing.append("latitude")
            if ambiguous:
                _append_error(
                    model,
                    "non-standard coordinate columns "
                    f"{ambiguous!r} are not auto-mapped; add columns = {{ {ambiguous[0]} = \"longitude\" | "
                    "\"latitude\" | \"depth\", ... }} after confirming their meaning",
                )
            if missing:
                _append_error(
                    model,
                    f"cannot identify standard {missing!r} columns from header {labels!r}; "
                    "add an explicit columns mapping after confirming coordinate meaning",
                )
            if not ambiguous and not missing:
                model["columns"] = mapping
    if "crs" not in model:
        _append_error(
            model,
            "crs is not declared; after confirming the coordinate reference system set "
            "crs = 'EPSG:4326' (or the correct CRS) because a table header alone does not establish it",
        )
    roles = _table_roles(model.get("columns"))
    if "depth" in roles and "depth_positive" not in model:
        _append_error(
            model,
            "depth_positive is not declared; after confirming the depth convention set "
            "depth_positive = 'down' or 'up' because the header does not establish the sign",
        )
    if "representation" not in model:
        from seiscanvas.core.units import classify_unit

        units = model.get("units") if isinstance(model.get("units"), dict) else {}
        variables = model.get("variables") if isinstance(model.get("variables"), dict) else {}
        for name, unit in units.items():
            if name in {"longitude", "latitude", "depth", "period"}:
                continue
            override = variables.get(name) if isinstance(variables.get(name), dict) else {}
            found = classify_unit(str(unit))
            if (
                found is not None
                and found[0] in {"velocity", "relative"}
                and "representation" not in override
            ):
                _append_error(
                    model,
                    f"representation is not declared for velocity-like variable {name!r}; set "
                    "representation = 'absolute' or 'relative' after confirming the physical meaning",
                )


def _normalise_angle_unit(value: str) -> str | None:
    from seiscanvas.core.units import classify_unit

    text = value.strip().lower()
    for suffix in ("_east", "_north"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            found = classify_unit(text)
            return "degree" if found is not None and found[0] == "angle" else None
    found = classify_unit(text)
    if found is not None and found[0] == "angle":
        return text
    return None


def _unit_equivalent(left: str, right: str) -> bool:
    from seiscanvas.core.units import classify_unit

    a = classify_unit(left)
    b = classify_unit(right)
    if a is None or b is None:
        return left.strip().lower() == right.strip().lower()
    return a == b


def _read_dataset_crs(dataset: Any) -> str | None:
    for key in ("crs", "CRS", "coordinate_reference_system", "crs_wkt"):
        value = dataset.attrs.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for name in ("spatial_ref", "crs"):
        if name in dataset.variables:
            attrs = dataset[name].attrs
            for key in ("crs_wkt", "crs", "spatial_ref"):
                value = attrs.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return None


def _read_dataset_representation(dataset: Any) -> str | None:
    value = dataset.attrs.get("representation")
    if isinstance(value, str) and value.strip().lower() in _REPRESENTATIONS:
        return value.strip().lower()
    return None


def _model_variable_canonical(
    source_name: str, variable_map: Mapping[str, Any]
) -> str:
    for canonical, source in variable_map.items():
        if source == source_name:
            return str(canonical)
    return source_name


def _resolve_netcdf_defaults(model: dict[str, Any], *, base_dir: Path) -> None:
    first = _file_from_model(model)
    if first is None:
        return
    path = _path_from_base(base_dir, first)
    try:
        import numpy as np
        import xarray as xr

        from seiscanvas.io.netcdf import _resolve_axis
    except Exception:  # pragma: no cover - import error belongs to the loader too
        return
    try:
        with xr.open_dataset(path, engine="netcdf4", decode_cf=True, mask_and_scale=True) as opened:
            dataset = opened.load()
    except Exception as exc:
        _append_error(model, f"cannot read NetCDF metadata from {path}: {exc}")
        return
    try:
        axis_map = model.get("axis_map", {})
        if not isinstance(axis_map, dict):
            axis_map = {}
        try:
            bindings = {
                axis: _resolve_axis(dataset, axis, axis_map)
                for axis in ("longitude", "latitude", "depth", "period")
            }
        except DataValidationError as exc:
            _append_error(model, str(exc))
            bindings = {}
        if bindings:
            if bindings.get("longitude") is None or bindings.get("latitude") is None:
                _append_error(
                    model,
                    "NetCDF longitude/latitude 1-D coordinates are not recognized; use "
                    "axis_map with a confirmed coordinate mapping",
                )
            for semantic in ("longitude", "latitude", "depth", "period"):
                binding = bindings.get(semantic)
                if binding is None:
                    continue
                attrs = binding.attrs
                # If the user gave axis_map, that is an explicit declaration.
                # Otherwise accept only standard CF-style metadata, never x/y/z
                # or a filename as evidence of coordinate meaning.
                declared_name = str(attrs.get("standard_name", "")).strip().lower()
                declared_axis = str(attrs.get("axis", "")).strip().upper()
                allowed_std, allowed_axis, _ = _AXIS_METADATA[semantic]
                if semantic not in axis_map and not (
                    declared_name in allowed_std or declared_axis == allowed_axis
                ):
                    _append_error(
                        model,
                        f"NetCDF coordinate {binding.source_name!r} has no explicit standard_name/axis "
                        f"for {semantic}; add standard_name or an explicit axis_map.{semantic} "
                        "after confirming its meaning",
                    )

            # Coordinate units must be declared.  CF degree suffixes are
            # normalised to the existing degree unit accepted by convert_angle.
            units = model.get("units")
            if not isinstance(units, dict):
                units = {}
                model["units"] = units
            for semantic in ("longitude", "latitude"):
                binding = bindings.get(semantic)
                if binding is None:
                    continue
                unit = binding.attrs.get("units")
                if not isinstance(unit, str) or not unit.strip():
                    _append_error(model, f"NetCDF {semantic} coordinate has no units declaration")
                    continue
                if semantic in units and not _unit_equivalent(str(units[semantic]), unit):
                    _append_error(
                        model,
                        f"units.{semantic}={units[semantic]!r} conflicts with NetCDF units {unit!r}",
                    )
                elif semantic in units and str(units[semantic]).strip().lower() == "degree":
                    # The file's CF degrees_east/north is normalised on save.
                    pass
                if semantic not in units:
                    normalised = _normalise_angle_unit(str(unit))
                    if normalised is None:
                        _append_error(
                            model,
                            f"NetCDF {semantic} unit {unit!r} is not a supported angle unit",
                        )
                    else:
                        units[semantic] = normalised

            for semantic in ("depth", "period"):
                binding = bindings.get(semantic)
                if binding is None:
                    continue
                unit = binding.attrs.get("units")
                if not isinstance(unit, str) or not unit.strip():
                    _append_error(model, f"NetCDF {semantic} coordinate has no units declaration")
                else:
                    units.setdefault(semantic, str(unit))

            depth_binding = bindings.get("depth")
            if depth_binding is not None:
                positive = depth_binding.attrs.get("positive")
                if not isinstance(positive, str) or positive.strip().lower() not in {"up", "down"}:
                    if "depth_positive" not in model:
                        _append_error(
                            model,
                            "depth_positive is not declared; set depth_positive or a CF positive "
                            "attribute on the depth coordinate after confirming the depth convention",
                        )
                else:
                    attr_positive = positive.strip().lower()
                    if "depth_positive" in model and str(model["depth_positive"]) != attr_positive:
                        _append_error(
                            model,
                            f"depth_positive={model['depth_positive']!r} conflicts with the NetCDF "
                            f"coordinate positive={attr_positive!r}",
                        )
                    elif "depth_positive" not in model:
                        model["depth_positive"] = attr_positive
                datum = depth_binding.attrs.get("depth_datum") or depth_binding.attrs.get("datum")
                if isinstance(datum, str) and datum.strip() and "depth_datum" not in model:
                    model["depth_datum"] = datum.strip()

            # Determine the variables that the loader will actually treat as
            # model variables (same shape as its existing selection rule).
            full_dims: set[str] | None = None
            lon_binding = bindings.get("longitude")
            lat_binding = bindings.get("latitude")
            if lon_binding is not None and lat_binding is not None:
                if lon_binding.dim == lat_binding.dim:
                    full_dims = {lon_binding.dim}
                else:
                    full_dims = {lon_binding.dim, lat_binding.dim}
                    level_binding = bindings.get("depth") or bindings.get("period")
                    if level_binding is not None:
                        full_dims.add(level_binding.dim)
            variable_map = model.get("variable_map", {})
            if not isinstance(variable_map, dict):
                variable_map = {}
            reverse_map = {str(source): str(canonical) for canonical, source in variable_map.items()}
            canonical_vars: list[tuple[str, str]] = []
            if full_dims is not None:
                for name, variable in dataset.data_vars.items():
                    if name == "valid_mask" or not np.issubdtype(variable.dtype, np.number):
                        continue
                    if set(variable.dims) != full_dims:
                        continue
                    canonical_vars.append(
                        (reverse_map.get(str(name), str(name)), str(name))
                    )
            units = model["units"]
            variables = model.get("variables")
            if not isinstance(variables, dict):
                variables = {}
                model["variables"] = variables
            global_rep = model.get("representation")
            if isinstance(global_rep, str):
                global_rep = global_rep.strip().lower()
            else:
                global_rep = None
            dataset_rep = _read_dataset_representation(dataset)
            for canonical, source_name in canonical_vars:
                source_variable = dataset.variables[source_name]
                raw_attrs = source_variable.attrs
                override = variables.get(canonical)
                if not isinstance(override, dict):
                    override = {}
                    variables[canonical] = override
                unit = override.get("units") or units.get(canonical)
                attr_unit = raw_attrs.get("units")
                if isinstance(attr_unit, str) and attr_unit.strip():
                    if unit is not None and not _unit_equivalent(str(unit), attr_unit):
                        _append_error(
                            model,
                            f"units.{canonical}={unit!r} conflicts with NetCDF units {attr_unit!r}",
                        )
                    elif unit is None:
                        units[canonical] = attr_unit.strip()
                elif unit is None:
                    _append_error(
                        model,
                        f"NetCDF variable {canonical!r} has no units declaration; add units.{canonical} "
                        "or a units attribute in the file",
                    )
                declared_rep = override.get("representation") or global_rep
                attr_rep = raw_attrs.get("representation")
                if isinstance(attr_rep, str) and attr_rep.strip().lower() in _REPRESENTATIONS:
                    attr_rep = attr_rep.strip().lower()
                    if global_rep is None and declared_rep is None:
                        override["representation"] = attr_rep
                    elif declared_rep is not None and declared_rep not in {"unknown", attr_rep}:
                        _append_error(
                            model,
                            f"representation {declared_rep!r} for variable {canonical!r} conflicts "
                            f"with NetCDF attribute {attr_rep!r}",
                        )
                effective_unit = override.get("units") or units.get(canonical)
                if (
                    override.get("representation") is None
                    and global_rep is None
                    and isinstance(effective_unit, str)
                ):
                    from seiscanvas.core.units import classify_unit

                    found = classify_unit(effective_unit)
                    if found is not None and found[0] in {"velocity", "relative"}:
                        _append_error(
                            model,
                            f"representation is not declared for velocity-like variable {canonical!r}; "
                            "add representation = 'absolute' or 'relative' after confirming the "
                            "physical meaning",
                        )
                # A per-variable quantity is metadata, not an inference from name/values.
                quantity = raw_attrs.get("quantity") or raw_attrs.get("physical_quantity")
                if isinstance(quantity, str) and quantity.strip() and "quantity" not in override:
                    override["quantity"] = quantity.strip()
            if dataset_rep is not None:
                if global_rep is not None and global_rep not in {"unknown", dataset_rep}:
                    _append_error(
                        model,
                        f"representation {global_rep!r} conflicts with NetCDF global representation "
                        f"{dataset_rep!r}",
                    )
                elif global_rep is None:
                    model["representation"] = dataset_rep

            file_crs = _read_dataset_crs(dataset)
            if "crs" in model:
                if file_crs:
                    try:
                        from pyproj import CRS

                        if not CRS.from_user_input(str(model["crs"])).equals(
                            CRS.from_user_input(file_crs), ignore_axis_order=True
                        ):
                            _append_error(
                                model,
                                f"crs={model['crs']!r} conflicts with NetCDF metadata {file_crs!r}",
                            )
                    except Exception:
                        _append_error(model, f"cannot compare crs with NetCDF metadata crs={file_crs!r}")
            elif file_crs:
                model["crs"] = file_crs
            else:
                _append_error(
                    model,
                    "crs is not declared; add a NetCDF global attribute crs = 'EPSG:4326' (or the "
                    "correct CRS) or set crs in TOML after confirming the coordinate reference system",
                )
    finally:
        dataset.close()


def _choose_native_level(model: Any, variable: str) -> tuple[float | None, float | None]:
    """Pick a stable native level (lower middle for even counts) without interpolation."""

    axis = model.level_axis
    if axis is None:
        return None, None
    levels = model.level_values
    if levels is None or levels.size == 0:
        return None, None
    import numpy as np

    try:
        mask = model.valid_mask(variable)
        reduce_dims = [dim for dim in mask.dims if dim != axis]
        valid = mask.any(dim=reduce_dims).values if reduce_dims else mask.values
        indices = np.flatnonzero(np.asarray(valid, dtype=bool))
    except Exception:
        indices = np.array([], dtype=int)
    pool = indices if indices.size else np.arange(levels.size)
    chosen = float(levels[int(pool[(pool.size - 1) // 2])])
    return axis, chosen


def _auto_region(model: Any) -> tuple[float, float, float, float]:
    import numpy as np

    try:
        lon_min, lon_max = (float(v) for v in (model.provenance.longitude_branch or ()))
    except (TypeError, ValueError):
        values = np.asarray(model.dataset["longitude"].values, dtype=float)
        lon_min, lon_max = float(np.nanmin(values)), float(np.nanmax(values))
    lat = np.asarray(model.dataset["latitude"].values, dtype=float)
    lat_min, lat_max = float(np.nanmin(lat)), float(np.nanmax(lat))
    lon_span, lat_span = max(0.0, lon_max - lon_min), max(0.0, lat_max - lat_min)
    if lon_span >= 359.0:
        west, east = math.floor(lon_min), math.ceil(lon_max)
    else:
        lon_pad = max(1.0, math.ceil(lon_span * 0.05))
        west, east = math.floor(lon_min - lon_pad), math.ceil(lon_max + lon_pad)
        if east - west > 360.0:
            west, east = math.floor(lon_min), math.ceil(lon_max)
    west = max(-360.0, west)
    east = min(360.0, east)
    lat_pad = max(1.0, math.ceil(lat_span * 0.05))
    south = max(-89.9, math.floor(lat_min - lat_pad))
    north = min(89.9, math.ceil(lat_max + lat_pad))
    if south >= north:
        south, north = max(-89.9, math.floor(lat_min)), min(89.9, math.ceil(lat_max))
    if west >= east:
        west, east = max(-360.0, math.floor(lon_min)), min(360.0, math.ceil(lon_max))
    return float(west), float(east), float(south), float(north)


def _try_load_models(config: ProjectConfig, base_dir: Path):
    """Load candidates for auto-init; attach failures without hiding models."""

    from seiscanvas.io.registry import load_model

    models: dict[str, Any] = {}
    failures: dict[str, str] = {}
    for settings in config.models:
        try:
            models[settings.id] = load_model(settings, base_dir)
        except DataValidationError as exc:
            failures[settings.id] = str(exc)
    return models, failures


def _add_failures(config: ProjectConfig, failures: Mapping[str, str]) -> ProjectConfig:
    if not failures:
        return config
    data = config.model_dump(mode="python")
    for index, model in enumerate(config.models):
        if model.id in failures and not data["models"][index].get("resolution_errors"):
            message = failures[model.id]
            prefix = f"model {model.id!r}: "
            if message.startswith(prefix):
                message = message[len(prefix) :]
            data["models"][index]["resolution_errors"] = (message,)
    return ProjectConfig.model_validate(data)


def _initialise_auto_view_and_region(
    config: ProjectConfig,
    *,
    base_dir: Path,
    notes: dict[str, Any],
) -> tuple[ProjectConfig, list[str]]:
    messages: list[str] = list(notes.get("messages", []))
    if not config.models:
        return config, messages
    if not notes.get("auto_view") and not notes.get("auto_region"):
        return config, messages
    models, failures = _try_load_models(config, base_dir)
    config = _add_failures(config, failures)
    for error in failures.values():
        messages.append(error)
    data = config.model_dump(mode="python")
    loaded_ids = list(models)
    if notes.get("auto_view") and loaded_ids:
        model_id = loaded_ids[0]
        model = models[model_id]
        if model.variable_names:
            variable = model.variable_names[0]
            metadata = model.variable_metadata(variable)
            mode = metadata.representation if metadata.representation in {"absolute", "relative"} else None
            level_axis, value = _choose_native_level(model, variable)
            data["view"].update(
                {
                    "type": "map",
                    "model": model_id,
                    "parameter": variable,
                    "depth": value if level_axis == "depth" else None,
                    "period": value if level_axis == "period" else None,
                    "mode": mode,
                }
            )
            messages.append(
                f"auto view: model={model_id}, variable={variable}, "
                f"{level_axis or 'no level'}={value if value is not None else 'n/a'}, "
                f"mode={mode or 'unknown'}"
            )
    if notes.get("auto_region") and loaded_ids:
        selected_id = data["view"].get("model") if data.get("view") else None
        region_model = models.get(selected_id) or models[loaded_ids[0]]
        data["map"]["region"] = _auto_region(region_model)
        messages.append(f"auto map.region from model {region_model.id}: {list(data['map']['region'])}")
    if notes.get("auto_view") and not loaded_ids:
        messages.append("auto view: no loadable model was found; see model warnings")
    if messages:
        return ProjectConfig.model_validate(data), messages
    return config, messages


def resolve_minimal_project(
    document: dict[str, Any],
    *,
    base_dir: Path,
    source_name: str | None,
) -> tuple[ProjectConfig, tuple[str, ...]]:
    """Return a validated project with only safe path/metadata defaults filled."""

    data = copy.deepcopy(document)
    notes = _assign_structural_defaults(data, base_dir=base_dir, source_name=source_name)
    config = ProjectConfig.model_validate(data)
    config, messages = _initialise_auto_view_and_region(config, base_dir=base_dir, notes=notes)
    return config, tuple(messages)


__all__ = ["resolve_minimal_project"]
