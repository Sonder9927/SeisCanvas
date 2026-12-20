"""Station table loading for reference-speed station hulls."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from seiscanvas.core.errors import DataValidationError
from seiscanvas.core.stations import Station, StationSet
from seiscanvas.io.build import resolve_data_path
from seiscanvas.io.tables import read_table_file
from seiscanvas.project.schema import StationLayer


def _first_present(columns: dict[str, np.ndarray], names: tuple[str, ...]) -> str | None:
    for name in names:
        if name in columns:
            return name
    return None


def load_station_layer(layer: StationLayer, base_dir: Path) -> StationSet:
    """Read station lon/lat and optional identity fields; no network or guessing."""

    path = resolve_data_path(base_dir, layer.path)
    table = read_table_file(
        path,
        header=layer.header,
        delimiter=layer.delimiter,
        columns=layer.columns,
        comment=layer.comment,
        missing_values=layer.missing_values,
        allow_text=True,
    )
    columns = dict(table.columns)
    if "longitude" not in columns or "latitude" not in columns:
        raise DataValidationError(
            f"station layer {layer.id!r} requires mapped longitude and latitude columns"
        )
    lon = np.asarray(columns["longitude"], dtype=np.float64)
    lat = np.asarray(columns["latitude"], dtype=np.float64)
    if not np.all(np.isfinite(lon)) or not np.all(np.isfinite(lat)):
        raise DataValidationError(
            f"station layer {layer.id!r} has non-finite lon/lat; every station must have coordinates"
        )
    if np.any((lat < -90.0) | (lat > 90.0)):
        raise DataValidationError(f"station layer {layer.id!r} has latitude outside [-90, 90]")

    network_name = _first_present(columns, ("network", "net"))
    station_name = _first_present(columns, ("station", "sta", "name", "id"))
    elevation_name = _first_present(columns, ("elevation", "elevation_m", "elev", "elev_m"))

    def optional_text(name: str | None, index: int) -> str | None:
        if name is None:
            return None
        value = columns[name][index]
        if value is None:
            return None
        if isinstance(value, str):
            return value.strip() or None
        if isinstance(value, (bool, np.bool_)):
            return None
        numeric = float(value)
        if not np.isfinite(numeric):
            return None
        # Numeric station identifiers such as "1001" are preserved as text.
        return str(int(numeric)) if numeric.is_integer() else str(numeric)

    stations: list[Station] = []
    for index in range(lon.size):
        elevation: float | None = None
        if elevation_name is not None:
            raw = columns[elevation_name][index]
            if raw is not None:
                try:
                    value = float(raw)
                except (TypeError, ValueError) as exc:
                    raise DataValidationError(
                        f"station layer {layer.id!r}: elevation value {raw!r} is not numeric"
                    ) from exc
                if np.isfinite(value):
                    elevation = value
        # Text identity columns are numeric in our table reader; a non-numeric
        # station name column would be rejected by the numeric table parser.
        stations.append(
            Station(
                longitude=float(lon[index]),
                latitude=float(lat[index]),
                network=optional_text(network_name, index),
                station=optional_text(station_name, index),
                elevation_m=elevation,
            )
        )
    return StationSet(layer_id=layer.id, stations=tuple(stations), source_path=str(path))
