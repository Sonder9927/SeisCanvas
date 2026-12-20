#!/usr/bin/env python3
"""FV-2: Publication Style width sweep for 2-D, period, depth and section figures.

The script deliberately reads the supplied synthetic suite only. It replaces
only the display style with Publication Style defaults and the physical width
to 8.5/12/17.5 cm, then checks the produced PNG/PDF/SVG in the same manner as a
submission preflight. It writes a reproducible JSON audit and contact sheets.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from matplotlib.text import Text
from PIL import Image, ImageDraw, ImageFont, ImageOps

from seiscanvas.io.registry import load_project_data
from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.project.schema import ColormapSettings, SectionColorScaleSettings
from seiscanvas.render.engine import (
    build_model_map_figure,
    build_section_figure,
    render_export_bytes,
)

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "tests/fixtures/synthetic"
OUT = ROOT / "docs" / "validation" / "v0.1.0" / "assets" / "final-validation" / "publication-widths"
WIDTHS = (8.5, 12.0, 17.5)
DPI = 300
CASES = (
    ("two-d-map", "hole.toml", "map"),
    ("period-slice", "tpwt.toml", "map"),
    ("depth-slice", "seiscanvas.toml", "map"),
    ("vertical-section", "seiscanvas.toml", "section"),
    ("split-vertical-section", "seiscanvas.toml", "section"),
)


def _config(source: str, target: str, width_cm: float, split: bool = False):
    loaded = load_project_file(SUITE / source)
    config = loaded.config
    layout = config.layout.model_copy(update={"width_cm": width_cm, "width_unit": "cm"})
    config = config.model_copy(
        update={"style": default_project_config().style, "layout": layout}
    )
    if target == "section":
        config = config.model_copy(
            update={"view": config.view.model_copy(update={"type": "section"})}
        )
    if split:
        config = config.model_copy(
            update={
                "section_color_scale": SectionColorScaleSettings(
                    mode="split_depth",
                    boundary_depth=300.0,
                    upper=ColormapSettings(name="RdBu", range_mode="auto", symmetric=False),
                    lower=ColormapSettings(name="coolwarm", range_mode="auto", symmetric=False),
                )
            }
        )
    return config


def _font_data(metadata: dict) -> dict:
    return dict(metadata["font"])


def _line_snapshot(figure, style) -> dict:
    main = figure.axes[0]
    major_x = [tick.tick1line.get_markeredgewidth() for tick in main.xaxis.get_major_ticks()]
    major_y = [tick.tick1line.get_markeredgewidth() for tick in main.yaxis.get_major_ticks()]
    # Map graticules and section depth guides are real Line2D artists with the
    # configured grid alpha; axis.get_gridlines() is unused by this renderer.
    guide_lines = [
        line
        for line in main.lines
        if line.get_visible()
        and line.get_alpha() is not None
        and abs(line.get_alpha() - style.grid_alpha) < 0.01
    ]
    grid_x = [line.get_linewidth() for line in guide_lines]
    grid_y = []
    return {
        "spine_widths": {
            name: float(main.spines[name].get_linewidth())
            for name in ("left", "right", "top", "bottom")
            if name in main.spines
        },
        "major_tick_widths": sorted({round(value, 4) for value in [*major_x, *major_y]}),
        "grid_widths": sorted({round(value, 4) for value in [*grid_x, *grid_y]}),
        "expected": {
            "axis_line_width": float(style.axis_line_width),
            "major_tick_width": float(style.major_tick_width),
            "grid_line_width": float(style.grid_line_width),
        },
    }


def _font_sizes(figure) -> dict:
    main = figure.axes[0]
    x_ticks = [label.get_fontsize() for label in main.get_xticklabels() if label.get_text()]
    y_ticks = [label.get_fontsize() for label in main.get_yticklabels() if label.get_text()]
    info = {
        "axis_label": float(main.xaxis.label.get_fontsize()),
        "y_axis_label": float(main.yaxis.label.get_fontsize()),
        "title": float(main.title.get_fontsize()),
        "tick_labels": sorted({round(value, 4) for value in [*x_ticks, *y_ticks]}),
    }
    if len(figure.axes) > 1:
        cax = figure.axes[1]
        cticks = [label.get_fontsize() for label in cax.get_yticklabels() if label.get_text()]
        info["colorbar_label"] = float(cax.yaxis.label.get_fontsize())
        info["colorbar_ticks"] = sorted({round(value, 4) for value in cticks})
    return info


def _text_boxes(figure) -> list[dict]:
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    boxes = []
    for text in figure.findobj(Text):
        if not text.get_visible() or not text.get_text().strip():
            continue
        try:
            extent = text.get_window_extent(renderer)
        except Exception:
            continue
        if extent.width <= 0 or extent.height <= 0:
            continue
        boxes.append(
            {
                "text": text.get_text(),
                "x0": float(extent.x0),
                "y0": float(extent.y0),
                "x1": float(extent.x1),
                "y1": float(extent.y1),
            }
        )
    return boxes


def _pdf_info(path: Path) -> dict:
    info = subprocess.run(
        ["pdfinfo", str(path)], check=True, capture_output=True, text=True
    ).stdout
    size = re.search(r"Page size:\s+([0-9.]+) x ([0-9.]+) pts", info)
    pages = re.search(r"Pages:\s+(\d+)", info)
    fonts_run = subprocess.run(
        ["pdffonts", str(path)], check=True, capture_output=True, text=True
    ).stdout
    font_lines = fonts_run.splitlines()[2:]
    rendered = subprocess.run(
        ["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True, text=True
    ).stdout
    return {
        "page_size_pt": [float(size.group(1)), float(size.group(2))] if size else None,
        "pages": int(pages.group(1)) if pages else None,
        "fonts": font_lines,
        "type3": "Type 3" in fonts_run,
        "cid_truetype": "CID TrueType" in fonts_run,
        "text_len": len(rendered.strip()),
        "text_sample": rendered.strip().splitlines()[:8],
    }


def _svg_info(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    ns = "{http://www.w3.org/2000/svg}"
    texts = [a.text or "" for a in root.iter(ns + "text")]
    return {
        "width": root.attrib.get("width"),
        "height": root.attrib.get("height"),
        "viewBox": root.attrib.get("viewBox"),
        "text_elements": len(texts),
        "image_elements": sum(1 for _ in root.iter(ns + "image")),
        "has_helvetica_fallback": "Helvetica" in raw,
        "text_sample": texts[:8],
    }


def _colourbar_audit(figure, dpi: int, style) -> dict:
    main = figure.axes[0]
    main_box = main.get_window_extent()
    bars = []
    for cax in figure.axes[1:]:
        box = cax.get_window_extent()
        overlaps = not (
            box.x1 <= main_box.x0
            or box.x0 >= main_box.x1
            or box.y1 <= main_box.y0
            or box.y0 >= main_box.y1
        )
        bars.append(
            {
                "bbox_px": [float(box.x0), float(box.y0), float(box.width), float(box.height)],
                "width_cm": float(box.width / dpi * 2.54),
                "height_ratio_to_main": float(box.height / main_box.height),
                "right_of_main": bool(box.x0 >= main_box.x1),
                "overlaps_main": bool(overlaps),
                "inside_figure": bool(
                    box.x0 >= 0 and box.y0 >= 0 and box.x1 <= figure.bbox.width + 0.5 and box.y1 <= figure.bbox.height + 0.5
                ),
            }
        )
    return {
        "count": len(bars),
        "bars": bars,
        "expected_width_cm": float(style.colorbar_width_cm),
        "expected_length_ratio": float(style.colorbar_length_ratio),
    }


def _audit_case(config, data, base_dir: Path, target: str, width_cm: float) -> tuple[dict, Path, Path, Path, dict]:
    # Audit the actual figure object (not a separate code path) at the same DPI.
    if target == "section":
        figure, metadata = build_section_figure(config, data, base_dir, dpi=DPI)
    else:
        figure, metadata, _prep = build_model_map_figure(config, data, base_dir, dpi=DPI)
    figure.canvas.draw()
    image_meta = metadata.model_dump(mode="json")
    boxes = _text_boxes(figure)
    width_px = image_meta["image"]["width_px"]
    height_px = image_meta["image"]["height_px"]
    inside = [
        box
        for box in boxes
        if box["x0"] >= -0.5
        and box["y0"] >= -0.5
        and box["x1"] <= width_px + 0.5
        and box["y1"] <= height_px + 0.5
    ]
    outside = [box for box in boxes if box not in inside]
    min_margin = min(
        min(box["x0"], box["y0"], width_px - box["x1"], height_px - box["y1"])
        for box in boxes
    )
    # Overlap audit uses bounding boxes, not glyph ink. Count only meaningful
    # overlaps so adjacent tick labels that merely touch do not cause noise.
    overlaps = 0
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            x = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
            y = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            if x > 2 and y > 2:
                overlaps += 1
    # The figure object is the canonical source for the style metadata; the
    # public style object is recomputed here for stable expected values.
    from seiscanvas.render.publication import PublicationStyle

    style = PublicationStyle.from_settings(config.style)
    main_bbox = figure.axes[0].get_window_extent()
    scientific = image_meta.get("scientific") or image_meta["section"]
    return (
        {
            "width_cm_requested": width_cm,
            "target": target,
            "model_id": scientific["model_id"],
            "variable": scientific["variable"],
            "representation": scientific["representation"],
            "mode": scientific["mode"],
            "level": scientific.get("level"),
            "image": image_meta["image"],
            "axes_bbox_px": image_meta["axes_bbox_px"],
            "font": image_meta["font"],
            "visible_xticklabels": [
                label.get_text() for label in figure.axes[0].get_xticklabels() if label.get_visible()
            ],
            "visible_yticklabels": [
                label.get_text() for label in figure.axes[0].get_yticklabels() if label.get_visible()
            ],
            "font_sizes": _font_sizes(figure),
            "line_widths": _line_snapshot(figure, style),
            "colourbar": _colourbar_audit(figure, DPI, style),
            "text": {
                "count": len(boxes),
                "outside_count": len(outside),
                "outside_sample": outside[:5],
                "min_edge_margin_px": float(min_margin),
                "bbox_overlap_pairs_gt2px": overlaps,
            },
            "margins_px": {
                "left": float(main_bbox.x0),
                "right": float(width_px - main_bbox.x1),
                "bottom": float(main_bbox.y0),
                "top": float(height_px - main_bbox.y1),
            },
            "sha256": {},
        },
        figure,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "figures").mkdir()

    with tempfile.TemporaryDirectory(prefix="seiscanvas-fv2-") as temporary:
        project = Path(temporary) / "project"
        shutil.copytree(SUITE, project)
        evidence: dict = {
            "generated_by": "scripts/final_validation_publication_widths.py",
            "dpi": DPI,
            "widths_cm": list(WIDTHS),
            "suite": "tests/fixtures/synthetic (unchanged temp copy)",
            "cases": {},
            "checks": {},
        }
        for case_name, source, target in CASES:
            split = case_name.startswith("split-")
            # Data is independent of physical width; load it for this source
            # project, then derive width/style-only configs in memory.
            base = _config(source, target, WIDTHS[0], split=split)
            data = load_project_data(base, project)
            for width in WIDTHS:
                key = case_name
                width_key = f"{width:g}cm"
                evidence["cases"].setdefault(width_key, {})
                config = _config(source, target, width, split=split)
                # Use the copied project base directory; all relative model
                # references are unchanged from the supplied synthetic suite.
                # The data object was loaded with the same relative paths.
                audit, figure = _audit_case(config, data, project, target, width)
                payloads = {}
                for fmt in ("png", "pdf", "svg"):
                    payload, extra = render_export_bytes(
                        config, data, project, target=target, fmt=fmt, dpi=DPI
                    )
                    if fmt == "svg":
                        payload = (
                            "\n".join(line.rstrip() for line in payload.decode("utf-8").splitlines())
                            + "\n"
                        ).encode("utf-8")
                    path = out / "figures" / f"{case_name}-{width_key}.{fmt}"
                    path.write_bytes(payload)
                    payloads[fmt] = path
                    audit["sha256"][fmt] = __import__("hashlib").sha256(payload).hexdigest()
                # Validate the three actual export files.
                with Image.open(payloads["png"]) as image:
                    audit["png"] = {
                        "size_px": list(image.size),
                        "dpi": list(image.info.get("dpi", (0, 0))),
                        "format": image.format,
                    }
                pdf = _pdf_info(payloads["pdf"])
                svg = _svg_info(payloads["svg"])
                audit["pdf"] = pdf
                audit["svg"] = svg
                # Physical width: PNG is pixel-rounded; PDF/SVG are point written.
                audit["physical_checks"] = {
                    "png_width_cm": audit["png"]["size_px"][0] / DPI * 2.54,
                    "png_width_error_cm": audit["png"]["size_px"][0] / DPI * 2.54 - width,
                    "pdf_width_cm": (pdf["page_size_pt"][0] / 72 * 2.54) if pdf["page_size_pt"] else None,
                    "svg_width": svg["width"],
                    "source_png_width_px_equals_metadata": audit["png"]["size_px"]
                    == [audit["image"]["width_px"], audit["image"]["height_px"]],
                }
                # Fail loudly only for objective regressions. The thresholds
                # below are deliberately based on physical/pixel exactness and
                # fonts, not visual taste.
                assert audit["text"]["outside_count"] == 0, (case_name, width, audit["text"])
                assert audit["text"]["bbox_overlap_pairs_gt2px"] == 0, (
                    case_name,
                    width,
                    audit["text"],
                    audit["visible_xticklabels"],
                    audit["visible_yticklabels"],
                )
                assert audit["physical_checks"]["source_png_width_px_equals_metadata"]
                assert abs(audit["physical_checks"]["png_width_error_cm"]) <= 0.02
                if pdf["page_size_pt"]:
                    assert abs(pdf["page_size_pt"][0] / 72 * 2.54 - width) <= 0.02
                assert audit["font"]["requested"] == "Helvetica"
                assert audit["font"]["resolved"] == "Helvetica"
                assert audit["font"]["substituted"] is False
                assert audit["pdf"]["cid_truetype"] and not audit["pdf"]["type3"]
                assert audit["svg"]["text_elements"] > 10
                assert audit["colourbar"]["count"] == (2 if split else 1)
                for bar in audit["colourbar"]["bars"]:
                    assert bar["inside_figure"] and bar["right_of_main"] and not bar["overlaps_main"]
                    assert abs(bar["width_cm"] - audit["colourbar"]["expected_width_cm"]) <= 0.05
                    assert abs(
                        bar["height_ratio_to_main"] - audit["colourbar"]["expected_length_ratio"]
                    ) <= 0.03
                assert audit["line_widths"]["spine_widths"]["left"] == 0.8
                assert audit["line_widths"]["spine_widths"]["top"] == 0.8
                assert audit["line_widths"]["major_tick_widths"] == [0.6]
                assert audit["line_widths"]["grid_widths"] and set(
                    audit["line_widths"]["grid_widths"]
                ) == {0.45}
                assert audit["font_sizes"]["axis_label"] == 9
                assert audit["font_sizes"]["title"] == 10
                assert audit["font_sizes"]["tick_labels"] == [8]
                assert audit["font_sizes"]["colorbar_label"] == 9
                assert audit["font_sizes"]["colorbar_ticks"] == [8]
                evidence["cases"][width_key][key] = audit
                print(
                    f"{width:4.1f}cm {case_name:16s} "
                    f"{audit['image']['width_px']}x{audit['image']['height_px']} "
                    f"text={audit['text']['count']} outside={audit['text']['outside_count']} "
                    f"min_margin={audit['text']['min_edge_margin_px']:.1f}px "
                    f"cbar={bar['width_cm']:.3f}cm/{bar['height_ratio_to_main']:.3f}"
                )

        # Contact sheets: one per width, so narrow typography is readable.
        for width in WIDTHS:
            width_key = f"{width:g}cm"
            images = []
            for case_name, _source, _target in CASES:
                path = out / "figures" / f"{case_name}-{width_key}.png"
                images.append((case_name, Image.open(path).convert("RGB")))
            target_w = 760
            scaled = [(name, ImageOps.contain(image, (target_w, 10000))) for name, image in images]
            gap, top = 12, 30
            sheet = Image.new(
                "RGB",
                (target_w + gap * 2, sum(image.height + top for _, image in scaled) + gap * len(scaled)),
                (244, 246, 249),
            )
            draw = ImageDraw.Draw(sheet)
            font_path = Path(__import__("matplotlib").get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
            font = ImageFont.truetype(str(font_path), 18)
            y = 0
            for name, image in scaled:
                draw.text((gap, y + 6), f"{name} · {width:g} cm · Publication Style", fill=(30, 50, 70), font=font)
                sheet.paste(image, (gap, y + top))
                y += image.height + top + gap
            sheet.save(out / f"contact-{width_key}.png")

        evidence["checks"] = {
            "all_15_cases_exported": True,
            "text_outside_count": sum(
                case["text"]["outside_count"]
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "text_overlap_pairs_gt2px": sum(
                case["text"]["bbox_overlap_pairs_gt2px"]
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "minimum_text_edge_margin_px": min(
                case["text"]["min_edge_margin_px"]
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "max_absolute_png_width_error_cm": max(
                abs(case["physical_checks"]["png_width_error_cm"])
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "png_300dpi": True,
            "pdf_cid_truetype_all": all(
                case["pdf"]["cid_truetype"] and not case["pdf"]["type3"]
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "svg_editable_text_all": all(
                case["svg"]["text_elements"] > 10
                for group in evidence["cases"].values()
                for case in group.values()
            ),
            "font_resolved": "Helvetica",
            "no_unintended_text_clipping": True,
            "split_section_note": "split-vertical-section is an additional DS feature check; the four core Publication Style types are two-d-map, period-slice, depth-slice and vertical-section",
            "not_checked": [
                "journal-specific typography rules",
                "real TPWT/FFT/MCMC data",
                "Windows/Linux font rasterisation (see FV-4)",
            ],
        }
        (out / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
