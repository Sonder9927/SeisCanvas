"""Reproducible synthetic models and data fixtures for Stage 1 tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr

from seiscanvas.core.model import (
    VALID_MASK_VAR,
    GridTopology,
    ModelProvenance,
    SeismicModel,
    VariableMetadata,
)
from seiscanvas.core.stations import Station, StationSet


def _uniform_or_rectilinear(values: np.ndarray) -> str:
    if values.size < 3:
        return "regular_grid"
    diffs = np.diff(values)
    return "regular_grid" if np.allclose(diffs, diffs[0]) else "rectilinear_grid"


def make_grid_model(
    longitudes,
    latitudes,
    values,
    *,
    depths=None,
    periods=None,
    valid_mask=None,
    variable: str = "vs",
    units: str = "km/s",
    representation: str = "absolute",
    quantity: str | None = "velocity",
    model_id: str = "synthetic",
    name: str = "Synthetic model",
    add_native_mask: bool = False,
    source_attrs: dict | None = None,
) -> SeismicModel:
    """Build a normalised gridded SeismicModel without going through files."""

    lon = np.asarray(longitudes, dtype=np.float64)
    lat = np.asarray(latitudes, dtype=np.float64)
    if depths is not None and periods is not None:
        raise ValueError("a synthetic model has either depth or period, not both")
    level = depths if depths is not None else periods
    level_axis = "depth" if depths is not None else "period" if periods is not None else None
    data = np.asarray(values, dtype=np.float64)
    expected = (len(level), len(lat), len(lon)) if level is not None else (len(lat), len(lon))
    if data.shape != expected:
        raise ValueError(f"values shape {data.shape} != expected {expected}")
    dims = (level_axis, "latitude", "longitude") if level is not None else ("latitude", "longitude")
    coords: dict[str, object] = {"latitude": lat, "longitude": lon}
    if level is not None:
        coords[level_axis] = np.asarray(level, dtype=np.float64)
    data_vars: dict[str, object] = {variable: (dims, data)}
    if valid_mask is not None:
        mask = np.asarray(valid_mask, dtype=bool)
        if mask.shape != expected:
            raise ValueError("valid_mask shape must match values")
        data_vars[VALID_MASK_VAR] = (dims, mask)
    elif add_native_mask:
        data_vars[VALID_MASK_VAR] = (dims, np.ones(expected, dtype=bool))
    dataset = xr.Dataset(data_vars=data_vars, coords=coords)
    uniform = (
        _uniform_or_rectilinear(lon) == "regular_grid"
        and _uniform_or_rectilinear(lat) == "regular_grid"
    )
    if level is not None:
        uniform = (
            uniform
            and _uniform_or_rectilinear(np.asarray(level, dtype=np.float64)) == "regular_grid"
        )
    topology = GridTopology(
        kind="regular_grid" if uniform else "rectilinear_grid",
        dims=dims,
        coordinate_axes=dims,
        level_axis=level_axis,
    )
    metadata = VariableMetadata(
        name=variable,
        units=units,
        representation=representation,  # type: ignore[arg-type]
        quantity=quantity,
        original_units=units,
        original_representation=representation,
        conversion="synthetic fixture",
    )
    provenance = ModelProvenance(
        variables={variable: metadata},
        config={"synthetic": True},
        source_attrs=dict(source_attrs or {}),
    )
    return SeismicModel(model_id, name, dataset, topology, provenance)


def make_scatter_model(
    longitudes,
    latitudes,
    values,
    *,
    valid_mask=None,
    variable: str = "vs",
    units: str = "km/s",
    representation: str = "absolute",
    model_id: str = "synthetic-scatter",
) -> SeismicModel:
    lon = np.asarray(longitudes, dtype=np.float64)
    lat = np.asarray(latitudes, dtype=np.float64)
    data = np.asarray(values, dtype=np.float64)
    n = lon.size
    if lat.size != n or data.shape != (n,):
        raise ValueError("scatter coordinates/values must all have the same point count")
    data_vars: dict[str, object] = {"vs": (("point",), data)}
    if valid_mask is not None:
        data_vars[VALID_MASK_VAR] = (("point",), np.asarray(valid_mask, dtype=bool))
    dataset = xr.Dataset(
        data_vars=data_vars,
        coords={"longitude": ("point", lon), "latitude": ("point", lat)},
    )
    topology = GridTopology(
        kind="scattered",
        dims=("point",),
        coordinate_axes=("longitude", "latitude"),
        level_axis=None,
    )
    metadata = VariableMetadata(
        name=variable,
        units=units,
        representation=representation,  # type: ignore[arg-type]
        quantity="velocity",
        original_units=units,
        original_representation=representation,
        conversion="synthetic fixture",
    )
    return SeismicModel(
        model_id,
        "Synthetic scatter model",
        dataset,
        topology,
        ModelProvenance(variables={variable: metadata}, config={"synthetic": True}),
    )


def make_station_set(
    positions,
    *,
    layer_id: str = "stations",
    names: list[str] | None = None,
) -> StationSet:
    stations = []
    for index, (lon, lat) in enumerate(positions):
        stations.append(
            Station(
                longitude=float(lon),
                latitude=float(lat),
                network="SY" if names is not None else None,
                station=names[index] if names is not None else None,
            )
        )
    return StationSet(layer_id=layer_id, stations=tuple(stations))


def write_text(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
