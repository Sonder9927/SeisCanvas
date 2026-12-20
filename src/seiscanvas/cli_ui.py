"""Small Rich presentation layer for the SeisCanvas command-line interface.

This module deliberately stops at a few plain, compact lines.  It is not a
full-screen TUI or a live dashboard; the only transient element is a short
startup spinner in an interactive terminal.
"""

from __future__ import annotations

import os
import select
import sys
import time
from typing import TextIO

from rich.console import Console
from rich.table import Table
from rich.text import Text


def make_console(*, stderr: bool = False) -> Console:
    """Return a no-markup console that binds to the current stdout/stderr.

    Creating it per message keeps redirects and test capture correct, including
    Windows terminals without colour support (Rich handles the downgrade).
    """

    return Console(stderr=stderr, highlight=False, markup=False)


def print_version(version: str) -> None:
    make_console().print(Text.assemble(("seiscanvas", "bold cyan"), " ", (version, "dim")))


def _message(label: str, style: str, message: str, *, stderr: bool = False) -> None:
    make_console(stderr=stderr).print(
        Text.assemble((label, f"bold {style}"), "  ", message)
    )


def success(message: str) -> None:
    _message("Success", "green", message)


def warning(message: str) -> None:
    _message("Warning", "yellow", message)


def error(message: str) -> None:
    _message("Error", "red", message, stderr=True)


def note(message: str) -> None:
    _message("Note", "cyan", message)


def detail(message: str) -> None:
    make_console().print(Text(message, style="dim"))


def is_interactive_terminal(stdin: TextIO | None = None, stdout: TextIO | None = None) -> bool:
    """True only when shortcuts/spinner have a real attached terminal."""

    source = stdin if stdin is not None else sys.stdin
    sink = stdout if stdout is not None else sys.stdout
    try:
        if not source.isatty() or not sink.isatty():
            return False
    except (AttributeError, OSError, ValueError):
        return False
    return os.environ.get("TERM", "").lower() != "dumb"


def print_startup(
    *,
    version: str,
    config_label: str,
    model_count: int,
    url: str,
    interactive: bool,
    status: str = "running",
) -> None:
    console = make_console()
    console.print(Text.assemble(("SeisCanvas", "bold cyan"), " ", (version, "dim")))
    console.print(Text.assemble(("Config", "dim"), "  ", config_label), soft_wrap=True)
    console.print(Text.assemble(("Models", "dim"), "  ", str(model_count)))
    console.print(Text.assemble(("URL", "dim"), "  ", (url, "cyan")))
    style = {"running": "bold green", "stopping": "bold yellow"}.get(status, "")
    console.print(Text.assemble(("Status", "dim"), "  ", (status, style)))
    if interactive:
        console.print(
            Text("Press h for shortcuts; q quits, r reloads, o opens the browser. Ctrl+C also stops.", "dim")
        )
    else:
        console.print(
            Text("Press Ctrl+C to stop. Keyboard shortcuts are disabled in this non-interactive terminal.", "dim")
        )
    console.file.flush()


def print_shortcuts() -> None:
    console = make_console()
    console.print(Text("Keyboard shortcuts", "bold"))
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold cyan", no_wrap=True)
    grid.add_column()
    grid.add_row("q", "Quit the server gracefully")
    grid.add_row("r", "Reload the project config and model data")
    grid.add_row("o", "Open SeisCanvas in the default browser")
    grid.add_row("h", "Show this shortcut help")
    grid.add_row("Ctrl+C", "Quit the server gracefully")
    console.print(grid)


class TerminalKeyReader:
    """Read single keystrokes without Enter, restoring terminal state on exit.

    POSIX uses ``termios`` cbreak mode and ``select``; Windows uses ``msvcrt``.
    Both paths are guarded and become a no-op when stdin is not a real TTY.
    """

    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream if stream is not None else sys.stdin
        self._saved_termios = None
        self._fd: int | None = None
        self._msvcrt = None
        self.active = False

    def __enter__(self) -> TerminalKeyReader:
        try:
            if not self.stream.isatty():
                return self
        except (AttributeError, OSError, ValueError):
            return self
        if os.name == "nt":
            try:
                import msvcrt

                self._msvcrt = msvcrt
                self.active = True
            except (ImportError, OSError):
                pass
            return self
        try:
            import termios
            import tty

            self._fd = self.stream.fileno()
            self._saved_termios = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
            self.active = True
        except (AttributeError, OSError, ValueError, ImportError):
            self._saved_termios = None
            self._fd = None
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self.active and os.name != "nt" and self._saved_termios is not None:
            try:
                import termios

                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved_termios)
            except (OSError, ValueError, ImportError):
                pass
        self.active = False
        self._saved_termios = None
        self._msvcrt = None
        self._fd = None

    def read(self, timeout: float = 0.2) -> str | None:
        """Return one key or None on timeout/unsupported terminal."""

        if not self.active:
            return None
        if os.name == "nt":
            deadline = time.monotonic() + timeout
            assert self._msvcrt is not None
            while True:
                if self._msvcrt.kbhit():
                    char = self._msvcrt.getwch()
                    if char in {"\x00", "\xe0"}:
                        # Consume the second code of a Windows function key.
                        self._msvcrt.getwch()
                        return None
                    return char
                if time.monotonic() >= deadline:
                    return None
                time.sleep(0.03)
        try:
            ready, _, _ = select.select([self.stream], [], [], timeout)
            if not ready:
                return None
            # os.read avoids TextIO buffering of future cbreak keystrokes.
            if self._fd is not None:
                return os.read(self._fd, 1).decode("utf-8", errors="ignore")
            return self.stream.read(1)
        except (OSError, ValueError):
            return None


__all__ = [
    "TerminalKeyReader",
    "detail",
    "error",
    "is_interactive_terminal",
    "make_console",
    "note",
    "print_shortcuts",
    "print_startup",
    "print_version",
    "success",
    "warning",
]
