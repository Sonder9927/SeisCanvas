"""Generate the large deterministic synthetic validation fixtures on demand.

The small scientific truth/config/static files live under
``tests/fixtures/synthetic/``.  The 18 large generated data files are ignored
by Git; a fresh checkout regenerates the exact bytes matching
``tests/fixtures/synthetic/SHA256SUMS.txt`` before pytest or E2E starts.

Requires only existing SeisCanvas dependencies (numpy and scipy).
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.io import netcdf_file

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "synthetic"
D = ROOT / "data"
if "--if-missing" in sys.argv:
    manifest = ROOT / "SHA256SUMS.txt"
    entries = [line.split(maxsplit=1) for line in manifest.read_text(encoding="utf-8").splitlines()]
    if all(
        (ROOT / relative).is_file()
        and hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest
        for digest, relative in entries
    ):
        raise SystemExit(0)
(D / "tpwt").mkdir(parents=True, exist_ok=True)
(D / "controls").mkdir(exist_ok=True)


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for row in rows:
            w.writerow(
                [
                    (
                        "NaN"
                        if math.isnan(float(x))
                        else f"{float(x):.10f}".rstrip("0").rstrip(".") or "0"
                    )
                    if isinstance(x, (float, np.floating))
                    else x
                    for x in row
                ]
            )


lon = np.linspace(107, 117, 33)
lat = np.linspace(30, 40, 33)
depth = np.arange(100, 501, 50)


def anomaly(x, y, z):
    # Tilted high-velocity slab and a separate shallow slow body. Percent.
    slab = 4.0 * np.exp(
        -(((x - (112 + 0.009 * (z - 300))) / 0.85) ** 2)
        - ((y - 35.7) / 2.0) ** 2
        - ((z - 325) / 185) ** 2
    )
    slow = 3.3 * np.exp(
        -(((x - 110.2) / 1.25) ** 2) - ((y - 33.6) / 1.4) ** 2 - ((z - 155) / 105) ** 2
    )
    return slab - slow + 0.35 * np.sin((x - 112) * 0.8) * np.cos((y - 35) * 0.7)


def fft(x, y, z):
    a = anomaly(x, y, z)
    return (8.0 + 0.0009 * z) * (1 + 0.7 * a / 100), (4.4 + 0.0006 * z) * (1 + a / 100)


write_csv(
    D / "fft.csv",
    ["longitude", "latitude", "depth", "vp", "vs"],
    ((x, y, z, *fft(x, y, z)) for z in depth for y in lat for x in lon),
)
# NetCDF, same physical values, deliberately transposed variable dimension order.
with netcdf_file(D / "fft.nc", "w") as f:
    f.title = "SYNTHETIC FFT fixture; no observations"
    for key, vals, unit in [
        ("longitude", lon, "degrees_east"),
        ("latitude", lat, "degrees_north"),
        ("depth", depth, "km"),
    ]:
        f.createDimension(key, len(vals))
        v = f.createVariable(key, "d", (key,))
        v[:] = vals
        v.units = unit
        v.standard_name = key
        if key == "depth":
            v.positive = "down"
    xx, yy, zz = np.meshgrid(lon, lat, depth, indexing="ij")
    for key, a in zip(["vp", "vs"], fft(xx, yy, zz), strict=False):
        # Quantize the generated binary field to 1e-10 so bytes are reproducible
        # across NumPy/SIMD/libm ULP differences while staying far inside the
        # independent truth tolerance of 1e-8.
        v = f.createVariable(key, "d", ("longitude", "latitude", "depth"))
        v[:] = np.round(a, 10)
        v.units = "km/s"
        v.representation = "absolute"
# MCMC-style multi-variable field, explicit definition of Voigt average and anisotropy.
md = np.array([0, 10, 20, 40, 70, 100, 150, 200])
mlon = np.arange(107, 117.01, 0.5)
mlat = np.arange(30, 40.01, 0.5)


def mcmc(x, y, z):
    a = 2.8 * np.exp(
        -(((x - 113.7) / 1.2) ** 2) - ((y - 36.1) / 1.7) ** 2 - ((z - 110) / 75) ** 2
    ) - 2.4 * np.exp(-(((x - 110.1) / 1.4) ** 2) - ((y - 33.5) / 1.2) ** 2 - ((z - 45) / 40) ** 2)
    sv = (3.5 + 0.95 * (1 - np.exp(-z / 50))) * (1 + a / 100)
    sh = sv * (1 + 0.025 * np.sin((x - 112) / 2) * np.cos((y - 35) / 2) * np.exp(-z / 180))
    vs = np.sqrt((2 * sv**2 + sh**2) / 3)
    ai = 100 * (sh - sv) / vs
    u = 0.025 + 0.07 * (1 - np.exp(-((x - 112) ** 2 + (y - 35) ** 2) / 20)) + 0.0001 * z
    return sv, sh, vs, ai, u


write_csv(
    D / "mcmc.csv",
    ["longitude", "latitude", "depth", "vsv", "vsh", "vs", "anisotropy", "uncertainty"],
    ((x, y, z, *mcmc(x, y, z)) for z in md for y in mlat for x in mlon),
)
# Independent analytic reference: V=4.5+0.02*(lon-112)+0.001*(z-100).
# Hull symmetric in longitude, cells at +/- fractions, exact weighted mean for sphere.
clon = np.arange(107, 117.01, 0.5)
clat = np.arange(30, 40.01, 0.5)
cd = [50, 100, 150]


def control(x, y, z):
    return 4.5 + 0.02 * (x - 112) + 0.001 * (z - 100)


write_csv(
    D / "controls" / "linear.csv",
    ["longitude", "latitude", "depth", "vs"],
    ((x, y, z, control(x, y, z)) for z in cd for y in clat for x in clon),
)
write_csv(
    D / "controls" / "hole.csv",
    ["longitude", "latitude", "value"],
    (
        (
            x,
            y,
            float("nan") if 111.5 <= x <= 112.5 and 34.5 <= y <= 35.5 else 4.5 + 0.02 * (x - 112),
        )
        for y in clat
        for x in clon
    ),
)
# Nonuniform TPWT-style grid. Core 0.5°, 2 x 0.75° outer intervals each side.
tlon = np.r_[169, 169.75, np.arange(170.5, 179.51, 0.5), 180.25, 181]
tlat = np.r_[-44, -43.25, np.arange(-42.5, -34.49, 0.5), -33.75, -33]
periods = list(range(10, 121, 10))


def phase(x, y, t):
    v = 3.0 + 0.73 * (1 - np.exp(-t / 45))
    a = 3.0 * np.exp(
        -(((x - (175.2 + 0.013 * (t - 60))) / 1.25) ** 2) - ((y + 37.5) / 1.7) ** 2
    ) - 2.7 * np.exp(-(((x - 173.0) / 1.2) ** 2) - ((y + 40) / 1.3) ** 2)
    return v * (1 + a / 100)


for t in periods:
    with (D / "tpwt" / f"f{t:03}.dat").open("w", encoding="utf-8") as f:
        for y in tlat:
            for x in tlon:
                f.write(f"{x:.4f} {y:.4f} {phase(x, y, t):.10f}\n")
write_csv(
    D / "tpwt" / "combined.csv",
    ["longitude", "latitude", "period", "phase_velocity"],
    ((x, y, t, phase(x, y, t)) for t in periods for y in tlat for x in tlon),
)
# Same dataset encoded [-180,180] to explicitly exercise branch normalisation.
write_csv(
    D / "tpwt" / "wrapped.csv",
    ["longitude", "latitude", "period", "phase_velocity"],
    (((x + 180) % 360 - 180, y, t, phase(x, y, t)) for t in periods for y in tlat for x in tlon),
)


def stations(path, points):
    write_csv(
        path,
        ["network", "station", "longitude", "latitude", "elevation"],
        (("SY", f"SYN{i + 1:02}", x, y, 0) for i, (x, y) in enumerate(points)),
    )


stations(
    D / "stations.csv",
    [
        (109.25, 32.25),
        (114.75, 32.25),
        (114.75, 37.75),
        (109.25, 37.75),
        (112, 35),
        (110.5, 36.5),
        (113.5, 33.5),
        (111, 34),
    ],
)
stations(
    D / "tpwt" / "stations.csv",
    [(171, -42), (179.75, -42), (180, -36), (177, -35), (171, -35), (174, -39), (176, -38)],
)
(D / "faults.dat").write_text(
    "> SYNTHETIC_FAULT_A\n109 31\n110.5 33\n111.8 35\n114 37\n115 39\n> SYNTHETIC_FAULT_B\n108 36\n110 35.5\n113 34.5\n116 34\n",
    encoding="utf-8",
)
# Synthetic terrain and optional coastline, no real geographic sources.
tx = np.linspace(107, 117, 201)
ty = np.linspace(30, 40, 201)
X, Y = np.meshgrid(tx, ty)
elev = (
    800
    + 1800 * np.exp(-(((X - 110) / 1.6) ** 2) - ((Y - 36) / 1.5) ** 2)
    - 1200 * np.exp(-(((X - 115.8) / 1.5) ** 2) - ((Y - 31.4) / 1.2) ** 2)
    + 180 * np.sin(5 * (X - 107)) * np.cos(4 * (Y - 30))
)
with netcdf_file(D / "synthetic_terrain.nc", "w") as f:
    f.title = "SYNTHETIC relief; not actual topography"
    for k, a, u in [("longitude", tx, "degrees_east"), ("latitude", ty, "degrees_north")]:
        f.createDimension(k, len(a))
        v = f.createVariable(k, "d", (k,))
        v[:] = a
        v.units = u
        v.standard_name = k
    v = f.createVariable("elevation", "d", ("latitude", "longitude"))
    v[:] = np.round(elev, 10)
    v.units = "m"
    v.standard_name = "height"
(D / "synthetic_test.cpt").write_text(
    "# SYNTHETIC TEST COLOR SCALE — not user CPT\n# COLOR_MODEL = RGB\n-5 34 67 155 0 255 255 255\n0 255 255 255 5 186 32 40\nB 34 67 155\nF 186 32 40\nN 220 220 220\n",
    encoding="utf-8",
)
truth = {
    "synthetic_only": True,
    "fft": {
        "shape_depth_lat_lon": [len(depth), 33, 33],
        "depths_km": depth.tolist(),
        "csv_rows": len(depth) * 33 * 33,
        "node_112E_35N_300km": dict(zip(["vp", "vs"], fft(112, 35, 300), strict=False)),
    },
    "mcmc": {
        "shape_depth_lat_lon": [len(md), len(mlat), len(mlon)],
        "depths_km": md.tolist(),
        "node_112E_35N_100km": dict(
            zip(["vsv", "vsh", "vs", "anisotropy", "uncertainty"], mcmc(112, 35, 100), strict=False)
        ),
    },
    "tpwt": {
        "shape_period_lat_lon": [12, len(tlat), len(tlon)],
        "periods_s": periods,
        "lon": tlon.tolist(),
        "lat": tlat.tolist(),
        "node_175E_38S_40s": float(phase(175, -38, 40)),
    },
    "linear_control": {
        "formula": "4.5+0.02*(longitude-112)+0.001*(depth-100)",
        "hull_reference_by_depth": {str(z): 4.5 + 0.001 * (z - 100) for z in cd},
        "query_114E_35N_100km": 4.54,
        "relative_percent_114E_35N_100km": 100 * 0.04 / 4.5,
        "interpolated_113.25E_35.25N_125km": control(113.25, 35.25, 125),
    },
    "hole": {"nan_nodes": 9, "outside_domain_expected": "NaN"},
}
(ROOT / "expected.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
