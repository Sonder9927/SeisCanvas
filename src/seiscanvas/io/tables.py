"""CSV/whitespace/TXT/DAT/XYZ table reading with explicit column mapping."""

from __future__ import annotations

import csv
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from seiscanvas.core.errors import DataValidationError

_COORD_ALIASES = {
    "longitude": "longitude",
    "lon": "longitude",
    "long": "longitude",
    "x": "longitude",
    "stlo": "longitude",
    "latitude": "latitude",
    "lat": "latitude",
    "y": "latitude",
    "stla": "latitude",
    "depth": "depth",
    "dep": "depth",
    "period": "period",
    "per": "period",
}
_IGNORE_TOKENS = {"ignore", "_", "-", ""}


def _canonical_coordinate(name: str) -> str | None:
    return _COORD_ALIASES.get(name.strip().lower())


@dataclass(frozen=True, slots=True)
class TableColumns:
    """Interpreted columns plus source line numbers for diagnostics."""

    columns: Mapping[str, np.ndarray]
    line_numbers: tuple[int, ...]

    @property
    def n_rows(self) -> int:
        return len(self.line_numbers)


def _delimiter_char(delimiter: str) -> str | None:
    key = delimiter.strip().lower()
    if key in {"whitespace", "space", "any whitespace", "ws"}:
        return None
    if key in {"tab", "\\t"}:
        return "\t"
    if key == "comma":
        return ","
    if len(delimiter) == 1:
        return delimiter
    raise DataValidationError(
        f"unsupported delimiter {delimiter!r}; use whitespace, comma, tab or one character"
    )


def _split_line(line: str, delimiter_char: str | None) -> list[str]:
    if delimiter_char is None:
        return line.split()
    return [cell.strip() for cell in next(csv.reader([line], delimiter=delimiter_char))]


def _resolve_mapping(
    header_cells: list[str] | None,
    data_width: int,
    *,
    header: bool,
    columns: Mapping[str, str] | Sequence[str] | None,
) -> tuple[dict[int, str], list[str]]:
    """Return positional mapping and display labels for every source field."""

    if header:
        assert header_cells is not None
        labels = [cell.strip() for cell in header_cells]
        if len(set(labels)) != len(labels):
            raise DataValidationError("table header contains duplicate column names")
    else:
        labels = [f"column[{index}]" for index in range(data_width)]

    if columns is None:
        if not header:
            raise DataValidationError(
                "columns is required for a headerless table (use a list in file order; "
                "use 'ignore' to skip a column)"
            )
        mapping: dict[int, str] = {}
        for index, label in enumerate(labels):
            canonical = _canonical_coordinate(label)
            role = canonical if canonical is not None else label
            if role in _IGNORE_TOKENS:
                continue
            mapping[index] = role
    elif isinstance(columns, Mapping):
        if not header:
            raise DataValidationError(
                "columns must be a list for a headerless table, not a mapping"
            )
        unknown = [key for key in columns if key not in labels]
        if unknown:
            raise DataValidationError(f"columns mapping refers to absent headers: {unknown!r}")
        mapping = {}
        for index, label in enumerate(labels):
            if label in columns:
                role = str(columns[label]).strip()
                if role in _IGNORE_TOKENS:
                    continue
                canonical = _canonical_coordinate(role)
                mapping[index] = canonical if canonical is not None else role
            else:
                canonical = _canonical_coordinate(label)
                role = canonical if canonical is not None else label
                if role in _IGNORE_TOKENS:
                    continue
                mapping[index] = role
    else:
        ordered = list(columns)
        if len(ordered) > data_width:
            raise DataValidationError(
                f"columns has {len(ordered)} entries but rows have only {data_width} fields"
            )
        mapping = {}
        for index, role_value in enumerate(ordered):
            role = str(role_value).strip()
            if role in _IGNORE_TOKENS:
                continue
            canonical = _canonical_coordinate(role)
            mapping[index] = canonical if canonical is not None else role
    if len(set(mapping.values())) != len(mapping):
        duplicates = sorted(
            {role for role in mapping.values() if list(mapping.values()).count(role) > 1}
        )
        raise DataValidationError(f"multiple columns map to the same role: {duplicates!r}")
    return mapping, labels


def _parse_bool(token: str, *, where: str) -> bool:
    lowered = token.strip().lower()
    if lowered in {"true", "t", "yes", "y", "1", "1.0"}:
        return True
    if lowered in {"false", "f", "no", "n", "0", "0.0"}:
        return False
    raise DataValidationError(f"{where}: {token!r} is not a boolean valid_mask value")


