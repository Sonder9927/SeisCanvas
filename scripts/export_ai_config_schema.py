#!/usr/bin/env python3
"""Emit/check the schema-derived snapshot in both AI configuration guides.

Human-maintained sections describe science and workflow.  This snapshot is
generated from the actual Pydantic defaults and Literal constraints so guides
cannot silently drift from the implemented v1 schema.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import types
from pathlib import Path
from typing import Annotated, Literal, Union, get_args, get_origin, get_type_hints

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs" / "ai" / "CONFIGURATION.md", ROOT / "docs" / "ai" / "CONFIGURATION.zh-CN.md"]
BEGIN = "<!-- BEGIN GENERATED SCHEMA SNAPSHOT -->"
END = "<!-- END GENERATED SCHEMA SNAPSHOT -->"
BLOCK = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if k != "resolution_errors"}
    if isinstance(value, tuple):
        return [_clean(item) for item in value]
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _literal_values(annotation) -> list[object] | None:
    origin = get_origin(annotation)
    if origin is Annotated:
        return _literal_values(get_args(annotation)[0])
    if origin is Literal:
        return list(get_args(annotation))
    args = get_args(annotation)
    if origin is types.UnionType or origin is Union:
        found: list[object] = []
        for arg in args:
            if arg is type(None):
                continue
            items = _literal_values(arg)
            if items is None:
                return None
            found.extend(items)
        return found
    return None


def snapshot() -> dict:
    from seiscanvas.project.config import default_project_config
    from seiscanvas.project.schema import (
        ColormapSettings,
        ExportSettings,
        InterpolationSettings,
        LayoutSettings,
        MapSettings,
        MaskSettings,
        ModelFileSettings,
        ModelSettings,
        ReferenceSettings,
        SectionColorScaleSettings,
        SectionSettings,
        ViewSettings,
    )

    default_config = _clean(default_project_config().model_dump(mode="json", exclude_none=True))
    model_defaults = _clean(
        ModelSettings(id="example", name="example", path="data/model.nc").model_dump(mode="json")
    )
    for key in ("id", "name", "path", "files"):
        model_defaults.pop(key, None)
    file_defaults = _clean(ModelFileSettings(path="data/slice.nc").model_dump(mode="json"))
    reference_defaults = _clean(ReferenceSettings().model_dump(mode="json", exclude_none=True))
    section_defaults = _clean(SectionSettings(start=(0.0, 0.0), end=(1.0, 0.0)).model_dump(mode="json"))
    literal_targets = [
        ("map.projection", MapSettings, "projection"),
        ("map.region", None, None),
        ("view.type", ViewSettings, "type"),
        ("view.mode", ViewSettings, "mode"),
        ("colormap.range_mode", ColormapSettings, "range_mode"),
        ("colormap.scope", ColormapSettings, "scope"),
        ("colormap.colorbar_position", ColormapSettings, "colorbar_position"),
        ("colormap.extend", ColormapSettings, "extend"),
        ("interpolation.method", InterpolationSettings, "method"),
        ("mask.method", MaskSettings, "method"),
        ("layout.width_unit", LayoutSettings, "width_unit"),
        ("export.format", ExportSettings, "format"),
        ("model.format", ModelSettings, "format"),
        ("model.representation", ModelSettings, "representation"),
        ("model.topology", ModelSettings, "topology"),
        ("model.depth_positive", ModelSettings, "depth_positive"),
        ("section.sampling", SectionSettings, "sampling"),
        ("section_color_scale.mode", SectionColorScaleSettings, "mode"),
        ("reference.method", ReferenceSettings, "method"),
        ("reference.region", ReferenceSettings, "region"),
        ("reference.weighting", ReferenceSettings, "weighting"),
        ("layer.type", None, None),
    ]
    allowed: dict[str, list[object]] = {}
    for path, model, field in literal_targets:
        if model is None:
            continue
        values = _literal_values(get_type_hints(model)[field])
        if values is not None:
            allowed[path] = values
    allowed["layer.type"] = ["coastline", "earthquake", "fault", "station", "topography"]
    return {
        "note": "Generated from the installed v1 Pydantic schema and default project. Do not edit by hand.",
        "schema_version": 1,
        "default_project": default_config,
        "model_defaults_after_required_path_id_name": model_defaults,
        "model_file_defaults": file_defaults,
        "reference_defaults": reference_defaults,
        "section_defaults_example_endpoints": section_defaults,
        "literal_choices": {key: allowed[key] for key in sorted(allowed)},
    }


def render_block() -> str:
    payload = json.dumps(snapshot(), ensure_ascii=False, indent=2, sort_keys=True)
    return f"{BEGIN}\n```json\n{payload}\n```\n{END}"


def update(docs: list[Path], *, write: bool) -> int:
    expected = render_block()
    failed = False
    for path in docs:
        text = path.read_text(encoding="utf-8")
        match = BLOCK.search(text)
        if match is None:
            print(f"{path}: missing generated snapshot markers", file=sys.stderr)
            failed = True
            continue
        if write:
            if match.group(0) != expected:
                path.write_text(text[: match.start()] + expected + text[match.end() :], encoding="utf-8")
        elif match.group(0) != expected:
            print(f"{path}: generated schema snapshot is stale; run {Path(__file__).name} --write", file=sys.stderr)
            failed = True
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.write and args.check:
        parser.error("choose one of --write and --check")
    return update(DOCS, write=args.write)


if __name__ == "__main__":
    raise SystemExit(main())
