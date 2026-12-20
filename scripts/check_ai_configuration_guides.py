#!/usr/bin/env python3
"""Check bilingual AI guides: identical examples and real example validation."""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs" / "ai" / "CONFIGURATION.md", ROOT / "docs" / "ai" / "CONFIGURATION.zh-CN.md"]
EXAMPLES = ROOT / "docs" / "ai" / "minimal-configuration"
PATTERN = re.compile(
    r"<!-- ai-example: (?P<name>[a-z0-9-]+) \| (?P<expect>pass|fail)"
    r"(?: \| (?P<match>[^>]+?))? -->\s*```toml\n(?P<body>.*?)\n```",
    re.S,
)


def _read_examples() -> list[tuple[str, str, str, str]]:
    records: list[tuple[str, str, str, str]] = []
    for path in DOCS:
        text = path.read_text(encoding="utf-8")
        found = [m for m in PATTERN.finditer(text)]
        if text.count("```toml") != len(found):
            raise AssertionError(f"{path}: unmarked TOML fence (marked={len(found)})")
        records.append(
            tuple((m.group("name"), m.group("expect"), m.group("match") or "", m.group("body")) for m in found)
        )
    if records[0] != records[1]:
        raise AssertionError("English and Chinese guides differ in AI examples")
    if len({item[0] for item in records[0]}) != len(records[0]):
        raise AssertionError("duplicate ai-example names")
    return records[0]


def main() -> int:
    records = _read_examples()
    from seiscanvas.core.errors import DataValidationError
    from seiscanvas.io.registry import load_project_data, validate_project_data
    from seiscanvas.project.config import ConfigError, load_project_file

    passed = 0
    failed = 0
    for name, expectation, expected_match, body in records:
        with tempfile.TemporaryDirectory(prefix=f"seiscanvas-ai-{name}-") as temporary:
            directory = Path(temporary)
            shutil.copytree(EXAMPLES / "data", directory / "data")
            config_path = directory / "config.toml"
            config_path.write_text(body + "\n", encoding="utf-8")
            try:
                loaded = load_project_file(config_path)
                data = load_project_data(loaded.config, directory)
                validate_project_data(loaded.config, data)
                if loaded.config.view.model is None:
                    raise AssertionError("valid example did not initialize a viewable model")
            except (ConfigError, DataValidationError) as exc:
                if expectation == "pass":
                    print(f"FAIL {name}: {exc}", file=sys.stderr)
                    failed += 1
                    continue
                if expected_match and expected_match not in str(exc):
                    print(
                        f"FAIL {name}: expected diagnostic {expected_match!r}, got {exc}",
                        file=sys.stderr,
                    )
                    failed += 1
                    continue
                print(f"expected fail OK: {name}")
                continue
            if expectation == "fail":
                print(f"FAIL {name}: expected validation failure but example passed", file=sys.stderr)
                failed += 1
                continue
            print(f"pass OK: {name}")
            passed += 1
    print(f"examples: {passed} pass, {len(records) - passed} fail; parity OK ({len(DOCS)} guides)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
