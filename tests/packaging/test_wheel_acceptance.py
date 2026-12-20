"""Opt-in clean-environment wheel/sdist acceptance for Stage 0–4.

Run with ``SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -v``.
The test builds a wheel, installs it into a brand-new virtual environment
outside the repository, then runs the installed console script with a PATH
that contains no Node.js.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tarfile
import time
import zipfile
from http.client import HTTPConnection
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.packaging,
    pytest.mark.skipif(
        os.environ.get("SEISCANVAS_RUN_PACKAGING") != "1",
        reason="packaging acceptance is opt-in: set SEISCANVAS_RUN_PACKAGING=1",
    ),
    pytest.mark.skipif(os.name != "posix", reason="Stage 0 packaging was validated on POSIX"),
]


def _run(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: float = 300.0,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _http(port: int, method: str, path: str, body: object | None = None, timeout: float = 30.0):
    # The first scientific preview in a freshly installed venv includes cold
    # imports of SciPy/Cartopy/Matplotlib (and their caches) in addition to the
    # render itself. Warm-cache performance is measured separately in Stage 4.
    data = None
    headers: dict[str, str] = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        return response.status, dict(response.getheaders()), payload
    finally:
        connection.close()


def _wait_ready(port: int, process: subprocess.Popen, log_path: Path, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace")
            raise AssertionError(f"installed server exited early ({process.returncode}):\n{log}")
        try:
            status, _headers, payload = _http(port, "GET", "/api/health", timeout=0.5)
            if status == 200 and json.loads(payload)["status"] == "ok":
                return
        except (OSError, ValueError):
            time.sleep(0.1)
    log = log_path.read_text(encoding="utf-8", errors="replace")
    raise AssertionError(f"installed server did not become ready:\n{log}")


def test_wheel_installs_and_runs_outside_the_repository_without_nodejs(
    repo_root: Path, tmp_path: Path
) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not available on PATH")
    assert not tmp_path.is_relative_to(repo_root)
    wheel_dir = tmp_path / "wheelhouse"
    wheel_dir.mkdir()

    # 1. Build the wheel with the declared build backend.
    _run([uv, "build", "--wheel", "--out-dir", str(wheel_dir), str(repo_root)], cwd=repo_root)
    wheels = list(wheel_dir.glob("seiscanvas-0.1.0-*.whl"))
    assert len(wheels) == 1, wheels
    wheel = wheels[0]

    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert "seiscanvas/web/dist/index.html" in names
        assert "seiscanvas/web/dist/favicon.svg" in names
        asset_names = [name for name in names if name.startswith("seiscanvas/web/dist/assets/")]
        assert any(name.endswith(".js") for name in asset_names), names
        assert any(name.endswith(".css") for name in asset_names), names
        assert "seiscanvas/project/defaults.toml" in names
        assert "seiscanvas/cli.py" in names
        assert "seiscanvas/geo/data/builtin_manifest.json" in names
        assert "seiscanvas/geo/data/README.md" in names
        for archive_name in (
            "ne_50m_coastline.zip", "ne_50m_land.zip", "ne_50m_ocean.zip", "ne_50m_lakes.zip",
            "ne_50m_admin_0_boundary_lines_land.zip", "ne_50m_admin_1_states_provinces_lines.zip",
        ):
            assert f"seiscanvas/geo/data/ne_50m/{archive_name}" in names
        metadata_name = next(name for name in names if name.endswith(".dist-info/METADATA"))
        metadata = archive.read(metadata_name).decode("utf-8")
        assert "Version: 0.1.0" in metadata
        assert "Requires-Python: >=3.12" in metadata
        assert "Requires-Dist: matplotlib" in metadata
        assert "Requires-Dist: rich" in metadata
        assert "seiscanvas/web/dist/index.html" in "\n".join(names)
        # Runtime wheel only: package modules, bundled frontend and dist-info.
        assert all(
            name.startswith(("seiscanvas/", "seiscanvas-0.1.0.dist-info/"))
            for name in names
        ), sorted(names)
        assert not any(
            name.startswith(("docs/", "tests/", "scripts/", "frontend/", "examples/"))
            for name in names
        )

    # 2. Install into a brand-new environment outside the checkout.
    venv = tmp_path / "clean-venv"
    _run(
        [uv, "venv", "--python", "3.12", str(venv)],
        cwd=tmp_path,
        env=os.environ.copy(),
    )
    venv_python = venv / "bin" / "python"
    _run(
        [uv, "pip", "install", "--python", str(venv_python), str(wheel)],
        cwd=tmp_path,
        env=os.environ.copy(),
    )
    cli = venv / "bin" / "seiscanvas"
    assert cli.is_file(), cli

    # 3. A deliberately minimal runtime environment: no Node.js on PATH and a
    # fresh HOME/Matplotlib cache. The optional browser would not be used.
    home = tmp_path / "home"
    empty_bin = tmp_path / "empty-bin"
    mplconfig = home / "mplconfig"
    empty_bin.mkdir()
    mplconfig.mkdir(parents=True)
    run_dir = tmp_path / "run-outside-repo"
    run_dir.mkdir()
    runtime_env = {
        "HOME": str(home),
        "PATH": str(empty_bin),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "MPLCONFIGDIR": str(mplconfig),
        "PYTHONNOUSERSITE": "1",
        "PYTHONUNBUFFERED": "1",
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
    }
    assert shutil.which("node", path=runtime_env["PATH"]) is None

    probe = _run(
        [
            str(venv_python),
            "-c",
            "import json, pathlib, seiscanvas; "
            "print(json.dumps({'version': seiscanvas.__version__, "
            "'path': str(pathlib.Path(seiscanvas.__file__).resolve())}))",
        ],
        cwd=run_dir,
        env=runtime_env,
    )
    imported = json.loads(probe.stdout.strip())
    assert imported["version"] == "0.1.0"
    assert not Path(imported["path"]).is_relative_to(repo_root)
    assert str(venv) in imported["path"]

    offline_probe = _run(
        [
            str(venv_python),
            "-c",
            "import socket\n"
            "def blocked(*args, **kwargs):\n"
            "    raise OSError('network blocked by packaging offline probe')\n"
            "socket.socket.connect = blocked\n"
            "socket.create_connection = blocked\n"
            "from seiscanvas.server.app import create_app\n"
            "app = create_app()\n"
            "state = app.state.project_state\n"
            "project = state.to_project_response()\n"
            "assert project.resources.geographic.available is True\n"
            "assert any(x.category == 'builtin' for x in project.resources.geographic.layers)\n"
            "rendered = state.render_map()\n"
            "meta = rendered.metadata\n"
            "assert meta.basemap.status == 'basemap_and_coastline'\n"
            "assert next(x for x in meta.layers if x.id == 'coastline').status == 'available'\n"
            "print('offline-wheel-map-ok')\n",
        ],
        cwd=run_dir,
        env=runtime_env,
    )
    assert "offline-wheel-map-ok" in offline_probe.stdout
    version = _run([str(cli), "--version"], cwd=run_dir, env=runtime_env)
    assert version.stdout.strip() == "seiscanvas 0.1.0"
    help_result = _run([str(cli), "--help"], cwd=run_dir, env=runtime_env)
    for command in ("init", "validate", "web"):
        assert command in help_result.stdout
    missing_validate = subprocess.run(
        [str(cli), "validate"], cwd=run_dir, env=runtime_env, capture_output=True, text=True
    )
    assert missing_validate.returncode != 0

    # 4. Start the installed console script from outside the repository and
    # exercise the served static app and the full default preview/query path.
    port = _free_port()
    log_path = tmp_path / "installed-server.log"
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [str(cli), "web", "--no-browser", "--port", str(port)],
            cwd=run_dir,
            env=runtime_env,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
        )
    try:
        _wait_ready(port, process, log_path)
        status, _headers, payload = _http(port, "GET", "/api/project")
        assert status == 200
        project = json.loads(payload)
        assert project["app_version"] == "0.1.0"
        assert project["map"]["region"] == [107.0, 117.0, 30.0, 40.0]
        assert project["source"] == {"kind": "empty", "path": None, "unsaved": True}
        assert any(
            layer["category"] == "builtin" and layer["resolution"] == "50m"
            for layer in project["resources"]["geographic"]["layers"]
        )
        assert not (run_dir / "seiscanvas.toml").exists()

        status, headers, html_bytes = _http(port, "GET", "/")
        assert status == 200
        assert headers.get("content-type", "").startswith("text/html")
        html = html_bytes.decode("utf-8")
        assert '<div id="root"></div>' in html
        references = re.findall(r'(?:src|href)="(/[^"]+)"', html)
        assert any(reference.endswith(".js") for reference in references)
        assert any(reference.endswith(".css") for reference in references)
        served_assets: dict[str, bytes] = {}
        for reference in references:
            asset_status, _asset_headers, asset_bytes = _http(port, "GET", reference)
            assert asset_status == 200, reference
            assert len(asset_bytes) > 100, reference
            served_assets[reference] = asset_bytes
        js_text = b"\n".join(
            payload for reference, payload in served_assets.items() if reference.endswith(".js")
        ).decode("utf-8", errors="ignore")
        assert "实时预览" in js_text and "模型与图层" in js_text, (
            "the wheel serves an old frontend bundle instead of the UI-refined build"
        )

        status, _headers, preview_bytes = _http(port, "POST", "/api/render/preview")
        assert status == 200, preview_bytes[:500]
        preview = json.loads(preview_bytes)
        assert preview["metadata"]["image"]["width_px"] == 1063
        assert preview["metadata"]["image"]["height_px"] == 1268
        assert preview["metadata"]["basemap"]["status"] == "basemap_and_coastline"
        assert next(
            layer for layer in preview["metadata"]["layers"] if layer["id"] == "coastline"
        )["status"] == "available"
        status, headers, png = _http(port, "GET", preview["image_url"])
        assert status == 200
        assert headers.get("content-type") == "image/png"
        assert png.startswith(b"\x89PNG\r\n\x1a\n")
        bbox = preview["metadata"]["axes_bbox_px"]
        status, _headers, query_bytes = _http(
            port,
            "POST",
            "/api/query",
            {
                "render_id": preview["render_id"],
                "points": [
                    {
                        "kind": "pixel",
                        "x": (bbox["left"] + bbox["right"]) / 2,
                        "y": (bbox["top"] + bbox["bottom"]) / 2,
                    }
                ],
            },
        )
        assert status == 200
        result = json.loads(query_bytes)["results"][0]
        assert result["in_map"] is True
        assert result["longitude"] == pytest.approx(112.0, abs=1e-9)
        # Default map centre pixel is not 35 N in Mercator (independent formula).
        assert result["latitude"] == pytest.approx(35.15476639379122, abs=1e-9)
        assert not (run_dir / "seiscanvas.toml").exists()
    finally:
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            raise AssertionError("installed server did not exit after SIGINT") from None
    assert process.returncode == 0, log_path.read_text(encoding="utf-8", errors="replace")

    # 5. init/validate are performed by the installed console script in the
    # repository-external directory, and init does not overwrite.
    created = _run([str(cli), "init"], cwd=run_dir, env=runtime_env)
    assert "Created default project" in created.stdout
    config_path = run_dir / "seiscanvas.toml"
    assert config_path.is_file()
    validated = _run([str(cli), "validate"], cwd=run_dir, env=runtime_env)
    assert "Project is valid" in validated.stdout
    original = config_path.read_bytes()
    second_init = subprocess.run(
        [str(cli), "init"], cwd=run_dir, env=runtime_env, capture_output=True, text=True
    )
    assert second_init.returncode != 0
    assert "not overwritten" in second_init.stdout or "not overwritten" in second_init.stderr
    assert config_path.read_bytes() == original


def test_sdist_contains_the_complete_source_and_no_development_artifacts(
    repo_root: Path, tmp_path: Path
) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not available on PATH")
    dist_dir = tmp_path / "sdist"
    _run([uv, "build", "--sdist", "--out-dir", str(dist_dir), str(repo_root)], cwd=repo_root)
    sdists = list(dist_dir.glob("seiscanvas-0.1.0.tar.gz"))
    assert len(sdists) == 1, sdists
    with tarfile.open(sdists[0]) as archive:
        names = set(archive.getnames())
        prefix = "seiscanvas-0.1.0/"
        # sdist ships build/test reproduction sources and text docs, not the
        # historical validation image corpus (kept in the repository).
        assert not any("/docs/validation/v0.1.0/assets/" in name for name in names)
        assert sdists[0].stat().st_size < 5 * 1024 * 1024
        required = {
            prefix + "pyproject.toml",
            prefix + "README.md",
            prefix + "LICENSE",
            prefix + "CHANGELOG.md",
            prefix + "uv.lock",
            prefix + "src/seiscanvas/cli.py",
            prefix + "src/seiscanvas/web/dist/index.html",
            prefix + "src/seiscanvas/project/defaults.toml",
            prefix + "src/seiscanvas/geo/data/builtin_manifest.json",
            prefix + "src/seiscanvas/geo/data/ne_50m/ne_50m_coastline.zip",
            prefix + "src/seiscanvas/geo/data/ne_50m/ne_50m_land.zip",
            prefix + "src/seiscanvas/io/reference_sources.py",
            prefix + "frontend/package-lock.json",
            prefix + "frontend/e2e/stage3.spec.ts",
            prefix + "examples/README.md",
            prefix + "examples/phase_velocity/seiscanvas.toml",
            prefix + "examples/phase_velocity/README.md",
            prefix + "examples/phase_velocity/data/phase_velocity.nc",
            prefix + "examples/velocity_3d/seiscanvas.toml",
            prefix + "examples/velocity_3d/README.md",
            prefix + "examples/velocity_3d/model.csv",
            prefix + "examples/velocity_3d/stations.csv",
            prefix + "examples/moho_section/seiscanvas.toml",
            prefix + "examples/moho_section/README.md",
            prefix + "examples/moho_section/data/velocity.nc",
            prefix + "examples/moho_section/data/moho.csv",
            prefix + "docs/user-guide/README.md",
            prefix + "docs/user-guide/README.zh-CN.md",
            prefix + "docs/README.md",
            prefix + "docs/release-notes/README.md",
            prefix + "docs/release-notes/v0.1.0.md",
            prefix + "docs/release-notes/v0.1.0.zh-CN.md",
            prefix + "docs/DEVELOPMENT.md",
            prefix + "docs/RELEASE.md",
            prefix + "docs/ARCHITECTURE.md",
            prefix + "docs/adr/README.md",
            prefix + "docs/validation/README.md",
            prefix + "docs/validation/v0.1.0/README.md",
            prefix + "docs/archive/prompts/README.md",
            prefix + "docs/archive/prompts/STAGE-5-Prompt.md",
            prefix + "docs/archive/prompts/SeisCanvas-v0.1.0-UI-Refinement-Prompt.md",
            prefix + "scripts/benchmark_stage4.py",
            prefix + "scripts/benchmark_stage5.py",
            prefix + "docs/validation/v0.1.0/archive/STAGE-5.md",
            prefix + "docs/validation/v0.1.0/archive/STAGE-5-FINAL.md",
            prefix + "docs/adr/ADR-0007-stage5-final-review.md",
            prefix + "tests/integration/test_stage5_synthetic_validation.py",
            prefix + "tests/integration/test_stage5_final_review.py",
            prefix + "tests/integration/test_ui_refinement_generic_models.py",
            prefix + "docs/adr/ADR-0008-ui-refinement.md",
            prefix + "docs/validation/v0.1.0/archive/UI-REFINEMENT.md",
            prefix + "frontend/e2e/stage5.spec.ts",
            prefix + "frontend/e2e/ui-refinement.spec.ts",
            prefix + "frontend/e2e/release-candidate.spec.ts",
            prefix + "docs/adr/ADR-0009-release-candidate.md",
            prefix + "docs/validation/v0.1.0/archive/RELEASE-CANDIDATE.md",
            prefix + "tests/integration/test_release_candidate_cpt_persistence.py",
            prefix + "tests/integration/test_release_candidate_publication_style.py",
            prefix + "tests/integration/test_release_candidate_performance_cache.py",
            prefix + "scripts/rc_publication_figures.py",
            prefix + "scripts/generate_rc_benchmark_models.py",
            prefix + "scripts/benchmark_rc.py",
            prefix + "docs/adr/ADR-0010-dual-color-scale.md",
            prefix + "docs/validation/v0.1.0/archive/DUAL-COLOR-SCALE.md",
            prefix + "scripts/generate_dual_color_scale_figures.py",
            prefix + "frontend/e2e/dual-color-scale.spec.ts",
            prefix + "tests/integration/test_dual_color_scale_section.py",
            prefix + "tests/integration/test_dual_color_scale_persistence.py",
            prefix + "tests/integration/test_dual_color_scale_exports.py",
            prefix + "tests/fixtures/dual_color_scale/README.md",
            prefix + "tests/fixtures/dual_color_scale/moho_grid.csv",
            prefix + "tests/fixtures/dual_color_scale/moho_grid.nc",
            prefix + "tests/fixtures/dual_color_scale/moho_scatter.csv",
            prefix + "tests/fixtures/dual_color_scale/moho_scatter_west_only.csv",
            prefix + "tests/fixtures/dual_color_scale/moho_grid_with_gap.csv",
            prefix + "docs/adr/ADR-0011-final-validation.md",
            prefix + "docs/validation/v0.1.0/FINAL-VALIDATION.md",
            prefix + "docs/validation/v0.1.0/RELEASE-VALIDATION.md",
            prefix + "docs/validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md",
            prefix + "docs/validation/v0.1.0/archive/post-final/README.md",
            prefix + "docs/validation/v0.1.0/archive/post-final/GEOGRAPHIC-STYLING.md",
            prefix + "docs/validation/v0.1.0/archive/post-final/FINAL-POLISH.md",
            prefix + ".github/workflows/final-validation.yml",
            prefix + "scripts/final_validation_publication_widths.py",
            prefix + "scripts/final_validation_stability.py",
            prefix + "scripts/final_validation_platform_smoke.py",
            prefix + "tests/integration/test_final_validation_science_cache.py",
            prefix + "tests/integration/test_final_validation_publication_widths.py",
            prefix + "tests/fixtures/synthetic/README.md",
            prefix + "tests/fixtures/synthetic/seiscanvas.toml",
            prefix + "tests/fixtures/synthetic/expected.json",
            prefix + "tests/fixtures/synthetic/SHA256SUMS.txt",
            prefix + "tests/fixtures/synthetic/fft-netcdf.toml",
            prefix + "tests/fixtures/synthetic/tpwt.toml",
            prefix + "tests/fixtures/synthetic/hole.toml",
            prefix + "tests/fixtures/synthetic/data/controls/hole.csv",
            prefix + "tests/fixtures/synthetic/data/controls/linear.csv",
            prefix + "tests/fixtures/synthetic/data/faults.dat",
            prefix + "tests/fixtures/synthetic/data/stations.csv",
            prefix + "tests/fixtures/synthetic/data/synthetic_test.cpt",
            prefix + "tests/fixtures/synthetic/data/tpwt/stations.csv",
            prefix + "scripts/generate_synthetic_fixtures.py",
            prefix + "docs/ai/CONFIGURATION.md",
            prefix + "docs/ai/CONFIGURATION.zh-CN.md",
            prefix + "docs/adr/ADR-0012-minimal-configuration.md",
            prefix + "docs/validation/v0.1.0/archive/MINIMAL-CONFIGURATION.md",
            prefix + "docs/ai/minimal-configuration/README.md",
            prefix + "docs/ai/minimal-configuration/seiscanvas-netcdf.toml",
            prefix + "docs/ai/minimal-configuration/seiscanvas-period.toml",
            prefix + "docs/ai/minimal-configuration/seiscanvas-table.toml",
            prefix + "docs/ai/minimal-configuration/seiscanvas-table-mapped.toml",
            prefix + "docs/ai/minimal-configuration/seiscanvas-multi.toml",
            prefix + "docs/ai/minimal-configuration/seiscanvas-multifile.toml",
            prefix + "docs/ai/minimal-configuration/data/self-described-vs.nc",
            prefix + "docs/ai/minimal-configuration/data/phase-period.nc",
            prefix + "docs/ai/minimal-configuration/data/period-10.nc",
            prefix + "docs/ai/minimal-configuration/data/period-20.nc",
            prefix + "docs/ai/minimal-configuration/data/velocity-table.csv",
            prefix + "docs/ai/minimal-configuration/data/velocity-table-nonstandard.csv",
            prefix + "docs/ai/minimal-configuration/data/stations.csv",
            prefix + "scripts/check_ai_configuration_guides.py",
            prefix + "scripts/export_ai_config_schema.py",
            prefix + "tests/integration/test_minimal_configuration.py",
            prefix + "tests/integration/test_ai_configuration_guides.py",
            prefix + "frontend/e2e/minimal-configuration.spec.ts",
        }
        missing = required - names
        assert not missing, missing
        generated_fixture_paths = [
            "tests/fixtures/synthetic/data/fft.csv",
            "tests/fixtures/synthetic/data/fft.nc",
            "tests/fixtures/synthetic/data/mcmc.csv",
            "tests/fixtures/synthetic/data/synthetic_terrain.nc",
            "tests/fixtures/synthetic/data/tpwt/combined.csv",
            "tests/fixtures/synthetic/data/tpwt/wrapped.csv",
            *(f"tests/fixtures/synthetic/data/tpwt/f{i:03}.dat" for i in range(10, 121, 10)),
        ]
        assert not any(prefix + path in names for path in generated_fixture_paths)
        assert not any("SeisCanvas-Synthetic-Validation" in name for name in names)
        forbidden_fragments = (
            "/.git/",
            "/.venv/",
            "/.cache/",
            "/frontend/node_modules/",
            "/frontend/test-results/",
            "/.pytest_cache/",
            "/.ruff_cache/",
            "/__pycache__/",
            "/private",
            "/research",
            ".zip.bak",
            "/real-model",
            "/real_model",
        )
        assert not [name for name in names if any(fragment in name for fragment in forbidden_fragments)]
        assert not any(name.endswith((".pyc", ".tsbuildinfo")) for name in names)
        package_info = archive.extractfile(prefix + "PKG-INFO")
        assert package_info is not None
        metadata = package_info.read().decode("utf-8")
        assert "Version: 0.1.0" in metadata
        assert "Requires-Python: >=3.12" in metadata
        readme = archive.extractfile(prefix + "README.md")
        assert readme is not None
        readme_text = readme.read().decode("utf-8")
        assert "SeisCanvas" in readme_text and "RELEASE-VALIDATION.md" in readme_text