def read_table_file(
    path: str | Path,
    *,
    header: bool = False,
    delimiter: str = "whitespace",
    columns: Mapping[str, str] | Sequence[str] | None = None,
    comment: str | None = "#",
    missing_values: Sequence[str] = ("", "nan", "NaN", "NA", "N/A", "null"),
    allow_text: bool = False,
) -> TableColumns:
    """Read a delimited table into canonical columns.

    The delimiter/header requirement is explicit. Missing tokens become NaN
    (and false for valid_mask); malformed numbers raise with file/line context.
    With ``allow_text=True`` (used for station identity columns), non-coordinate
    columns that are not fully numeric are preserved as text instead of raising;
    coordinate/level/mask columns must still be numeric.
    """

    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DataValidationError(f"{file_path}: file is not valid UTF-8") from exc
    except OSError as exc:
        raise DataValidationError(f"cannot read table {file_path}: {exc}") from exc

    delimiter_char = _delimiter_char(delimiter)
    missing = {str(value) for value in missing_values}
    missing_lower = {value.lower() for value in missing}

    parsed_rows: list[tuple[int, list[str]]] = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line
        if comment:
            comment_index = line.find(comment)
            if comment_index >= 0:
                line = line[:comment_index]
        if not line.strip():
            continue
        try:
            cells = _split_line(line, delimiter_char)
        except csv.Error as exc:
            raise DataValidationError(
                f"{file_path}:{line_number}: cannot parse delimited row ({exc})"
            ) from exc
        if cells:
            parsed_rows.append((line_number, cells))
    if not parsed_rows:
        raise DataValidationError(f"{file_path}: table has no data rows")

    header_cells: list[str] | None = None
    data_rows = parsed_rows
    if header:
        header_cells = parsed_rows[0][1]
        data_rows = parsed_rows[1:]
        if not data_rows:
            raise DataValidationError(f"{file_path}: table has a header but no data rows")
    width = len(data_rows[0][1])
    if width == 0:
        raise DataValidationError(f"{file_path}: first data row has no fields")
    for line_number, cells in data_rows:
        if len(cells) != width:
            raise DataValidationError(
                f"{file_path}:{line_number}: expected {width} fields, found {len(cells)}"
            )
    if header_cells is not None and len(header_cells) != width:
        raise DataValidationError(
            f"{file_path}: header has {len(header_cells)} names for {width} data fields"
        )

    mapping, labels = _resolve_mapping(
        header_cells,
        width,
        header=header,
        columns=columns,
    )
    if not mapping:
        raise DataValidationError(f"{file_path}: no columns were selected")

    raw_columns: dict[str, list[str]] = {role: [] for role in mapping.values()}
    line_numbers: list[int] = []
    for line_number, cells in data_rows:
        line_numbers.append(line_number)
        for index, role in mapping.items():
            raw_columns[role].append(cells[index])

    typed: dict[str, np.ndarray] = {}
    strict_numeric_roles = {"longitude", "latitude", "depth", "period", "valid_mask"}
    for role, tokens in raw_columns.items():
        missing_flags = [
            token.strip() in missing or token.strip().lower() in missing_lower for token in tokens
        ]
        if role == "valid_mask":
            booleans = []
            for line_number, token, is_missing in zip(
                line_numbers, tokens, missing_flags, strict=True
            ):
                booleans.append(
                    False
                    if is_missing
                    else _parse_bool(token, where=f"{file_path}:{line_number} (valid_mask)")
                )
            typed[role] = np.asarray(booleans, dtype=np.bool_)
            continue
        numbers: list[float] = []
        numeric_ok = True
        first_error: str | None = None
        label = next(labels[index] for index, mapped in mapping.items() if mapped == role)
        for line_number, token, is_missing in zip(line_numbers, tokens, missing_flags, strict=True):
            if is_missing:
                numbers.append(float("nan"))
                continue
            try:
                numeric = float(token)
            except ValueError:
                numeric_ok = False
                if first_error is None:
                    first_error = (
                        f"{file_path}:{line_number} ({label}): cannot parse number {token!r}"
                    )
                break
            if not math.isfinite(numeric) and token.strip().lower() not in {
                "nan",
                "+nan",
                "-nan",
            }:
                raise DataValidationError(
                    f"{file_path}:{line_number} ({label}): non-finite numeric value {token!r}"
                )
            numbers.append(numeric)
        if numeric_ok:
            typed[role] = np.asarray(numbers, dtype=np.float64)
        elif allow_text and role not in strict_numeric_roles:
            typed[role] = np.asarray(
                [
                    None if is_missing else token.strip()
                    for token, is_missing in zip(tokens, missing_flags, strict=True)
                ],
                dtype=object,
            )
        else:
            assert first_error is not None
            raise DataValidationError(first_error)
    return TableColumns(columns=typed, line_numbers=tuple(line_numbers))


__all__ = ["TableColumns", "read_table_file"]
