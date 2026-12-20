#!/usr/bin/env python3
"""Stage 5 synthetic-suite performance record (wall-clock, same machine).

Reads the supplied tests/fixtures/synthetic/seiscanvas.toml (FFT with
the synthetic terrain, stations and faults) and measures warm map previews,
terrain visibility toggles, a native depth slice change, colour change, a
201-sample section, and a live FastAPI TestClient preview/change path.

The dataset is synthetic. This is a local timing record, not a cross-platform
or real-data claim. It writes JSON so all numbers in STAGE-5 can be traced.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

from seiscanvas.core.slicing import horizontal_slice
from seiscanvas.project.config import load_project_file

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = ROOT / "tests/fixtures/synthetic" / "seiscanvas.toml"


def _summary(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "min_s": ordered[0],
        "median_s": statistics.median(ordered),
        "p95_s": ordered[min(len(ordered) - 1, max(0, int(math.ceil(0.95 * len(ordered))) - 1))],
        "max_s": ordered[-1],
        "mean_s": statistics.fmean(ordered),
    }


def _terrain_visible(config, visible: bool):
    layers = tuple(
        layer.model_copy(update={"visible": visible}) if layer.type == "topography" else layer
        for layer in config.layers
    )
    return config.model_copy(update={"layers": layers})


def _depth_config(config, depth: float):
    return config.model_copy(update={"view": config.view.model_copy(update={"depth": depth})})


def _color_config(config, name: str):
    return config.model_copy(
        update={"colormap": config.colormap.model_copy(update={"name": name})}
    )


def run(repeats: int) -> dict[str, object]:
    # Cold path: load configuration/data and render the first preview in this
    # process. The dataset is read-only; no file is saved.
    from seiscanvas.server.state import ProjectState

    gc.collect()
    start = time.perf_counter()
    loaded = load_project_file(SYNTHETIC)
    state = ProjectState(loaded.config, source_path=loaded.path)
    cold_load_s = time.perf_counter() - start
    first_start = time.perf_counter()
    first = state.render_map()
    cold_first_preview_s = time.perf_counter() - first_start

    for _ in range(2):
        state.render_map()
    map_samples: list[float] = []
    for _ in range(repeats):
        before = time.perf_counter()
        state.render_map()
        map_samples.append(time.perf_counter() - before)

    # Terrain toggle: same config/data with only the synthetic topography
    # layer's visibility changed. Stations/faults stay in both variants.
    off_state = ProjectState(_terrain_visible(loaded.config, False), source_path=loaded.path)
    for _ in range(2):
        off_state.render_map()
    off_samples: list[float] = []
    for _ in range(repeats):
        before = time.perf_counter()
        off_state.render_map()
        off_samples.append(time.perf_counter() - before)
    off_first = off_state.render_map()

    # Native horizontal slice at a fixed depth (Stage 1 operation, no figure).
    model = state.data.models["fft"]
    for _ in range(2):
        horizontal_slice(model, "vs", 300.0)
    slice_samples: list[float] = []
    for _ in range(repeats):
        before = time.perf_counter()
        horizontal_slice(model, "vs", 300.0)
        slice_samples.append(time.perf_counter() - before)

    # A depth slice change includes the server validation/update + map redraw.
    depth_state = ProjectState(loaded.config, source_path=loaded.path)
    depth_base = depth_state.config
    for depth in (350.0, 300.0):
        depth_state.update_config(_depth_config(depth_base, depth))
        depth_state.render_map()
    depth_samples: list[float] = []
    for index in range(repeats):
        depth = 350.0 if index % 2 == 0 else 300.0
        before = time.perf_counter()
        depth_state.update_config(_depth_config(depth_base, depth))
        depth_state.render_map()
        depth_samples.append(time.perf_counter() - before)

    # Colour change (fixed range) includes update_config + map redraw. This is
    # the broad "simple colour scale" interpretation; keep it separate from
    # the tiny resolve_colormap lookup.
    color_state = ProjectState(loaded.config, source_path=loaded.path)
    color_base = color_state.config
    for name in ("coolwarm", "RdBu"):
        color_state.update_config(_color_config(color_base, name))
        color_state.render_map()
    color_samples: list[float] = []
    for index in range(repeats):
        name = "coolwarm" if index % 2 == 0 else "RdBu"
        before = time.perf_counter()
        color_state.update_config(_color_config(color_base, name))
        color_state.render_map()
        color_samples.append(time.perf_counter() - before)

    # 201-sample section with the same relative colour/reference policy.
    state.render_section()
    for _ in range(2):
        state.render_section()
    section_samples: list[float] = []
    for _ in range(repeats):
        before = time.perf_counter()
        state.render_section()
        section_samples.append(time.perf_counter() - before)

    # End-to-end FastAPI path through TestClient (request parsing + threadpool +
    # state + PNG bytes). Only a small spot-check count to keep runtime bounded.
    from fastapi.testclient import TestClient

    from seiscanvas.server.app import create_app

    http_preview_samples: list[float] = []
    http_color_samples: list[float] = []
    http_section_samples: list[float] = []
    app = create_app(loaded.config, source_path=loaded.path)
    with TestClient(app) as client:
        first_http = client.post("/api/render/preview")
        assert first_http.status_code == 200, first_http.text
        for _ in range(min(repeats, 10)):
            before = time.perf_counter()
            response = client.post("/api/render/preview")
            http_preview_samples.append(time.perf_counter() - before)
            assert response.status_code == 200, response.text
        base_config = client.get("/api/project").json()["config"]
        http_color_config = json.loads(json.dumps(base_config))
        for index in range(min(repeats, 10)):
            name = "coolwarm" if index % 2 == 0 else "RdBu"
            http_color_config["colormap"]["name"] = name
            before = time.perf_counter()
            put = client.put("/api/project", json=http_color_config)
            preview = client.post("/api/render/preview")
            http_color_samples.append(time.perf_counter() - before)
            assert put.status_code == 200 and preview.status_code == 200
        for _ in range(min(repeats, 10)):
            before = time.perf_counter()
            section = client.post("/api/render/section")
            http_section_samples.append(time.perf_counter() - before)
            assert section.status_code == 200, section.text

    return {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "project": str(SYNTHETIC.relative_to(ROOT)),
        "shape_depth_lat_lon": list(model.dataset["vs"].shape),
        "region": list(loaded.config.map.region),
        "basemap_terrain_on": first.metadata.basemap.status,
        "basemap_terrain_off": off_first.metadata.basemap.status,
        "warmup": 2,
        "samples_per_metric": repeats,
        "cold_load_s": cold_load_s,
        "cold_first_preview_s": cold_first_preview_s,
        "warm_map_terrain_on": _summary(map_samples),
        "warm_map_terrain_off": _summary(off_samples),
        "native_slice_300km": _summary(slice_samples),
        "depth_change_plus_map": _summary(depth_samples),
        "color_change_plus_map": _summary(color_samples),
        "section_201": _summary(section_samples),
        "http_warm_preview": _summary(http_preview_samples),
        "http_color_change_plus_preview": _summary(http_color_samples),
        "http_section": _summary(http_section_samples),
        "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        / (1024 * 1024)
        if sys.platform == "darwin"
        else resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "targets": {
            "warm_map_s": 1.0,
            "slice_change_s": 0.5,
            "color_change_s": 0.3,
            "section_201_s": 1.0,
        },
        "notes": [
            "Synthetic FFT + synthetic terrain/stations/faults; no real data, no network.",
            "Warm timings exclude Python process startup and first-use imports (cold_* record those).",
            "Terrain-on includes the synthetic file-backed topography; terrain-off hides that layer only.",
            "Depth change uses alternating 300/350 km native levels; color change alternates coolwarm/RdBu with fixed range.",
            "http_* use FastAPI TestClient and include request/response serialization, not browser paint.",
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
