from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

import pytest
from typer.testing import CliRunner

from seiscanvas import __version__
from seiscanvas.cli import app
from seiscanvas.project.config import default_config_text

runner = CliRunner()


@contextmanager
def _isolated_cwd():
    """Temporary working directory local to the CLI process (Typer has no helper)."""

    with tempfile.TemporaryDirectory(prefix="seiscanvas-cli-") as directory:
        previous = Path.cwd()
        os.chdir(directory)
        try:
            yield Path(directory)
        finally:
            os.chdir(previous)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _service_env(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    # Keep Matplotlib's user cache inside the test directory.
    mpl = tmp_path / "mplconfig"
    mpl.mkdir(exist_ok=True)
    env["MPLCONFIGDIR"] = str(mpl)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _http_json(port: int, path: str, timeout: float = 1.0) -> dict:
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} for {path}: {body!r}")
        return json.loads(body.decode("utf-8"))
    finally:
        connection.close()


def _wait_for_health(port: int, process: subprocess.Popen, log_path: Path, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            raise AssertionError(f"server exited with {process.returncode} before becoming ready:\n{log}")
        try:
            body = _http_json(port, "/api/health", timeout=0.5)
            if body.get("status") == "ok":
                return
        except (OSError, RuntimeError):
            time.sleep(0.1)
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    raise AssertionError(f"server did not become ready on port {port}:\n{log}")


def _start_web(tmp_path: Path, *extra_args: str) -> tuple[subprocess.Popen, Path, int]:
    port = _free_port()
    log_path = tmp_path / f"server-{port}.log"
    command = [
        sys.executable,
        "-m",
        "seiscanvas",
        "web",
        "--no-browser",
        "--port",
        str(port),
        *extra_args,
    ]
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        command,
        cwd=tmp_path,
        env=_service_env(tmp_path),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
    )
    log_file.close()
    _wait_for_health(port, process, log_path)
    return process, log_path, port


def _interrupt_web(process: subprocess.Popen, log_path: Path) -> str:
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
        raise AssertionError("SeisCanvas did not exit after SIGINT") from None
    return log_path.read_text(encoding="utf-8", errors="replace")


def test_version_and_help_cover_every_stage0_command() -> None:
    version = runner.invoke(app, ["--version"])
    assert version.exit_code == 0
    assert version.output.strip() == f"seiscanvas {__version__}"

    help_result = runner.invoke(app, ["--help"])
    assert help_result.exit_code == 0
    for command in ("init", "validate", "web"):
        assert command in help_result.output

    web_help = runner.invoke(app, ["web", "--help"])
    assert web_help.exit_code == 0
    assert "--no-browser" in web_help.output
    assert "--port" in web_help.output
    assert "127.0.0.1" in web_help.output
    assert "q quits, r reloads" in web_help.output
    assert not re.search(r"[\u4e00-\u9fff]", "\n".join((version.output, help_result.output, web_help.output)))


def test_all_cli_status_and_error_messages_are_english() -> None:
    with _isolated_cwd():
        created = runner.invoke(app, ["init"])
        Path("seiscanvas.toml").unlink()
        missing = runner.invoke(app, ["validate"])
        Path("seiscanvas.toml").write_text("version = 2\n", encoding="utf-8")
        invalid = runner.invoke(app, ["validate"])
        outputs = "\n".join((created.output, missing.output, invalid.output))
        assert "Success" in created.output and "Error" in missing.output
        assert not re.search(r"[\u4e00-\u9fff]", outputs)


def test_init_creates_the_default_config_and_validate_accepts_it() -> None:
    with _isolated_cwd():
        result = runner.invoke(app, ["init"])
        assert result.exit_code == 0, result.output
        config_path = Path("seiscanvas.toml")
        assert config_path.read_text(encoding="utf-8") == default_config_text()
        assert "Created default project" in result.output

        checked = runner.invoke(app, ["validate"])
        assert checked.exit_code == 0, checked.output
        assert "Project is valid" in checked.output
        assert "projection=mercator" in checked.output
        assert "region=[107.0, 117.0, 30.0, 40.0]" in checked.output


def test_init_never_overwrites_an_existing_file() -> None:
    with _isolated_cwd():
        original = "# user-owned content\n"
        Path("seiscanvas.toml").write_text(original, encoding="utf-8")
        result = runner.invoke(app, ["init"])
        assert result.exit_code == 1
        assert "already exists" in result.output
        assert "not overwritten" in result.output
        assert Path("seiscanvas.toml").read_text(encoding="utf-8") == original


def test_init_accepts_an_explicit_nested_path() -> None:
    with _isolated_cwd():
        result = runner.invoke(app, ["init", "configs/my-project.toml"])
        assert result.exit_code == 0, result.output
        target = Path("configs/my-project.toml")
        assert target.read_text(encoding="utf-8") == default_config_text()
        assert runner.invoke(app, ["validate", str(target)]).exit_code == 0


