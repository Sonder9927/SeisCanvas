"""Command line interface for the local SeisCanvas application."""

from __future__ import annotations

import errno
import socket
import threading
import time
import webbrowser
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from seiscanvas import __version__, cli_ui

app = typer.Typer(
    name="seiscanvas",
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
    help="SeisCanvas — local scientific plotting workbench for seismological models.",
)


def _version_callback(value: bool) -> None:
    if value:
        cli_ui.print_version(__version__)
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the SeisCanvas version and exit.",
        ),
    ] = False,
) -> None:
    """SeisCanvas command group."""


def _fail(message: str, *, code: int = 1) -> NoReturn:
    cli_ui.error(message)
    raise typer.Exit(code=code)


@app.command()
def init(
    path: Annotated[
        Path | None,
        typer.Argument(help="Target TOML file (default: ./seiscanvas.toml)."),
    ] = None,
) -> None:
    """Create the default empty project without overwriting an existing file."""
    from seiscanvas.project.config import default_config_text

    target = Path(path).expanduser() if path is not None else Path.cwd() / "seiscanvas.toml"
    if target.exists() or target.is_symlink():
        _fail(f"Target already exists; not overwritten: {target}")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(default_config_text())
    except FileExistsError:
        _fail(f"Target already exists; not overwritten: {target}")
    except OSError as exc:
        _fail(f"Cannot write {target}: {exc}")
    cli_ui.success(f"Created default project: {target}")
    cli_ui.detail("Next: seiscanvas validate && seiscanvas web --no-browser")


def _default_target_for_validate() -> Path:
    return Path.cwd() / "seiscanvas.toml"


@app.command()
def validate(
    config: Annotated[
        Path | None, typer.Argument(help="Project TOML file (default: ./seiscanvas.toml).")
    ] = None,
) -> None:
    """Validate project syntax, load referenced data and run data-level checks."""
    from seiscanvas.project.config import ConfigError, load_project_file

    target = Path(config).expanduser() if config is not None else _default_target_for_validate()
    if config is None and not target.exists() and not target.is_symlink():
        _fail(
            "No seiscanvas.toml found. Run `seiscanvas init`, or pass a project file explicitly."
        )
    try:
        loaded = load_project_file(target)
    except ConfigError as exc:
        _fail(f"Invalid project configuration: {target}\n{exc}")
    except Exception as exc:  # defensive CLI boundary; do not dump a traceback to users
        _fail(f"Could not validate {target}: {exc}")
    current = loaded.config
    from seiscanvas.core.errors import DataValidationError
    from seiscanvas.io.registry import load_project_data, validate_project_data

    base_dir = loaded.path.parent if loaded.path is not None else Path.cwd()
    try:
        data = load_project_data(current, base_dir)
        warnings = validate_project_data(current, data)
    except DataValidationError as exc:
        _fail(f"Project data validation failed: {target}\n{exc}")
    view = current.view
    cli_ui.success(
        f"Project is valid: {target} (schema v{current.version}, "
        f"project={current.project.name!r}, projection={current.map.projection}, "
        f"region={list(current.map.region)}, models={len(current.models)}, "
        f"view={view.model!r}/{view.parameter!r})"
    )
    for note in loaded.resolution_notes:
        cli_ui.note(f"Auto-resolved: {note}")
    for warning in warnings:
        cli_ui.warning(str(warning))


def _port_error(port: int) -> str | None:
    """Return a human-readable reason if 127.0.0.1:port cannot be bound."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as exc:
            if exc.errno in {errno.EADDRINUSE, errno.EACCES, errno.EADDRNOTAVAIL}:
                return f"Cannot listen on 127.0.0.1:{port}: {exc.strerror or exc}"
            return f"Cannot check 127.0.0.1:{port}: {exc.strerror or exc}"
    return None


def _open_browser_when_ready(server, url: str) -> None:
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline and not server.started and not server.should_exit:
        time.sleep(0.05)
    if server.started:
        try:
            webbrowser.open(url)
        except Exception:
            pass


def _wait_for_server_started(server, thread: threading.Thread, *, timeout: float = 15.0) -> bool:
    """Wait for Uvicorn's ready flag while also noticing an early thread exit."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.started and not server.should_exit:
            return True
        if not thread.is_alive() or server.should_exit:
            return False
        time.sleep(0.05)
    return False


def _stop_server(server, thread: threading.Thread, *, timeout: float = 10.0) -> bool:
    """Ask Uvicorn to stop gracefully; force its loop only if it is stuck."""

    server.should_exit = True
    deadline = time.monotonic() + timeout
    while thread.is_alive() and time.monotonic() < deadline:
        thread.join(0.1)
    if thread.is_alive():
        server.force_exit = True
        thread.join(2.0)
    return not thread.is_alive()


def _reload_project(application) -> bool:
    """Re-read the current project file and data; keep the old state on failure."""

    state = application.state.project_state
    path = state.source_path
    if path is None:
        cli_ui.warning("No project file to reload; the in-memory project is unchanged.")
        return False
    try:
        state.open_project(str(path))
    except Exception as exc:
        cli_ui.warning(f"Reload failed; keeping the previous project: {exc}")
        return False
    cli_ui.success(
        f"Reloaded project: {path} (models={len(state.config.models)}, "
        f"revision={state.revision}). The web workbench will update automatically."
    )
    return True


