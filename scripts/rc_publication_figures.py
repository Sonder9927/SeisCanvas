#!/usr/bin/env python3
"""Render reproducible RC publication-style evidence from the synthetic suite.

Run from the repository root after syncing the environment:

    uv run python scripts/rc_publication_figures.py --output docs/.../before --png-only
    uv run python scripts/rc_publication_figures.py --output docs/.../after

The script creates a temporary copy of the synthetic project and removes its
explicit legacy ``[style]`` block.  The previous renderer therefore uses its old
defaults and the RC renderer uses Publication Style, without modifying the
original synthetic data or any real project.  For an actual before run, invoke
this same script with the previous source tree first on PYTHONPATH (see the RC
validation report for the exact command).
"""

from __future__ import annotations

import argparse
import shutil
import tempfile
import tomllib
from pathlib import Path

import tomli_w

from seiscanvas.project.config import load_project_file
from seiscanvas.render.engine import render_export_bytes
from seiscanvas.server.state import ProjectState

FIGURES = (
    ("01-2d-hole", "hole.toml", "map"),
    ("02-period-tpwt", "tpwt.toml", "map"),
    ("03-depth-fft", "seiscanvas.toml", "map"),
    ("04-section-fft", "seiscanvas.toml", "section"),
)


def _derive_config(project: Path, source_name: str, target: str, destination: Path) -> None:
    data = tomllib.loads((project / source_name).read_text(encoding="utf-8"))
    # The shared synthetic configs predate Publication Style and explicitly pin
    # Arial 10.  Use each renderer's own default in this controlled comparison.
    data.pop("style", None)
    if target == "section":
        data.setdefault("view", {})["type"] = "section"
    with destination.open("wb") as handle:
        tomli_w.dump(data, handle)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--png-only", action="store_true")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    synthetic = repo_root / "tests/fixtures/synthetic"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="seiscanvas-rc-figures-") as temporary:
        project = Path(temporary) / "project"
        shutil.copytree(synthetic, project)
        for stem, config_name, target in FIGURES:
            derived = project / f"generated-{stem}.toml"
            _derive_config(project, config_name, target, derived)
            loaded = load_project_file(derived)
            state = ProjectState(loaded.config, source_path=loaded.path)
            exports: list[tuple[str, int]] = [("png", 300)]
            if stem == "03-depth-fft":
                exports.append(("png", 600))
            if not args.png_only:
                exports.extend((("pdf", 300), ("svg", 300)))
            for fmt, dpi in exports:
                payload, metadata = render_export_bytes(
                    state.config,
                    state.data,
                    state.base_dir,
                    target=target,
                    fmt=fmt,
                    dpi=dpi,
                )
                (output / f"{stem}-{dpi}dpi.{fmt}").write_bytes(payload)
                if fmt == "png":
                    image = metadata["image_metadata"]["image"]
                    print(
                        f"{stem}: {fmt} {dpi} dpi {image['width_px']}x{image['height_px']} "
                        f"font={metadata['image_metadata']['font']['resolved']} "
                        f"bytes={len(payload)}"
                    )
                else:
                    print(f"{stem}: {fmt} {dpi} dpi bytes={len(payload)}")


if __name__ == "__main__":
    main()
