#!/usr/bin/env python3
"""FV-4 cross-platform smoke: app startup, draw, font fallback and exports.

Designed for the GitHub Actions macOS/Windows/Linux matrix. It uses a temp copy
of the supplied synthetic suite and never writes the repository data.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from seiscanvas import __version__
from seiscanvas.project.config import default_project_config, load_project_file
from seiscanvas.render.engine import render_export_bytes
from seiscanvas.render.publication import PUBLICATION_FONT_CHAIN
from seiscanvas.server.app import create_app
from seiscanvas.server.state import ProjectState

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "tests/fixtures/synthetic"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="seiscanvas-fv4-") as temporary:
        project = Path(temporary) / "project"
        shutil.copytree(SUITE, project)
        loaded = load_project_file(project / "seiscanvas.toml")
        config = loaded.config.model_copy(
            update={
                "style": default_project_config().style,
                "layout": loaded.config.layout.model_copy(update={"width_cm": 12.0}),
            }
        )
        # Install/state startup via the real HTTP app (TestClient avoids binding
        # a public port; the CLI web path is exercised by the workflow step).
        with TestClient(create_app(config, source_path=loaded.path)) as client:
            health = client.get("/api/health")
            assert health.status_code == 200 and health.json() == {
                "status": "ok",
                "version": __version__,
            }
            project_response = client.get("/api/project")
            assert project_response.status_code == 200
            assert project_response.json()["app_version"] == "0.1.0"
            preview = client.post("/api/render/preview")
            assert preview.status_code == 200, preview.text
            preview_meta = preview.json()["metadata"]
            assert preview_meta["image"]["dpi"] == 150

        state = ProjectState(config, source_path=loaded.path)
        rendered = state.render_map()
        assert rendered.png.startswith(b"\x89PNG\r\n\x1a\n")
        assert rendered.metadata.image.width_px == round(12.0 / 2.54 * 150)
        assert rendered.metadata.font.requested == "Helvetica"
        assert rendered.metadata.font.resolved in PUBLICATION_FONT_CHAIN

        section_config = config.model_copy(
            update={"view": config.view.model_copy(update={"type": "section"})}
        )
        section_state = ProjectState(section_config, source_path=loaded.path)
        section = section_state.render_section()
        assert section.png.startswith(b"\x89PNG\r\n\x1a\n")
        assert section.metadata.section.samples == config.section.samples

        # Explicit missing family must fall back and report substitution.
        missing = default_project_config().style.model_copy(
            update={"font_family": "SeisCanvas FV4 Missing Font 42"}
        )
        fallback_state = ProjectState(
            config.model_copy(update={"style": missing}), source_path=loaded.path
        )
        fallback = fallback_state.render_map()
        assert fallback.metadata.font.substituted is True
        assert fallback.metadata.font.resolved != missing.font_family
        assert fallback.metadata.font.resolved in PUBLICATION_FONT_CHAIN

        exports: dict[str, dict] = {}
        for fmt in ("png", "pdf", "svg"):
            payload, extra = render_export_bytes(
                config, state.data, state.base_dir, target="map", fmt=fmt, dpi=300
            )
            if fmt == "png":
                # Validate from bytes without writing a repo artifact.
                from io import BytesIO

                with Image.open(BytesIO(payload)) as image:
                    assert image.size[0] == 1417 and round(image.info["dpi"][0]) == 300
                assert payload.startswith(b"\x89PNG\r\n\x1a\n")
            elif fmt == "pdf":
                assert payload.startswith(b"%PDF")
                assert b"/CIDFontType2" in payload and b"/Type3" not in payload
            else:
                assert payload.lstrip().startswith(b"<?xml")
                root = ET.fromstring(payload)
                svg_ns = "{http://www.w3.org/2000/svg}"
                assert len(list(root.iter(svg_ns + "text"))) > 10
                assert b"Helvetica" in payload
            exports[fmt] = {
                "bytes": len(payload),
                "dpi": int(extra["dpi"]),
                "width_px": extra["image_metadata"]["image"]["width_px"],
            }

        result = {
            "status": "passed",
            "app_version": __version__,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "system": platform.system(),
            "machine": platform.machine(),
            "font_requested": rendered.metadata.font.requested,
            "font_resolved": rendered.metadata.font.resolved,
            "font_substituted": rendered.metadata.font.substituted,
            "fallback_requested": fallback.metadata.font.requested,
            "fallback_resolved": fallback.metadata.font.resolved,
            "fallback_substituted": fallback.metadata.font.substituted,
            "checks": {
                "health_ok": True,
                "project_api": True,
                "preview_api": True,
                "map_render": True,
                "section_render": True,
                "missing_font_fallback": True,
                "exports": exports,
            },
            "environment": {
                "cwd": os.getcwd(),
                "mplconfigdir": os.environ.get("MPLCONFIGDIR"),
            },
        }
        text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text, encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