def _open_browser_now(url: str) -> bool:
    try:
        opened = webbrowser.open(url)
    except Exception as exc:
        cli_ui.warning(f"Could not open the browser: {exc}")
        return False
    if opened is False:
        cli_ui.warning(f"Could not open a browser automatically. Open this URL manually: {url}")
        return False
    cli_ui.success(f"Opened SeisCanvas in the browser: {url}")
    return True


def _run_interactive_keys(application, server, thread: threading.Thread, url: str) -> None:
    """Process q/r/o/h single-key commands until the server exits."""

    with cli_ui.TerminalKeyReader() as keys:
        if not keys.active:
            while thread.is_alive() and not server.should_exit:
                thread.join(0.2)
            return
        while thread.is_alive() and not server.should_exit:
            key = keys.read(0.2)
            if key is None or key == "":
                continue
            if key in {"\x03", "q", "Q"}:
                server.should_exit = True
                cli_ui.detail("Stopping SeisCanvas...")
                return
            if key in {"h", "H"}:
                cli_ui.print_shortcuts()
            elif key in {"r", "R"}:
                _reload_project(application)
            elif key in {"o", "O"}:
                _open_browser_now(url)


def _server_failure_detail(failures: list[BaseException]) -> str:
    if not failures:
        return "Uvicorn exited before reporting ready"
    exc = failures[0]
    if isinstance(exc, SystemExit):
        code = exc.code
        if code is None:
            return "Uvicorn exited before reporting ready"
        return f"Uvicorn exited with status {code}"
    return f"{type(exc).__name__}: {exc}"


@app.command()
def web(
    config: Annotated[
        Path | None,
        typer.Argument(
            help="Project TOML file. Default: ./seiscanvas.toml if present; "
            "otherwise an unsaved in-memory empty project."
        ),
    ] = None,
    port: Annotated[
        int, typer.Option("--port", "-p", min=1, max=65535, help="Loopback TCP port.")
    ] = 8765,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Do not open a browser window automatically.")
    ] = False,
) -> None:
    """Start the local web workbench on 127.0.0.1 (Ctrl+C to exit).

    In an interactive terminal: q quits, r reloads the project, o opens the
    browser, and h shows the shortcut help.
    """
    from seiscanvas.project.config import (
        ConfigError,
        LoadedProject,
        default_project_config,
        load_project_file,
    )

    if config is not None:
        source_path = Path(config).expanduser()
        if not source_path.exists() and not source_path.is_symlink():
            _fail(f"Project file does not exist: {source_path}")
        try:
            loaded = load_project_file(source_path)
        except ConfigError as exc:
            _fail(f"Invalid project configuration: {source_path}\n{exc}")
    else:
        default_path = Path.cwd() / "seiscanvas.toml"
        if default_path.exists() or default_path.is_symlink():
            try:
                loaded = load_project_file(default_path)
            except ConfigError as exc:
                _fail(f"Invalid project configuration: {default_path}\n{exc}")
        else:
            loaded = LoadedProject(config=default_project_config(), path=None)

    port_problem = _port_error(port)
    if port_problem is not None:
        _fail(
            f"{port_problem}\nThe port may already be in use. Stop the other process or choose "
            "another port with --port N."
        )

    try:
        from seiscanvas.core.errors import DataValidationError
        from seiscanvas.server.app import WebAssetsError, create_app

        application = create_app(loaded.config, source_path=loaded.path)
    except WebAssetsError as exc:
        _fail(str(exc))
    except DataValidationError as exc:
        _fail(f"Invalid project data: {exc}")

    try:
        import uvicorn

        uvicorn_config = uvicorn.Config(
            application,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(uvicorn_config)
    except Exception as exc:  # pragma: no cover - dependency/server configuration failure
        _fail(f"Could not create the local server: {exc}")

    url = f"http://127.0.0.1:{port}"
    interactive = cli_ui.is_interactive_terminal()
    failures: list[BaseException] = []

    def run_server() -> None:
        try:
            server.run()
        except BaseException as exc:  # report startup/runtime failures from the worker
            failures.append(exc)

    server_thread = threading.Thread(target=run_server, name="seiscanvas-web", daemon=True)
    server_thread.start()
    started = False
    config_label = (
        str(loaded.path)
        if loaded.path is not None
        else "No seiscanvas.toml found; using an in-memory project (nothing written)."
    )

    def report_running() -> None:
        cli_ui.print_startup(
            version=__version__,
            config_label=config_label,
            model_count=len(loaded.config.models),
            url=url,
            interactive=interactive,
        )

    try:
        if interactive:
            with cli_ui.make_console().status("Starting SeisCanvas...", spinner="dots"):
                started = _wait_for_server_started(server, server_thread)
        else:
            started = _wait_for_server_started(server, server_thread)
    except KeyboardInterrupt:
        if server.started:
            report_running()
        _stop_server(server, server_thread)
        return
    if not started:
        _stop_server(server, server_thread)
        _fail(f"Server did not start on {url}: {_server_failure_detail(failures)}.")

    report_running()
    if not no_browser:
        threading.Thread(
            target=_open_browser_when_ready, args=(server, url), daemon=True
        ).start()

    try:
        if interactive:
            _run_interactive_keys(application, server, server_thread, url)
        else:
            while server_thread.is_alive():
                server_thread.join(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        if server_thread.is_alive():
            _stop_server(server, server_thread)

    if failures:
        exc = failures[0]
        if isinstance(exc, SystemExit) and exc.code in {None, 0}:
            return
        _fail(f"Server stopped with an error: {_server_failure_detail(failures)}")


def main() -> None:
    """Console-script entry point."""

    app()
