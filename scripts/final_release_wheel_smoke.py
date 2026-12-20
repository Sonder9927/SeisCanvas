#!/usr/bin/env python3
"""Install the final wheel in a clean venv and exercise CLI, Web, minimal data, draw and exports.

Usage: uv run python scripts/final_release_wheel_smoke.py --wheel dist/seiscanvas-0.1.0-py3-none-any.whl \
    --output docs/validation/v0.1.0/assets/final-release/clean-wheel-smoke.json
This script uses the already-built wheel and does not modify the checkout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINIMAL = ROOT / "docs" / "ai" / "minimal-configuration"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _http(port: int, method: str, path: str, body: object | None = None, timeout: float = 180.0):
    data = None
    headers: dict[str, str] = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def _run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: float = 300.0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise AssertionError(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _wait_ready(port: int, process: subprocess.Popen, log_path: Path, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"installed server exited early:\n{log_path.read_text(errors='replace')}")
        try:
            status, body = _http(port, "GET", "/api/health", timeout=0.5)
            if status == 200 and json.loads(body)["status"] == "ok":
                return
        except (OSError, ValueError, RuntimeError):
            time.sleep(0.1)
    raise AssertionError(f"installed server did not become ready:\n{log_path.read_text(errors='replace')}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path, default=ROOT / "dist" / "seiscanvas-0.1.0-py3-none-any.whl")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve()
    if not wheel.is_file():
        raise SystemExit(f"wheel not found: {wheel}")
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is required for the clean environment smoke")

    with tempfile.TemporaryDirectory(prefix="seiscanvas-final-wheel-") as tmpname:
        temp = Path(tmpname)
        venv = temp / "venv"
        _run([uv, "venv", "--python", "3.12", str(venv)], cwd=temp, env=os.environ.copy())
        venv_python = venv / "bin" / "python"
        _run([uv, "pip", "install", "--python", str(venv_python), str(wheel)], cwd=temp, env=os.environ.copy(), timeout=600)
        cli = venv / "bin" / "seiscanvas"
        minimal = temp / "minimal"
        shutil.copytree(MINIMAL, minimal)

        home = temp / "home"
        empty_bin = temp / "empty-bin"
        mplconfig = home / "mplconfig"
        home.mkdir()
        empty_bin.mkdir()
        mplconfig.mkdir()
        runtime_env = {
            "HOME": str(home),
            "PATH": str(empty_bin),
            "LANG": "en_US.UTF-8",
            "LC_ALL": "en_US.UTF-8",
            "MPLCONFIGDIR": str(mplconfig),
            "SEISCANVAS_CACHE_DIR": str(temp / "geo-cache"),
            "PYTHONNOUSERSITE": "1",
            "PYTHONUNBUFFERED": "1",
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        }
        assert shutil.which("node", path=runtime_env["PATH"]) is None
        version = _run([str(cli), "--version"], cwd=minimal, env=runtime_env).stdout.strip()
        validated = _run([str(cli), "validate", "seiscanvas-netcdf.toml"], cwd=minimal, env=runtime_env).stdout.strip()
        help_text = _run([str(cli), "--help"], cwd=minimal, env=runtime_env).stdout

        port = _free_port()
        log_path = temp / "installed-server.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(cli), "web", "seiscanvas-netcdf.toml", "--no-browser", "--port", str(port)],
                cwd=minimal, env=runtime_env, stdout=log, stderr=subprocess.STDOUT, text=True,
            )
        exports: list[dict] = []
        try:
            _wait_ready(port, process, log_path)
            status, body = _http(port, "GET", "/api/project")
            assert status == 200, body[:500]
            project = json.loads(body)
            assert project["app_version"] == "0.1.0"
            assert project["config"]["models"][0]["path"] == "data/self-described-vs.nc"
            assert len(project["models"]) == 1
            assert project["resources"]["geographic"]["available"] is True
            assert any(item["category"] == "builtin" for item in project["resources"]["geographic"]["layers"])

            status, body = _http(port, "POST", "/api/render/preview")
            assert status == 200, body[:500]
            preview = json.loads(body)
            scientific = preview["metadata"]["scientific"]
            assert scientific["model_id"] == "self-described-vs"
            assert scientific["variable"] == "vs" and scientific["units"] == "km/s"
            assert preview["metadata"]["basemap"]["status"] == "basemap_and_coastline"
            assert any(item["status"] == "available" for item in preview["metadata"]["layers"])
            status, image = _http(port, "GET", preview["image_url"])
            assert status == 200 and image.startswith(b"\x89PNG\r\n\x1a\n")
            bbox = preview["metadata"]["axes_bbox_px"]
            status, body = _http(port, "POST", "/api/query", {
                "render_id": preview["render_id"],
                "points": [{"kind": "pixel", "x": (bbox["left"] + bbox["right"]) / 2, "y": (bbox["top"] + bbox["bottom"]) / 2}],
            })
            assert status == 200, body[:500]
            query = json.loads(body)
            assert query["revision"] == preview["revision"]
            assert query["results"][0]["in_map"] is True
            assert query["results"][0]["value_status"] == "ok"

            for fmt, signature in (("png", b"\x89PNG\r\n\x1a\n"), ("pdf", b"%PDF"), ("svg", b"<svg")):
                status, body = _http(port, "POST", "/api/export", {"format": fmt, "dpi": 150, "target": "map"})
                assert status == 200, body[:500]
                exported = json.loads(body)
                assert exported["format"] == fmt
                status, file_bytes = _http(port, "GET", exported["download_url"])
                assert status == 200, (fmt, status)
                if fmt == "svg":
                    assert b"<svg" in file_bytes[:300], file_bytes[:120]
                else:
                    assert file_bytes.startswith(signature), (fmt, file_bytes[:40])
                assert hashlib.sha256(file_bytes).hexdigest() == exported["sha256"]
                assert len(file_bytes) == exported["bytes"]
                export_image = exported["image_metadata"]["image"]
                assert export_image["dpi"] == 150
                exports.append({
                    "format": fmt, "filename": exported["filename"], "bytes": exported["bytes"],
                    "sha256": exported["sha256"], "width_px": export_image["width_px"],
                    "height_px": export_image["height_px"],
                })
        finally:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
                raise
        assert process.returncode == 0, log_path.read_text(errors="replace")

    result = {
        "wheel": wheel.name,
        "wheel_bytes": wheel.stat().st_size,
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "python": sys.version.split()[0],
        "cli": {
            "version": version,
            "validate_minimal_netcdf": validated,
            "help_has_init_validate_web": all(name in help_text for name in ("init", "validate", "web")),
        },
        "web": {
            "minimal_model": scientific["model_id"],
            "minimal_variable": scientific["variable"],
            "minimal_units": scientific["units"],
            "basemap_status": preview["metadata"]["basemap"]["status"],
            "builtin_geography_available": True,
            "preview_image_width_px": preview["metadata"]["image"]["width_px"],
            "query_revision": query["revision"],
            "query_value_status": query["results"][0]["value_status"],
            "query_in_map": query["results"][0]["in_map"],
        },
        "exports": exports,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
