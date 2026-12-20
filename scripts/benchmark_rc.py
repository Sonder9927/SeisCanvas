#!/usr/bin/env python3
"""RC-4 benchmark on deterministic large synthetic 2D/depth/period models.

Run ``uv run python scripts/generate_rc_benchmark_models.py`` first.  Data lives
in ignored .cache/rc4-large and never modifies the supplied validation fixture.
The harness records medians/p95, cold load/first render, export timing, cache
counters (when available) and peak RSS on this machine.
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

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".cache" / "rc4-large"


def summary(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "min_s": ordered[0],
        "median_s": statistics.median(ordered),
        "p95_s": ordered[min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))],
        "max_s": ordered[-1],
    }


def timed(fn, repeats: int, *, warmup: int = 2) -> list[float]:
    for _ in range(warmup):
        fn()
    samples: list[float] = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return samples


def _with_view(config, **changes):
    return config.model_copy(update={"view": config.view.model_copy(update=changes)})


def _with_colormap(config, **changes):
    return config.model_copy(update={"colormap": config.colormap.model_copy(update=changes)})


def _with_layout(config, **changes):
    return config.model_copy(update={"layout": config.layout.model_copy(update=changes)})


def _with_style(config, **changes):
    return config.model_copy(update={"style": config.style.model_copy(update=changes)})


def _state_counts(state) -> dict[str, int]:
    """Read the optional prepared-cache counters, if this RC has one."""

    stats = getattr(state, "cache_stats", None)
    if callable(stats):
        return {str(key): int(value) for key, value in stats().items()}
    return {}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 2:
        raise SystemExit("--repeats must be >=2 for p95")
    if not (DATA / "large-2d.toml").exists():
        raise SystemExit("run scripts/generate_rc_benchmark_models.py first")

    from seiscanvas.project.config import load_project_file
    from seiscanvas.render.engine import render_export_bytes
    from seiscanvas.server.state import ProjectState

    result: dict[str, object] = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "cpu_count": __import__("os").cpu_count(),
        },
        "workloads": {
            "large-2d": {"source": "large-2d.nc", "shape_lat_lon": [901, 1201], "variables": ["value"]},
            "large-3d": {"source": "large-3d.nc", "shape_depth_lat_lon": [61, 181, 241], "variables": ["vs"]},
            "large-period": {"source": "large-period.nc", "shape_period_lat_lon": [12, 181, 241], "variables": ["phase_velocity"]},
            "terrain_shape": [201, 201],
        },
        "warmup": 2,
        "samples_per_metric": args.repeats,
        "cold": {},
        "metrics": {},
        "notes": [
            "All inputs are deterministic synthetic NetCDF files in ignored .cache/rc4-large; no real data, no network.",
            "Cold times use a fresh ProjectState per workload; Python package imports and font cache may already be warm from the runner.",
            "Warm timings exclude Python process startup/import; first render per workload is recorded separately.",
            "warm_map_* measures an identical-config cache hit when cache_counters exist; redraw_no_cache_* clears both caches before every sample for comparison with the pre-cache baseline.",
            "Depth/period switches alternate native levels: 300/310 km and 40/60 s.",
            "Config change metrics include update_config(reload/validate) + full render_map.",
            "Slider burst differs from per-step rendering by applying 30 config updates and one final preview (UI debounce semantics).",
            "Exports call render_export_bytes directly (same figure builders as preview) with no network/browser paint.",
        ],
    }

    states = {}
    for name in ("large-2d", "large-3d", "large-period"):
        path = DATA / f"{name}.toml"
        gc.collect()
        t = time.perf_counter()
        loaded = load_project_file(path)
        load_config_s = time.perf_counter() - t
        t = time.perf_counter()
        state = ProjectState(loaded.config, source_path=loaded.path)
        state_load_s = time.perf_counter() - t
        t = time.perf_counter()
        first = state.render_map()
        first_preview_s = time.perf_counter() - t
        states[name] = (state, first)
        result["cold"][name] = {
            "load_config_s": load_config_s,
            "load_data_and_state_s": state_load_s,
            "first_preview_s": first_preview_s,
            "first_image_px": [first.metadata.image.width_px, first.metadata.image.height_px],
            "first_font": first.metadata.font.resolved,
            "first_basemap": first.metadata.basemap.status,
        }
        print(name, "cold", result["cold"][name])

    for name in ("large-2d", "large-3d", "large-period"):
        state, _first = states[name]
        samples = timed(state.render_map, args.repeats)
        result["metrics"][f"warm_map_{name}"] = summary(samples)

    # For an apples-to-apples comparison with the pre-cache baseline, also
    # measure a forced redraw with both caches cleared before each sample.
    for name in ("large-2d", "large-3d", "large-period"):
        state, _first = states[name]
        def forced_redraw(state=state):
            state.clear_caches()
            return state.render_map()
        samples = timed(forced_redraw, args.repeats, warmup=1)
        result["metrics"][f"redraw_no_cache_{name}"] = summary(samples)

    # Depth / period native switches through the real validation path.
    depth_state, _ = states["large-3d"]
    depth_base = depth_state.config
    for _ in range(2):
        depth_state.update_config(_with_view(depth_base, depth=300.0))
        depth_state.render_map()
    depth_samples = []
    for index in range(args.repeats):
        depth = 310.0 if index % 2 == 0 else 300.0
        start = time.perf_counter()
        depth_state.update_config(_with_view(depth_base, depth=depth))
        depth_state.render_map()
        depth_samples.append(time.perf_counter() - start)
    result["metrics"]["depth_switch_native_plus_map"] = summary(depth_samples)

    period_state, _ = states["large-period"]
    period_base = period_state.config
    for _ in range(2):
        period_state.update_config(_with_view(period_base, period=40.0))
        period_state.render_map()
    period_samples = []
    for index in range(args.repeats):
        period = 60.0 if index % 2 == 0 else 40.0
        start = time.perf_counter()
        period_state.update_config(_with_view(period_base, period=period))
        period_state.render_map()
        period_samples.append(time.perf_counter() - start)
    result["metrics"]["period_switch_native_plus_map"] = summary(period_samples)

    # Colour and one drawing-parameter change on the large 3D model.
    color_state, _ = states["large-3d"]
    color_base = color_state.config
    for color in ("coolwarm", "RdBu"):
        color_state.update_config(_with_colormap(color_base, name=color))
        color_state.render_map()
    color_samples = []
    for index in range(args.repeats):
        name = "coolwarm" if index % 2 == 0 else "RdBu"
        start = time.perf_counter()
        color_state.update_config(_with_colormap(color_base, name=name))
        color_state.render_map()
        color_samples.append(time.perf_counter() - start)
    result["metrics"]["color_change_plus_map"] = summary(color_samples)

    draw_state, _ = states["large-3d"]
    draw_base = draw_state.config
    for width in (18.0, 17.0):
        draw_state.update_config(_with_layout(draw_base, width_cm=width))
        draw_state.render_map()
    draw_samples = []
    for index in range(args.repeats):
        width = 17.0 if index % 2 == 0 else 18.0
        start = time.perf_counter()
        draw_state.update_config(_with_layout(draw_base, width_cm=width))
        draw_state.render_map()
        draw_samples.append(time.perf_counter() - start)
    result["metrics"]["drawing_parameter_change_plus_map"] = summary(draw_samples)

    # A 30-step native depth drag coalesced into one final preview (the UI's
    # 320 ms debounce means the server sees one final apply).
    drag_state, _ = states["large-3d"]
    drag_base = drag_state.config
    for _ in range(2):
        for step in range(30):
            drag_state.update_config(_with_view(drag_base, depth=300.0 + 10.0 * step))
        drag_state.render_map()
    drag_samples = []
    drag_config_samples = []
    for _ in range(args.repeats):
        start = time.perf_counter()
        for step in range(30):
            drag_state.update_config(_with_view(drag_base, depth=300.0 + 10.0 * step))
        dragged_s = time.perf_counter() - start
        drag_config_samples.append(dragged_s)
        drag_state.render_map()
        drag_samples.append(time.perf_counter() - start)
    result["metrics"]["slider_drag_30_updates_plus_one_map"] = summary(drag_samples)
    result["metrics"]["slider_drag_30_config_updates_only"] = summary(drag_config_samples)

    # Large vertical section (201 samples across 61 depth levels).
    section_state = ProjectState(
        _with_view(depth_base, type="section"), source_path=depth_state.source_path
    )
    section_samples = timed(section_state.render_section, args.repeats)
    result["metrics"]["section_201_large3d"] = summary(section_samples)

    # High-resolution PNG exports; the 600 dpi PNG is the explicit high-quality case.
    export_base = depth_base
    for dpi in (300, 600):
        samples = timed(
            lambda dpi=dpi: render_export_bytes(
                export_base,
                depth_state.data,
                depth_state.base_dir,
                target="map",
                fmt="png",
                dpi=dpi,
            ),
            max(3, min(args.repeats, 8)),
            warmup=2,
        )
        result["metrics"][f"export_png_{dpi}_large3d"] = summary(samples)
    svg_samples = timed(
        lambda: render_export_bytes(
            export_base,
            depth_state.data,
            depth_state.base_dir,
            target="map",
            fmt="svg",
            dpi=300,
        ),
        max(3, min(args.repeats, 8)),
        warmup=2,
    )
    result["metrics"]["export_svg_300_large3d"] = summary(svg_samples)

    # Snapshot cache counters (where present) and process memory.
    result["cache_counters"] = {
        name: _state_counts(state) for name, (state, _first) in states.items()
    }
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result["peak_rss_mib"] = (rss / (1024 * 1024)) if sys.platform == "darwin" else (rss / 1024)
    for name, (_state, first) in states.items():
        result["metrics"][f"map_grid_{name}"] = list(first.preparation.grid_shape) if first.preparation else None

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k in {"metrics", "cold", "peak_rss_mib", "cache_counters"}}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
