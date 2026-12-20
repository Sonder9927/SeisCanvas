from __future__ import annotations

import json
import tomllib
from importlib.metadata import version
from pathlib import Path

from seiscanvas import __version__


def test_version_is_consistent_across_package_metadata_cli_and_frontend(repo_root: Path) -> None:
    project = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    frontend = json.loads((repo_root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert __version__ == "0.1.0"
    assert project["project"]["version"] == __version__
    assert frontend["version"] == __version__
    assert version("seiscanvas") == __version__


def test_built_frontend_is_committed_with_the_package() -> None:
    package_root = Path(__file__).resolve().parents[2] / "src" / "seiscanvas"
    dist = package_root / "web" / "dist"
    assert (dist / "index.html").is_file()
    assert (dist / "favicon.svg").is_file()
    assets = list((dist / "assets").iterdir())
    assert any(path.suffix == ".js" for path in assets)
    assert any(path.suffix == ".css" for path in assets)
    # The built UI must not depend on a CDN or a dev server.
    index = (dist / "index.html").read_text(encoding="utf-8")
    assert "http://" not in index
    assert "https://" not in index
    assert "/src/main.tsx" not in index
