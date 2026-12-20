#!/usr/bin/env python3
"""Render real RdBu + Greys + fault geographic styling samples (no network).

Uses the existing synthetic validation project unchanged, exposes its existing
coastline/lake/boundaries plus a temporary hidden-station copy, and writes
light/dark/halo/grayscale PNGs together with PDF/SVG checks.  Only rendering
and validation artifacts are written; scientific data is not changed.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from PIL import Image

from seiscanvas.io.registry import load_project_data
from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.render.engine import render_export_bytes

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = ROOT / "tests/fixtures/synthetic"
OUTPUT = ROOT / "docs" / "validation" / "v0.1.0" / "assets" / "geographic-styling"
DPI = 300


def _sample_config(background: str = "white", halo: bool = False):
    loaded = load_project_file(SYNTHETIC / "seiscanvas.toml")
    base = loaded.config
    defaults = {layer.id: layer for layer in default_project_config().layers}
    layers = []
    for original in [*base.layers, defaults["lake"], defaults["boundary_country"], defaults["boundary_admin1"]]:
        if original.type == "station":
            # Keep the layer loaded for the reference-speed policy while the
            # map stays focused on terrain, fields and line hierarchy.
            layer = original.model_copy(update={"visible": False})
        elif original.type in {"topography", "coastline", "fault"}:
            layer = original.model_copy(update={"visible": True})
        else:
            layer = original.model_copy(update={"visible": True})
        if layer.type == "fault":
            layer = layer.model_copy(update={"halo": halo})
        layers.append(layer)
    config = base.model_copy(
        update={
            "layers": tuple(layers),
            "style": base.style.model_copy(update={"background": background}),
        }
    )
    assert config.colormap.name == "RdBu"
    assert config.view.model == "fft" and config.view.parameter == "vs"
    assert config.view.depth == 300.0 and config.view.mode == "relative"
    topography = next(layer for layer in config.layers if layer.type == "topography")
    assert topography.colormap == "Greys" and topography.hillshade is True
    assert any(layer.type == "fault" and layer.visible for layer in config.layers)
    return config


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255.0 for i in (1, 3, 5)]
    rgb = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast_on_white(color: str) -> float:
    return round((1.0 + 0.05) / (_luminance(color) + 0.05), 2)


def _svg_counts(payload: bytes) -> dict[str, int]:
    text = payload.decode("utf-8")
    colors = ["#454545", "#000000", "#777777", "#999999", "#808080"]
    return {color: len(re.findall(rf"stroke:\s*{re.escape(color)}", text, flags=re.IGNORECASE)) for color in colors}


def _pdf_cairo_styles(pdf_path: Path) -> dict | None:
    """Inspect actual PDF vector strokes via pdftocairo (Poppler, optional)."""
    if shutil.which("pdftocairo") is None:
        return None
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "from-pdf.svg"
        subprocess.run(
            ["pdftocairo", "-svg", str(pdf_path), str(target)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        text = target.read_text(encoding="utf-8", errors="replace")
    colors = Counter()
    for red, green, blue in re.findall(
        r'stroke="rgb\(([0-9.]+)%, ([0-9.]+)%, ([0-9.]+)%\)"', text
    ):
        rgb = [round(float(value) * 2.55) for value in (red, green, blue)]
        colors[f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"] += 1
    widths = Counter(re.findall(r'stroke-width="([^"]+)"', text))
    return {"stroke_color_counts": dict(colors), "stroke_width_counts": dict(widths)}


def _compare_pdf_raster(png_path: Path, pdf_path: Path, dpi: int) -> dict | None:
    if shutil.which("pdftoppm") is None:
        return None
    with tempfile.TemporaryDirectory() as directory:
        prefix = Path(directory) / "pdfpage"
        subprocess.run(
            ["pdftoppm", "-png", "-r", str(dpi), "-singlefile", str(pdf_path), str(prefix)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        pdf_image = Image.open(prefix.with_suffix(".png")).convert("RGB")
    png_image = Image.open(png_path).convert("RGB")
    if png_image.size != pdf_image.size:
        return {"same_size": False, "png_size": list(png_image.size), "pdf_size": list(pdf_image.size)}
    import numpy as np

    diff = np.abs(np.asarray(png_image, dtype=np.int16) - np.asarray(pdf_image, dtype=np.int16))
    return {"same_size": True, "mean_abs_channel_difference": round(float(diff.mean()), 3)}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    exports: dict[str, dict] = {}
    light = _sample_config()
    light_data = load_project_data(light, SYNTHETIC)
    for fmt in ("png", "pdf", "svg"):
        payload, extra = render_export_bytes(light, light_data, SYNTHETIC, fmt=fmt, dpi=DPI)
        if fmt == "svg":
            # Matplotlib wraps path commands with trailing spaces; they are not
            # semantic. Normalize them so the committed evidence passes the
            # repository whitespace/check and stays reviewable text.
            payload = ("\n".join(line.rstrip() for line in payload.decode("utf-8").splitlines()) + "\n").encode("utf-8")
        path = OUTPUT / f"synthetic-rdbu-greys-fault-light.{fmt}"
        path.write_bytes(payload)
        exports[fmt] = {
            "file": path.name,
            "bytes": len(payload),
            "sha256": _sha256(payload),
            "image_metadata": extra["image_metadata"],
        }
    metadata_equal = exports["png"]["image_metadata"] == exports["pdf"]["image_metadata"] == exports["svg"]["image_metadata"]

    # Grayscale print check of the light sample (Pillow L conversion).
    Image.open(io.BytesIO((OUTPUT / exports["png"]["file"]).read_bytes())).convert("L").save(
        OUTPUT / "synthetic-rdbu-greys-fault-light-grayscale.png"
    )

    dark = _sample_config(background="#111827")
    dark_payload, dark_extra = render_export_bytes(dark, light_data, SYNTHETIC, fmt="png", dpi=DPI)
    (OUTPUT / "synthetic-rdbu-greys-fault-dark.png").write_bytes(dark_payload)
    Image.open(io.BytesIO(dark_payload)).convert("L").save(
        OUTPUT / "synthetic-rdbu-greys-fault-dark-grayscale.png"
    )

    halo = _sample_config(background="#111827", halo=True)
    halo_payload, halo_extra = render_export_bytes(halo, light_data, SYNTHETIC, fmt="png", dpi=DPI)
    (OUTPUT / "synthetic-rdbu-greys-fault-dark-halo.png").write_bytes(halo_payload)
    Image.open(io.BytesIO(halo_payload)).convert("L").save(
        OUTPUT / "synthetic-rdbu-greys-fault-dark-halo-grayscale.png"
    )

    # Supplemental actual Natural Earth map (no velocity): a border-rich window
    # demonstrates country (dashed, darker) vs admin-1 (dashed, lighter) lines,
    # plus coastline and lake outlines on the default base fills.
    hierarchy = default_project_config()
    visible_types = {"ocean", "land", "lake", "coastline", "boundary"}
    hierarchy = hierarchy.model_copy(
        update={
            "map": hierarchy.map.model_copy(update={"region": (103.0, 127.0, 23.0, 46.0)}),
            "layers": tuple(
                layer.model_copy(update={"visible": layer.type in visible_types})
                for layer in hierarchy.layers
            ),
        }
    )
    hierarchy_payload, hierarchy_extra = render_export_bytes(
        hierarchy, load_project_data(hierarchy, ROOT), ROOT, fmt="png", dpi=200
    )
    hierarchy_path = OUTPUT / "natural-earth-boundary-hierarchy-east-asia.png"
    hierarchy_path.write_bytes(hierarchy_payload)
    Image.open(io.BytesIO(hierarchy_payload)).convert("L").save(
        OUTPUT / "natural-earth-boundary-hierarchy-east-asia-grayscale.png"
    )

    svg_counts = _svg_counts((OUTPUT / exports["svg"]["file"]).read_bytes())
    pdf_styles = _pdf_cairo_styles(OUTPUT / exports["pdf"]["file"])
    raster_diff = _compare_pdf_raster(
        OUTPUT / exports["png"]["file"], OUTPUT / exports["pdf"]["file"], DPI
    )

    style_layers = []
    for layer in light.layers:
        style_layers.append({
            "id": layer.id, "type": layer.type, "visible": layer.visible,
            "color": getattr(layer, "color", None),
            "linewidth": getattr(layer, "linewidth", None),
            "linestyle": getattr(layer, "linestyle", None),
            "edgecolor": getattr(layer, "edgecolor", None),
            "halo": getattr(layer, "halo", None),
            "colormap": getattr(layer, "colormap", None),
            "hillshade": getattr(layer, "hillshade", None),
            "zorder": getattr(layer, "zorder", None),
        })
    colors = {"coastline": "#454545", "fault": "#000000", "country": "#777777", "admin1": "#999999", "lake_edge": "#808080"}
    evidence = {
        "date": "2026-12-20",
        "source": "tests/fixtures/synthetic/seiscanvas.toml (synthetic, not real tomography)",
        "dpi": DPI,
        "image": exports["png"]["image_metadata"]["image"],
        "scientific": {
            "model": light.view.model, "parameter": light.view.parameter, "depth": light.view.depth,
            "mode": light.view.mode, "colormap": light.colormap.name,
            "terrain_colormap": "Greys", "terrain_hillshade": True,
        },
        "styles": style_layers,
        "exports": {
            fmt: {"file": data["file"], "bytes": data["bytes"], "sha256": data["sha256"]}
            for fmt, data in exports.items()
        },
        "metadata_equal_across_png_pdf_svg": metadata_equal,
        "svg_stroke_color_counts": svg_counts,
        "pdf_cairo_styles": pdf_styles,
        "pdf_raster_vs_png": raster_diff,
        "contrast_on_white": {name: _contrast_on_white(color) for name, color in colors.items()},
        "pt_to_px_at_dpi": {"0.25": round(0.25 * DPI / 72, 2), "0.30": round(0.30 * DPI / 72, 2), "0.35": round(0.35 * DPI / 72, 2), "0.50": round(0.50 * DPI / 72, 2), "0.85": round(0.85 * DPI / 72, 2)},
        "optional_halo": {"default": False, "enabled_in_dark_halo_sample": True, "extra_total_width_pt": 0.6},
        "boundary_hierarchy_sample": {
            "file": hierarchy_path.name, "region": [103.0, 127.0, 23.0, 46.0],
            "dpi": 200, "image": hierarchy_extra["image_metadata"]["image"],
            "visible_types": sorted(visible_types), "no_model": hierarchy.view.model is None,
        },
    }
    (OUTPUT / "geographic-styling-evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"output": str(OUTPUT), "metadata_equal": metadata_equal, "svg": svg_counts, "pdf_raster": raster_diff}, ensure_ascii=False))


if __name__ == "__main__":
    main()
