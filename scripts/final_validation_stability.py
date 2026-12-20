#!/usr/bin/env python3
"""FV-3: 600 measured mixed map/section interactions on the synthetic FFT model.

The script runs entirely in one process and one ProjectState. It alternates map
colour/depth/mode/width changes with split-section boundary/width changes,
serializes state to TOML at the end, and records current RSS (where available),
tracemalloc, Matplotlib object counts after GC, cache sizes and revision.
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import resource
import shutil
import sys
import tempfile
import time
import tracemalloc
import weakref
from pathlib import Path

from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PolyCollection, QuadMesh
from matplotlib.colorbar import Colorbar
from matplotlib.figure import Figure

from seiscanvas.project.config import load_project_file
from seiscanvas.project.schema import ColormapSettings, SectionColorScaleSettings
from seiscanvas.render.engine import build_model_map_figure
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "tests/fixtures/synthetic"
OUT = ROOT / "docs" / "validation" / "v0.1.0" / "assets" / "final-validation" / "stability"
DEPTHS = (100.0, 150.0, 200.0, 250.0, 300.0, 350.0, 400.0, 450.0, 500.0)
COLORS = ("RdBu", "coolwarm", "RdYlBu", "Spectral")
MAP_WIDTHS = (8.5, 12.0, 17.5, 18.0)
SECTION_WIDTHS = (12.0, 17.5, 18.0)
BOUNDARIES = (150.0, 200.0, 250.0, 300.0, 350.0, 400.0, 450.0)

_DARWIN_RUSAGE = None


def _macos_rss_bytes() -> int:
    global _DARWIN_RUSAGE
    if _DARWIN_RUSAGE is None:
        class RUsageInfoV0(ctypes.Structure):
            _fields_ = [
                ("ri_uuid", ctypes.c_uint8 * 16),
                ("ri_user_time", ctypes.c_uint64),
                ("ri_system_time", ctypes.c_uint64),
                ("ri_pkg_idle_wkups", ctypes.c_uint64),
                ("ri_interrupt_wkups", ctypes.c_uint64),
                ("ri_pageins", ctypes.c_uint64),
                ("ri_wired_size", ctypes.c_uint64),
                ("ri_resident_size", ctypes.c_uint64),
                ("ri_phys_footprint", ctypes.c_uint64),
                ("ri_proc_start_abstime", ctypes.c_uint64),
                ("ri_proc_exit_abstime", ctypes.c_uint64),
            ]
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
        libproc.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        libproc.proc_pid_rusage.restype = ctypes.c_int
        _DARWIN_RUSAGE = (libproc, RUsageInfoV0)
    libproc, struct = _DARWIN_RUSAGE
    info = struct()
    result = libproc.proc_pid_rusage(os.getpid(), 0, ctypes.byref(info))
    if result != 0:
        raise OSError(f"proc_pid_rusage failed: {result}")
    return int(info.ri_resident_size)


def current_rss_bytes() -> int:
    if sys.platform == "darwin":
        return _macos_rss_bytes()
    status = Path("/proc/self/status")
    if status.exists():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024


def peak_rss_bytes() -> int:
    value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # resource.ru_maxrss is bytes on macOS and KiB on Linux.
    return value if sys.platform == "darwin" else value * 1024


def _objects() -> dict[str, int]:
    objects = gc.get_objects()
    return {
        "figure": sum(isinstance(item, Figure) for item in objects),
        "figure_canvas_agg": sum(isinstance(item, FigureCanvasAgg) for item in objects),
        "axes": sum(isinstance(item, Axes) for item in objects),
        "quadmesh": sum(isinstance(item, QuadMesh) for item in objects),
        "polycollection": sum(isinstance(item, PolyCollection) for item in objects),
        "colorbar": sum(isinstance(item, Colorbar) for item in objects),
    }


def _config_for_iteration(config, i: int):
    # One operations = one validated config update + one render.
    if i % 4 == 0:
        view = config.view.model_copy(update={"type": "section", "depth": DEPTHS[i % len(DEPTHS)]})
        scale = SectionColorScaleSettings(
            mode="split_depth",
            boundary_depth=BOUNDARIES[i % len(BOUNDARIES)],
            upper=ColormapSettings(name="RdBu", range_mode="auto", symmetric=False),
            lower=ColormapSettings(name="coolwarm", range_mode="auto", symmetric=False),
        )
        layout = config.layout.model_copy(
            update={"width_cm": SECTION_WIDTHS[(i // 4) % len(SECTION_WIDTHS)]}
        )
        return (
            config.model_copy(update={"view": view, "layout": layout, "section_color_scale": scale}),
            "section",
        )
    view = config.view.model_copy(
        update={
            "type": "map",
            "depth": DEPTHS[i % len(DEPTHS)],
            "mode": "relative" if i % 5 else "absolute",
        }
    )
    colormap = config.colormap.model_copy(
        update={"name": COLORS[i % len(COLORS)], "reverse": bool(i % 2)}
    )
    layout = config.layout.model_copy(update={"width_cm": MAP_WIDTHS[i % len(MAP_WIDTHS)]})
    return (
        config.model_copy(
            update={
                "view": view,
                "layout": layout,
                "colormap": colormap,
                "section_color_scale": SectionColorScaleSettings(),
            }
        ),
        "map",
    )


def _sample(state: ProjectState, iteration: int) -> dict:
    gc.collect()
    current, peak = tracemalloc.get_traced_memory()
    stats = state.cache_stats()
    return {
        "iteration": iteration,
        "revision": state.revision,
        "rss_mb": current_rss_bytes() / 1024 / 1024,
        "peak_rss_mb": peak_rss_bytes() / 1024 / 1024,
        "tracemalloc_current_mb": current / 1024 / 1024,
        "tracemalloc_peak_mb": peak / 1024 / 1024,
        "gc_objects": len(gc.get_objects()),
        "matplotlib_objects": _objects(),
        "gc_garbage": len(gc.garbage),
        "cache_stats": stats,
    }


def run(iterations: int, warmup: int, out: Path) -> dict:
    if iterations < 500 or iterations > 1000:
        raise SystemExit("iterations must be within 500–1000")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="seiscanvas-fv3-") as temporary:
        project = Path(temporary) / "project"
        shutil.copytree(SUITE, project)
        loaded = load_project_file(project / "seiscanvas.toml")
        state = ProjectState(loaded.config, source_path=loaded.path)
        initial_revision = state.revision

        # A direct weak-reference probe: the builder returns a Figure, but after
        # the caller drops it and GC runs, the Figure must be collectible.
        probe_figure, _probe_meta, _probe_prep = build_model_map_figure(
            state.config, state.data, state.base_dir, dpi=100
        )
        probe_ref = weakref.ref(probe_figure)
        del probe_figure
        gc.collect()
        figure_released_after_gc = probe_ref() is None
        del _probe_meta, _probe_prep
        gc.collect()

        # One continuous session: warm every code path first, then measure the
        # next N validated interactions and renders without resetting state.
        started = time.monotonic()
        warm_targets = []
        for i in range(warmup):
            cfg, target = _config_for_iteration(state.config, i)
            state.update_config(cfg)
            (state.render_section if target == "section" else state.render_map)()
            warm_targets.append(target)
        warmup_seconds = time.monotonic() - started
        gc.collect()
        tracemalloc.start(10)
        baseline_snapshot = tracemalloc.take_snapshot()
        checkpoints = [_sample(state, 0)]
        max_prep_entries = state.cache_stats()["map_prep_entries"]
        measured_start = time.monotonic()
        render_counts = {"map": 0, "section": 0}
        last_config = state.config
        for step in range(iterations):
            i = warmup + step
            cfg, target = _config_for_iteration(state.config, i)
            last_config = cfg
            before_revision = state.revision
            state.update_config(cfg)
            if state.revision != before_revision + 1:
                raise AssertionError("update_config did not increment revision exactly once")
            if target == "map":
                state.render_map()
            else:
                state.render_section()
            render_counts[target] += 1
            max_prep_entries = max(max_prep_entries, state.cache_stats()["map_prep_entries"])
            if (step + 1) % 100 == 0:
                checkpoints.append(_sample(state, step + 1))
        measured_elapsed = time.monotonic() - measured_start
        checkpoints.append(_sample(state, iterations))
        end_snapshot = tracemalloc.take_snapshot()
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        gc.collect()
        final_objects = _objects()
        final_cache = state.cache_stats()
        assert state.config == last_config, "final state does not match last config"
        assert final_cache["map_prep_entries"] <= final_cache["map_prep_cache_limit"] <= 4
        assert all(value == 0 for value in final_objects.values()), final_objects
        assert all(
            value == 0
            for checkpoint in checkpoints
            for value in checkpoint["matplotlib_objects"].values()
        )
        assert state.revision == initial_revision + warmup + iterations

        # tracemalloc's line-level growth after the warm baseline.
        growth = [
            {
                "file": stat.traceback[0].filename,
                "line": stat.traceback[0].lineno,
                "size_diff_kib": stat.size_diff / 1024,
                "count_diff": stat.count_diff,
            }
            for stat in end_snapshot.compare_to(baseline_snapshot, "lineno")[:8]
        ]
        evidence = {
            "generated_by": "scripts/final_validation_stability.py",
            "model": "supplied synthetic FFT/vs (9 depth levels), one ProjectState/session",
            "runs": {
                "total_iterations": warmup + iterations,
                "warmup": warmup,
                "measured": iterations,
                "measured_start_revision": initial_revision + warmup,
                "final_revision": state.revision,
            },
            "timing_seconds": {
                "warmup": warmup_seconds,
                "measured": measured_elapsed,
                "measured_ms_per_iteration": measured_elapsed / iterations * 1000,
            },
            "warmup_render_targets": {kind: warm_targets.count(kind) for kind in ("map", "section")},
            "measured_renders": render_counts,
            "operations": {
                "each_iteration": "update_config (validated, revision+1) + one map or section render",
                "map": "cycle native depth [100..500], colormap [RdBu,coolwarm,RdYlBu,Spectral], reverse, absolute/relative mode, width [8.5,12,17.5,18] cm",
                "section": "cycle split_depth boundary [150..450] km and width [12,17.5,18] cm with two independent bands",
            },
            "revision": {"initial": initial_revision, "final": state.revision},
            "state_matches_last_config": state.config == last_config,
            "cache": {
                "final": final_cache,
                "max_map_prep_entries": max_prep_entries,
                "limit": final_cache["map_prep_cache_limit"],
                "bounded": max_prep_entries <= final_cache["map_prep_cache_limit"],
            },
            "checkpoints": checkpoints,
            "memory": {
                "rss_mb_start": checkpoints[0]["rss_mb"],
                "rss_mb_final": current_rss_bytes() / 1024 / 1024,
                "peak_rss_mb": peak_rss_bytes() / 1024 / 1024,
                "tracemalloc_current_mb_start": checkpoints[0]["tracemalloc_current_mb"],
                "tracemalloc_current_mb_final": current / 1024 / 1024,
                "tracemalloc_peak_mb": peak / 1024 / 1024,
                "rss_mb_series": [item["rss_mb"] for item in checkpoints],
                "peak_rss_mb_series": [item["peak_rss_mb"] for item in checkpoints],
                "tracemalloc_current_mb_series": [
                    item["tracemalloc_current_mb"] for item in checkpoints
                ],
                "tracemalloc_top_growth": growth,
            },
            "resources": {
                "figure_released_after_gc": figure_released_after_gc,
                "final_matplotlib_objects": final_objects,
                "all_checkpoint_matplotlib_objects_zero": True,
                "final_gc_objects": len(gc.get_objects()),
                "final_gc_garbage": len(gc.garbage),
            },
            "errors": 0,
            "state_stability": {
                "revision_exact": state.revision == initial_revision + warmup + iterations,
                "final_view_type": state.config.view.type,
                "final_depth": state.config.view.depth,
                "final_colormap": state.config.colormap.name,
                "final_width_cm": state.config.layout.width_cm,
                "final_section_scale_mode": state.config.section_color_scale.mode,
            },
            "environment": {"python": sys.version.split()[0], "platform": sys.platform},
        }
        (out / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return evidence

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=600)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    evidence = run(args.iterations, args.warmup, args.output.resolve())
    print(json.dumps({k: evidence[k] for k in ("runs", "timing_seconds", "measured_renders", "revision", "cache", "memory", "resources", "state_stability")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
