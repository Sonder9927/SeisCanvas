from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seiscanvas.server.app import create_app


@pytest.fixture(scope="session", autouse=True)
def _ensure_generated_synthetic_fixtures() -> None:
    """Materialize the large deterministic fixtures on a fresh checkout.

    Small scientific truth/config/static fixtures are committed under
    tests/fixtures/synthetic/; the 18 large data outputs are generated only when
    missing (and verified by the existing SHA256SUMS test).
    """

    # conftest lives in tests/; the generator lives at the repository scripts/.
    generator = Path(__file__).resolve().parent.parent / "scripts" / "generate_synthetic_fixtures.py"
    result = subprocess.run(
        [sys.executable, str(generator), "--if-missing"],
        cwd=generator.parent.parent,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "could not generate synthetic validation fixtures: "
            f"{result.stdout}\n{result.stderr}"
        )


@pytest.fixture(autouse=True)
def _isolated_geo_cache(tmp_path, monkeypatch) -> None:
    """Never let Stage 2 cache tests read/write the developer's real user cache."""

    monkeypatch.setenv("SEISCANVAS_CACHE_DIR", str(tmp_path / "_seiscanvas_cache"))


@pytest.fixture()
def app() -> FastAPI:
    """A fresh Stage 0 application (default empty project) for each test."""

    return create_app()


@pytest.fixture()
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]
