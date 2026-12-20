#!/usr/bin/env python3
"""Reproducible local Stage 4 performance benchmark for SeisCanvas.

This is a reporting script, not a pass/fail test.  It generates an explicitly
synthetic 33 x 33 x 15 velocity grid in a temporary directory, loads it via
the same ProjectState path used by the service, and times:

* cold process creation (config/data load + first preview separately);
* warm map preview through ProjectState.render_map;
* a native Stage 1 horizontal slice directly;
* a colour-scale-only configuration update + map redraw;
* a 201-sample geodesic vertical section.

It writes JSON so the actual machine, samples, and measurements can be copied
into a validation report without editing numbers by hand.
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from seiscanvas.core.slicing import horizontal_slice
from seiscanvas.project.config import default_config_text, load_project_file
from seiscanvas.render.colormaps import resolve_colormap
from seiscanvas.server.state import ProjectState

MODEL_ID = "bench"
VARIABLE = "vs"
N_LON = 33
N_LAT = 33
N_DEPTH = 15
REGION = (0.0, 10.0, 0.0, 10.0)


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(np.ceil(0.95 * len(ordered))) - 1))]


def _summary(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    return {
        "n": len(values),
        "min_s": min(ordered),
        "median_s": statistics.median(ordered),
        "p95_s": _p95(values),
        "max_s": max(ordered),
        "mean_s": statistics.fmean(ordered),
    }


def _write_project(root: Path) -> Path:
    lines = ["lon,lat,depth,vs"]
    for depth_index in range(N_DEPTH):
        depth = 5.0 * depth_index
        for lat_index in range(N_LAT):
            latitude = 0.0 + lat_index * (10.0 / (N_LAT - 1))
            for lon_index in range(N_LON):
                longitude = 0.0 + lon_index * (10.0 / (N_LON - 1))
                value = 2.0 + 0.8 * longitude + 0.3 * latitude + 0.02 * depth
                lines.append(f"{longitude:.8f},{latitude:.8f},{depth:.8f},{value:.8f}")
    (root / "bench-model.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    text = default_config_text()
    text = text.replace("region = [107, 117, 30, 40]", "region = [0, 10, 0, 10]")
    text = text.replace(
        '[view]\ntype = "map"\n',
        '[view]\ntype = "map"\nmodel = "bench"\nparameter = "vs"\n'
        'depth = 30.0\nmode = "absolute"\n',
    )
    text += (
        '\n[[models]]\nid = "bench"\nname = "Stage 4 synthetic 33x33x15"\n'
        'path = "bench-model.csv"\nformat = "table"\nheader = true\n'
        'delimiter = "comma"\nunits = { depth = "km", vs = "km/s" }\n'
        'representation = "absolute"\n\n'
        "[section]\nstart = [0.5, 0.5]\nend = [9.5, 9.5]\n"
        "depth_range = [0.0, 70.0]\nsamples = 201\naspect = \"auto\"\n"
    )
    path = root / "seiscanvas.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _with_colormap(config):
    data = config.model_dump(mode="json")
    data["colormap"]["name"] = "coolwarm"
    from seiscanvas.project.schema import ProjectConfig

    return ProjectConfig.model_validate(data)


def run(repeats: int) -> dict[str, object]:
    # Imports above are already warm; this measures the project path, not a
    # Python interpreter's first import of NumPy/Matplotlib.
    with tempfile.TemporaryDirectory(prefix="seiscanvas-bench-") as directory:
        root = Path(directory)
        config_path = _write_project(root)
        started = time.perf_counter()
        loaded = load_project_file(config_path)
        state = ProjectState(loaded.config, source_path=loaded.path)
        cold_load_s = time.perf_counter() - started
        cold_preview_started = time.perf_counter()
        first = state.render_map()
        cold_first_preview_s = time.perf_counter() - cold_preview_started

        for _ in range(2):
            state.render_map()
        map_samples: list[float] = []
        for _ in range(repeats):
            before = time.perf_counter()
            rendered = state.render_map()
            map_samples.append(time.perf_counter() - before)
        assert rendered.png[:8] == b"\x89PNG\r\n\x1a\n"

        model = state.data.models[MODEL_ID]
        for _ in range(2):
            horizontal_slice(model, VARIABLE, 30.0)
        slice_samples: list[float] = []
        for _ in range(repeats):
            before = time.perf_counter()
            horizontal_slice(model, VARIABLE, 30.0)
            slice_samples.append(time.perf_counter() - before)

        for _ in range(2):
            resolve_colormap("coolwarm")
        color_samples: list[float] = []
        for _ in range(repeats):
            before = time.perf_counter()
            resolve_colormap("coolwarm")
            color_samples.append(time.perf_counter() - before)

        color_change_samples: list[float] = []
        for _ in range(min(repeats, 8)):
            before = time.perf_counter()
            state.update_config(_with_colormap(state.config))
            state.render_map()
            color_change_samples.append(time.perf_counter() - before)

        for _ in range(2):
            state.render_section()
        section_samples: list[float] = []
        for _ in range(repeats):
            before = time.perf_counter()
            state.render_section()
            section_samples.append(time.perf_counter() - before)

        return {
            "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "model": {"lon": N_LON, "lat": N_LAT, "depth": N_DEPTH, "rows": N_LON * N_LAT * N_DEPTH},
            "region": list(REGION),
            "basemap": first.metadata.basemap.model_dump(),
            "warmup": 2,
            "cold_load_s": cold_load_s,
            "cold_first_preview_s": cold_first_preview_s,
            "warm_map": _summary(map_samples),
            "native_slice": _summary(slice_samples),
            "colormap_resolve": _summary(color_samples),
            "colormap_change_plus_map": _summary(color_change_samples),
            "section_201": _summary(section_samples),
            "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 * 1024)
            if sys.platform == "darwin"
            else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
            "targets": {
                "warm_map_s": 1.0,
                "native_slice_s": 0.5,
                "colormap_resolve_s": 0.3,
                "section_201_s": 1.0,
            },
            "notes": [
                "No terrain was downloaded or used; default basemap is coordinate_frame_only.",
                "cold_first_preview_s includes lazy scientific/rendering imports in this process.",
                "wall-clock on this machine only; not a cross-platform or real-data claim.",
            ],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        raise SystemExit("--repeats must be positive")
    payload = run(args.repeats)
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    print(text)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
