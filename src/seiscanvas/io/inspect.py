"""Small, read-only input previews for the Stage 3 import wizard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import xarray as xr

from seiscanvas.core.errors import DataValidationError
from seiscanvas.io.tables import _canonical_coordinate


def _is_number(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def inspect_table(path: Path, text: str | None = None) -> dict[str, Any]:
    if text is None:
        try:
            with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
                lines = []
                for _ in range(80):
                    line = handle.readline()
                    if not line:
                        break
                    lines.append(line.rstrip("\n"))
        except OSError as exc:
            raise DataValidationError(f"cannot read {path}: {exc}") from exc
    else:
        lines = text.splitlines()[:80]
    meaningful = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    if not meaningful:
        raise DataValidationError("file has no non-comment data rows")
    delimiter = "whitespace"
    if "\t" in meaningful[0]:
        delimiter = "tab"
    elif "," in meaningful[0]:
        delimiter = "comma"
    elif ";" in meaningful[0]:
        delimiter = ";"
    if delimiter == "whitespace":
        split_rows = [line.split() for line in meaningful]
    elif delimiter == "comma":
        split_rows = [line.split(",") for line in meaningful]
    elif delimiter == "tab":
        split_rows = [line.split("\t") for line in meaningful]
    else:
        split_rows = [line.split(delimiter) for line in meaningful]
    width = len(split_rows[0])
    if any(len(row) != width for row in split_rows):
        raise DataValidationError("rows have inconsistent column counts")
    header = any(not _is_number(cell.strip()) for cell in split_rows[0])
    names = (
        [cell.strip() or f"column_{index}" for index, cell in enumerate(split_rows[0])]
        if header
        else [f"column_{index}" for index in range(width)]
    )
    data_rows = split_rows[1:] if header else split_rows
    preview = data_rows[:20]
    suggested_columns: list[str] | None = []
    for label in names:
        coordinate = _canonical_coordinate(label)
        suggested_columns.append(coordinate if coordinate is not None else label)
    return {
        "kind": "table",
        "format": "table",
        "delimiter": delimiter,
        "header": header,
        "columns": names,
        "preview": preview,
        "row_count_hint": len(data_rows),
        "suggested_columns": suggested_columns,
        "warnings": [] if width >= 3 else ["fewer than three columns were detected"],
    }


def inspect_netcdf(path: Path) -> dict[str, Any]:
    try:
        dataset = xr.open_dataset(path, engine="netcdf4").load()
    except Exception as exc:
        raise DataValidationError(f"cannot read NetCDF {path}: {exc}") from exc
    try:
        coordinates = [
            {
                "name": name,
                "dims": list(dataset[name].dims),
                "shape": list(dataset[name].shape),
                "units": dataset[name].attrs.get("units"),
            }
            for name in dataset.coords
        ]
        data_variables = [
            {
                "name": name,
                "dims": list(dataset[name].dims),
                "shape": list(dataset[name].shape),
                "units": dataset[name].attrs.get("units"),
                "attrs": {str(key): str(value) for key, value in dataset[name].attrs.items()},
            }
            for name in dataset.data_vars
        ]
        return {
            "kind": "netcdf",
            "format": "netcdf",
            "dimensions": {str(name): int(size) for name, size in dataset.sizes.items()},
            "coordinates": coordinates,
            "variables": data_variables,
            "global_attrs": {str(key): str(value) for key, value in dataset.attrs.items()},
            "warnings": [
                "units and representation are not invented from reader guesses; confirm them in the model form"
            ],
        }
    finally:
        dataset.close()


def inspect_input(path: Path | str, format_hint: str | None = None) -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.is_file():
        raise DataValidationError(f"file does not exist: {file_path}")
    suffix = file_path.suffix.lower()
    if format_hint in {"netcdf", "gmt_grd"} or suffix in {".nc", ".cdf", ".nc4", ".grd"}:
        return inspect_netcdf(file_path)
    if format_hint == "table" or suffix not in {".zip", ".tif", ".tiff"}:
        with file_path.open("r", encoding="utf-8-sig", errors="replace") as handle:
            text = handle.read(128 * 1024)
        return inspect_table(file_path, text)
    raise DataValidationError(f"no import preview is available for {suffix!r} as a model")
