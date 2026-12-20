#!/usr/bin/env python3
"""Render the three dual-color-scale comparison figures from synthetic fixtures.

Uses only the existing shallow synthetic MCMC model and the deterministic Moho
surface in tests/fixtures/dual_color_scale; no original synthetic data is changed.
Writes PNG/PDF/SVG plus a machine-readable evidence JSON.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.project.schema import ColormapSettings, ModelSettings, SectionColorScaleSettings
from seiscanvas.render.engine import render_export_bytes
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC = ROOT / "tests/fixtures/synthetic"
MOHO = ROOT / "tests" / "fixtures" / "dual_color_scale" / "moho_grid.csv"
MOHO_MISSING = ROOT / "tests" / "fixtures" / "dual_color_scale" / "moho_scatter_west_only.csv"


def _band(name: str) -> ColormapSettings:
    return ColormapSettings(name=name, range_mode="auto", symmetric=False, show_colorbar=True)


def _base_config():
    loaded = load_project_file(SYNTHETIC / "seiscanvas.toml")
    base = loaded.config
    return base.model_copy(
        update={
            "style": default_project_config().style,
            "view": base.view.model_copy(
                update={
                    "type": "section",
                    "model": "mcmc",
                    "parameter": "vs",
                    "depth": 100.0,
                    "mode": "absolute",
                    "period": None,
                }
            ),
            "section": base.section.model_copy(
                update={"depth_range": (0.0, 200.0), "samples": 201, "aspect": "auto"}
            ),
            "colormap": ColormapSettings(
                name="RdBu",
                range_mode="auto",
                symmetric=False,
                show_colorbar=True,
                colorbar_position="right",
                colorbar_label=None,
                ticks=None,
            ),
        }
    )


def _moho(path: Path = MOHO) -> ModelSettings:
    return ModelSettings.model_validate(
        {
            "id": "moho",
            "name": "Synthetic undulating Moho",
            "path": str(path),
            "format": "table",
            "header": True,
            "delimiter": "comma",
            "columns": {
                "longitude": "longitude",
                "latitude": "latitude",
                "depth": "moho_depth",
            },
            "units": {"moho_depth": "km"},
            "representation": "absolute",
            "quantity": "moho_depth",
            "depth_datum": "sea_level",
            "depth_positive": "down",
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs" / "validation" / "v0.1.0" / "assets" / "release-candidate" / "dual-color-scale" / "figures",
    )
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="seiscanvas-ds-figures-") as temporary:
        project = Path(temporary) / "project"
        shutil.copytree(SYNTHETIC, project)

        missing_scale = SectionColorScaleSettings(
            mode="split_moho",
            moho_model="moho",
            moho_variable="moho_depth",
            upper=_band("RdBu"),
            lower=_band("coolwarm"),
            boundary_visible=True,
            boundary_color="#111827",
            boundary_linewidth=0.8,
            boundary_linestyle="dashed",
        )
        modes = {
            "uniform": _base_config(),
            "fixed-depth": _base_config().model_copy(
                update={
                    "section_color_scale": SectionColorScaleSettings(
                        mode="split_depth",
                        boundary_depth=60.0,
                        upper=_band("RdBu"),
                        lower=_band("coolwarm"),
                        boundary_visible=True,
                        boundary_color="#111827",
                        boundary_linewidth=0.8,
                        boundary_linestyle="dashed",
                    )
                }
            ),
            "moho-dynamic": _base_config().model_copy(
                update={
                    "section_color_scale": SectionColorScaleSettings(
                        mode="split_moho",
                        moho_model="moho",
                        moho_variable="moho_depth",
                        upper=_band("RdBu"),
                        lower=_band("coolwarm"),
                        boundary_visible=True,
                        boundary_color="#111827",
                        boundary_linewidth=0.8,
                        boundary_linestyle="dashed",
                    ),
                    "models": (*_base_config().models, _moho()),
                }
            ),
            "moho-missing": _base_config().model_copy(
                update={
                    "section_color_scale": missing_scale,
                    "models": (*_base_config().models, _moho(MOHO_MISSING)),
                }
            ),
        }
        evidence: dict[str, object] = {
            "source": "Synthetic MCMC 8-depth model, shallow section A=(109,33) to A′=(115,37), 0–200 km, 201 samples",
            "style": "Publication Style defaults (Helvetica, 9 pt base); 18 cm physical width",
            "moho": "tests/fixtures/dual_color_scale/moho_grid.csv (deterministic synthetic undulating surface; no observations)",
            "modes": {},
        }
        for name, config in modes.items():
            # No need to save a project for rendering; source_path only anchors
            # relative model data. The base dir is the temporary suite copy.
            state = ProjectState(config, source_path=project / "seiscanvas.toml")
            for fmt, dpi in (("png", 300), ("pdf", 300), ("svg", 300)):
                payload, extra = render_export_bytes(
                    state.config, state.data, state.base_dir, target="section", fmt=fmt, dpi=dpi
                )
                if fmt == "svg":
                    # Matplotlib leaves spaces at many line ends in path data.
                    # Strip them without changing the SVG command stream so the
                    # tracked evidence stays clean under `git diff --check`.
                    payload = (
                        "\n".join(line.rstrip() for line in payload.decode("utf-8").splitlines())
                        + "\n"
                    ).encode("utf-8")
                (out / f"{name}-{dpi}dpi.{fmt}").write_bytes(payload)
                if fmt == "png":
                    evidence["modes"][name] = {
                        "png": f"{name}-{dpi}dpi.png",
                        "pdf": f"{name}-{dpi}dpi.pdf",
                        "svg": f"{name}-{dpi}dpi.svg",
                        "metadata": extra["image_metadata"],
                    }
            scale_meta = evidence["modes"][name]["metadata"].get("section_color_scale") or {}
            print(name, "section scale", scale_meta.get("mode", "uniform"))

    # A compact three-way comparison sheet at screen-readable size.
    order = ["uniform", "fixed-depth", "moho-dynamic"]
    imgs = [Image.open(out / f"{name}-300dpi.png").convert("RGB") for name in order]
    target_w = 760
    scaled = [ImageOps.contain(image, (target_w, 10000)) for image in imgs]
    gap = 14
    top = 52
    width = sum(image.width for image in scaled) + gap * (len(scaled) - 1)
    height = max(image.height for image in scaled) + top
    sheet = Image.new("RGB", (width, height), (244, 246, 249))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(
        str(Path(__file__).resolve().parents[1] / ".venv/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf"),
        22,
    )
    captions = ["Uniform · one RdBu scale", "Fixed-depth dual · boundary 60 km", "Moho dynamic dual · crust / mantle"]
    x = 0
    for image, caption in zip(scaled, captions, strict=True):
        draw.text((x + 12, 12), caption, fill=(30, 50, 70), font=font)
        sheet.paste(image, (x, top))
        x += image.width + gap
    sheet.save(out / "three-way-comparison.png")
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
