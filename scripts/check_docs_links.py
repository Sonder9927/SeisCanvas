#!/usr/bin/env python3
"""Check that all relative Markdown links/images in repository docs resolve.

External URLs are not fetched. Anchor fragments are only checked for their
file part; a local link to a directory is allowed when it ends in `/`.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.parse
from pathlib import Path

LINK = re.compile(r"(!?)\[[^\]]*\]\(([^)]+)\)")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    docs = [root / "README.md", root / "CHANGELOG.md", *sorted((root / "docs").rglob("*.md"))]
    checked = 0
    images = 0
    missing: list[tuple[str, str]] = []
    for md in docs:
        text = md.read_text(encoding="utf-8")
        for match in LINK.finditer(text):
            target = match.group(2).strip()
            if (
                not target
                or "://" in target
                or target.startswith(("#", "mailto:", "<"))
            ):
                continue
            target = target.split(' "')[0]
            checked += 1
            if match.group(1) == "!":
                images += 1
            path_text = urllib.parse.unquote(target.split("#", 1)[0])
            if not (md.parent / path_text).resolve().exists():
                missing.append((str(md.relative_to(root)), target))
    print(f"checked {checked} relative Markdown links ({images} images) in {len(docs)} files")
    if missing:
        print(f"MISSING {len(missing)} targets:")
        for md, target in missing:
            print(f"  {md} -> {target}")
        return 1
    print("all relative links resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