def test_validate_reports_missing_malformed_version_and_unsupported_documents() -> None:
    with _isolated_cwd():
        missing = runner.invoke(app, ["validate"])
        assert missing.exit_code == 1
        assert "No seiscanvas.toml found" in missing.output

        explicit_missing = runner.invoke(app, ["validate", "not-there.toml"])
        assert explicit_missing.exit_code == 1
        assert "does not exist" in explicit_missing.output

        Path("seiscanvas.toml").write_text("version = 2\n", encoding="utf-8")
        wrong_version = runner.invoke(app, ["validate"])
        assert wrong_version.exit_code == 1
        assert "Invalid project configuration" in wrong_version.output
        assert "version" in wrong_version.output

        Path("seiscanvas.toml").write_text("version = 1\nnot closed = [\n", encoding="utf-8")
        syntax = runner.invoke(app, ["validate"])
        assert syntax.exit_code == 1
        assert "TOML syntax error" in syntax.output

        Path("seiscanvas.toml").write_text(
            'version = 1\n\n[[models]]\nid = "m"\nname = "m"\npath = "m.dat"\n'
            'columns = ["lon", "lat", "vs"]\nunits = { vs = "km/s" }\n'
            'representation = "absolute"\n',
            encoding="utf-8",
        )
        models = runner.invoke(app, ["validate"])
        assert models.exit_code == 1
        assert "Project data validation failed" in models.output
        assert "does not exist" in models.output


def test_web_rejects_a_missing_or_invalid_explicit_project_before_starting() -> None:
    with _isolated_cwd():
        missing = runner.invoke(app, ["web", "missing-project.toml", "--no-browser"])
        assert missing.exit_code == 1
        assert "Project file does not exist" in missing.output

        Path("broken.toml").write_text("version = 2\n", encoding="utf-8")
        invalid = runner.invoke(app, ["web", "broken.toml", "--no-browser"])
        assert invalid.exit_code == 1
        assert "Invalid project configuration" in invalid.output


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGINT behavior is validated in Stage 0")
def test_web_without_a_config_starts_an_unsaved_empty_project_and_exits_cleanly_on_sigint(
    tmp_path: Path,
) -> None:
    process, log_path, port = _start_web(tmp_path)
    try:
        project = _http_json(port, "/api/project")
        assert project["project"]["name"] == "Untitled"
        assert project["source"] == {"kind": "empty", "path": None, "unsaved": True}
        assert project["map"]["region"] == [107.0, 117.0, 30.0, 40.0]

        index = HTTPConnection("127.0.0.1", port, timeout=2.0)
        try:
            index.request("GET", "/")
            response = index.getresponse()
            html = response.read().decode("utf-8")
            assert response.status == 200
            assert "SeisCanvas" in html
        finally:
            index.close()
    finally:
        log = _interrupt_web(process, log_path)

    assert process.returncode == 0, log
    assert "SeisCanvas 0.1.0" in log
    assert "Config" in log and "Models  0" in log and "Status  running" in log
    assert "http://127.0.0.1:" in log and "URL" in log
    assert "No seiscanvas.toml found" in log
    assert "Ctrl+C" in log
    normalized_log = " ".join(log.split())
    assert "Keyboard shortcuts are disabled in this non-interactive terminal" in normalized_log
    assert "Press h for shortcuts" not in log
    assert not (tmp_path / "seiscanvas.toml").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGINT behavior is validated in Stage 0")
def test_web_uses_the_explicit_project_file_and_exits_cleanly(tmp_path: Path) -> None:
    project_path = tmp_path / "custom.toml"
    project_path.write_text(
        default_config_text().replace('name = "Untitled"', 'name = "Custom Stage 0"'),
        encoding="utf-8",
    )
    process, log_path, port = _start_web(tmp_path, str(project_path))
    try:
        project = _http_json(port, "/api/project")
        assert project["project"]["name"] == "Custom Stage 0"
        assert project["source"] == {
            "kind": "file",
            "path": str(project_path.resolve()),
            "unsaved": False,
        }
        preview = HTTPConnection("127.0.0.1", port, timeout=5.0)
        try:
            preview.request("POST", "/api/render/preview")
            response = preview.getresponse()
            body = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert body["metadata"]["image"]["width_px"] == 1063
        finally:
            preview.close()
    finally:
        log = _interrupt_web(process, log_path)
    assert process.returncode == 0, log
    assert "Config" in log
    assert str(project_path) in log
    assert "Models  0" in log and "Status  running" in log
    assert "Keyboard shortcuts are disabled" in log


@pytest.mark.skipif(os.name != "posix", reason="POSIX SIGINT behavior is validated in Stage 0")
def test_web_uses_seiscanvas_toml_from_the_current_directory(tmp_path: Path) -> None:
    (tmp_path / "seiscanvas.toml").write_text(
        default_config_text().replace('name = "Untitled"', 'name = "From cwd"'),
        encoding="utf-8",
    )
    process, log_path, port = _start_web(tmp_path)
    try:
        project = _http_json(port, "/api/project")
        assert project["project"]["name"] == "From cwd"
        assert project["source"]["kind"] == "file"
    finally:
        log = _interrupt_web(process, log_path)
    assert process.returncode == 0, log


@pytest.mark.skipif(os.name != "posix", reason="POSIX process exit is validated in Stage 0")
def test_web_reports_an_occupied_port_without_starting_or_overwriting_anything(tmp_path: Path) -> None:
    port = _free_port()
    occupied = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    occupied.bind(("127.0.0.1", port))
    occupied.listen(1)
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "seiscanvas",
                "web",
                "--no-browser",
                "--port",
                str(port),
            ],
            cwd=tmp_path,
            env=_service_env(tmp_path),
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        occupied.close()
    combined = result.stdout + result.stderr
    assert result.returncode != 0
    assert "The port may already be in use" in combined
    assert "--port" in combined
    assert not (tmp_path / "seiscanvas.toml").exists()
