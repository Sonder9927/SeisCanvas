#!/usr/bin/env python3
"""Generate ignored deterministic large synthetic models for RC-4 only.

Outputs go to .cache/rc4-large by default and never modify the supplied
tests/fixtures/synthetic/ data.  Three NetCDF inputs exercise a large
2-D map, a depth model with 61 native levels, and a period model with 12 levels.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np
import tomli_w
import xarray as xr

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = ROOT / "tests/fixtures/synthetic"


def _base_config(name: str, model: dict, view: dict) -> dict:
    return {
        "version": 1,
        "project": {"name": name},
        "map": {"region": [107.0, 117.0, 30.0, 40.0], "projection": "mercator"},
        "view": view,
        "colormap": {
            "name": "RdBu",
            "reverse": False,
            "range_mode": "auto",
            "center": 0.0,
            "symmetric": "auto",
            "scope": "current_slice",
        },
        "interpolation": {"method": "linear", "spacing": "auto", "extrapolate": False},
        "smoothing": {"enabled": False},
        "mask": {"method": "full"},
        "style": {"font_family": "Helvetica", "font_size": 9.0, "background": "white"},
        "layout": {"width_cm": 18.0, "aspect": "auto"},
        "export": {"directory": "figures", "format": "pdf", "dpi": 300},
        "layers": [
            {"id": "topography", "type": "topography", "source": "file", "path": "data/synthetic_terrain.nc", "visible": True},
            {"id": "stations", "type": "station", "path": "data/stations.csv", "visible": True},
            {"id": "faults", "type": "fault", "path": "data/faults.dat", "visible": True},
        ],
        "models": [model],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / ".cache" / "rc4-large")
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    for file_name in ("synthetic_terrain.nc", "stations.csv", "faults.dat"):
        shutil.copy2(SYNTHETIC / "data" / file_name, out / "data" / file_name)

    # Large 2-D model: 1201 x 901 nodes (1.08 M values) at the synthetic map extent.
    lon2 = np.linspace(107.0, 117.0, 1201)
    lat2 = np.linspace(30.0, 40.0, 901)
    lon_mesh, lat_mesh = np.meshgrid(lon2, lat2)
    values2 = (
        4.5
        + 0.20 * np.sin((lon_mesh - 107.0) / 3.0)
        + 0.10 * np.cos((lat_mesh - 30.0) / 2.5)
        + 0.03 * np.sin((lon_mesh + lat_mesh) / 1.7)
    ).astype(np.float32)
    xr.Dataset(
        {"value": (("latitude", "longitude"), values2, {"units": "km/s"})},
        coords={"longitude": ("longitude", lon2), "latitude": ("latitude", lat2)},
        attrs={"title": "RC large synthetic 2-D field; no observations"},
    ).to_netcdf(out / "data" / "large-2d.nc", engine="netcdf4")
    config2 = _base_config(
        "RC large synthetic 2-D model",
        {
            "id": "large2d",
            "name": "RC large 2-D field",
            "path": "data/large-2d.nc",
            "format": "netcdf",
            "units": {"value": "km/s"},
            "representation": "absolute",
        },
        {"type": "map", "model": "large2d", "parameter": "value", "mode": "absolute"},
    )
    with (out / "large-2d.toml").open("wb") as handle:
        tomli_w.dump(config2, handle)

    # Large 3-D depth model: 61 depths x 181 latitudes x 241 longitudes.
    depth = np.linspace(0.0, 600.0, 61)
    lat3 = np.linspace(30.0, 40.0, 181)
    lon3 = np.linspace(107.0, 117.0, 241)
    lon3m, lat3m = np.meshgrid(lon3, lat3)
    values3 = (
        4.5
        + 0.22 * np.sin(lon3m / 2.1 + depth[:, None, None] / 180.0)
        + 0.12 * np.cos(lat3m / 1.8)
    ).astype(np.float32)
    xr.Dataset(
        {"vs": (("depth", "latitude", "longitude"), values3, {"units": "km/s"})},
        coords={
            "depth": ("depth", depth, {"units": "km"}),
            "latitude": ("latitude", lat3),
            "longitude": ("longitude", lon3),
        },
        attrs={"title": "RC large synthetic 3-D depth model; no observations"},
    ).to_netcdf(out / "data" / "large-3d.nc", engine="netcdf4")
    config3 = _base_config(
        "RC large synthetic 3-D depth model",
        {
            "id": "large3d",
            "name": "RC large 3-D depth model",
            "path": "data/large-3d.nc",
            "format": "netcdf",
            "units": {"vs": "km/s"},
            "representation": "absolute",
        },
        {"type": "map", "model": "large3d", "parameter": "vs", "depth": 300.0, "mode": "absolute"},
    )
    config3["section"] = {
        "start": [109.0, 33.0],
        "end": [115.0, 37.0],
        "depth_range": [100.0, 500.0],
        "samples": 201,
    }
    with (out / "large-3d.toml").open("wb") as handle:
        tomli_w.dump(config3, handle)

    # Large period model: 12 periods x 181 latitudes x 241 longitudes.
    periods = np.array([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120], dtype=float)
    period_values = (
        3.5
        + 0.25 * np.sin((lon3m - 107.0) / 2.5 + periods[:, None, None] / 35.0)
        + 0.12 * np.cos((lat3m - 30.0) / 2.0)
    ).astype(np.float32)
    xr.Dataset(
        {"phase_velocity": (("period", "latitude", "longitude"), period_values, {"units": "km/s"})},
        coords={
            "period": ("period", periods, {"units": "s"}),
            "latitude": ("latitude", lat3),
            "longitude": ("longitude", lon3),
        },
        attrs={"title": "RC large synthetic period model; no observations"},
    ).to_netcdf(out / "data" / "large-period.nc", engine="netcdf4")
    configp = _base_config(
        "RC large synthetic period model",
        {
            "id": "largeperiod",
            "name": "RC large period model",
            "path": "data/large-period.nc",
            "format": "netcdf",
            "units": {"phase_velocity": "km/s"},
            "representation": "absolute",
        },
        {
            "type": "map",
            "model": "largeperiod",
            "parameter": "phase_velocity",
            "period": 60.0,
            "mode": "absolute",
        },
    )
    with (out / "large-period.toml").open("wb") as handle:
        tomli_w.dump(configp, handle)

    for name in ("large-2d.nc", "large-3d.nc", "large-period.nc"):
        path = out / "data" / name
        print(name, path.stat().st_size)
    for name in ("large-2d.toml", "large-3d.toml", "large-period.toml"):
        print(name, (out / name).stat().st_size)


if __name__ == "__main__":
    main()
