from __future__ import annotations

import re
import sys
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from rich.console import Console

from seiscanvas import cli_ui


def _plain(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def _capture_console(monkeypatch, *, force_terminal: bool = True):
    buffer = StringIO()

    def make_console(*, stderr: bool = False):
        del stderr
        return Console(file=buffer, force_terminal=force_terminal, color_system="standard", no_color=False, highlight=False, markup=False, width=140)

    monkeypatch.setattr(cli_ui, "make_console", make_console)
    return buffer


@pytest.mark.parametrize(
    ("function", "label", "ansi"),
    [
        (cli_ui.success, "Success", "\x1b[1;32m"),
        (cli_ui.warning, "Warning", "\x1b[1;33m"),
        (cli_ui.error, "Error", "\x1b[1;31m"),
    ],
)
def test_status_messages_are_english_consistent_and_coloured(monkeypatch, function, label, ansi) -> None:
    buffer = _capture_console(monkeypatch)
    function("sample message")
    rendered = buffer.getvalue()
    assert label in rendered and "sample message" in rendered and ansi in rendered
    assert not re.search(r"[\u4e00-\u9fff]", rendered)


def test_startup_summary_has_all_required_fields_and_keyboard_hint(monkeypatch) -> None:
    buffer = _capture_console(monkeypatch, force_terminal=False)
    cli_ui.print_startup(
        version="0.1.0",
        config_label="/tmp/a-very-long-project-directory/seiscanvas.toml",
        model_count=2,
        url="http://127.0.0.1:8765",
        interactive=True,
    )
    text = _plain(buffer.getvalue())
    for piece in (
        "SeisCanvas 0.1.0", "Config", "/tmp/a-very-long-project-directory/seiscanvas.toml",
        "Models", "2", "URL", "http://127.0.0.1:8765", "Status", "running",
        "Press h for shortcuts", "q quits", "r reloads", "o opens",
    ):
        assert piece in text
    assert "Keyboard shortcuts are disabled" not in text


def test_noninteractive_startup_disables_shortcuts_in_plain_output(monkeypatch) -> None:
    buffer = _capture_console(monkeypatch, force_terminal=False)
    cli_ui.print_startup(
        version="0.1.0", config_label="No seiscanvas.toml found", model_count=0,
        url="http://127.0.0.1:8765", interactive=False,
    )
    text = _plain(buffer.getvalue())
    assert "Keyboard shortcuts are disabled" in text and "Press h for shortcuts" not in text
    assert "Ctrl+C" in text and "Status" in text


def test_shortcut_help_lists_q_r_o_h_and_ctrl_c(monkeypatch) -> None:
    buffer = _capture_console(monkeypatch, force_terminal=False)
    cli_ui.print_shortcuts()
    text = _plain(buffer.getvalue())
    for key in ("q", "r", "o", "h", "Ctrl+C"):
        assert key in text
    assert "Reload" in text and "browser" in text


def test_interactive_detection_requires_both_real_streams_and_non_dumb_term(monkeypatch) -> None:
    tty = SimpleNamespace(isatty=lambda: True)
    pipe = SimpleNamespace(isatty=lambda: False)
    monkeypatch.setenv("TERM", "xterm-256color")
    assert cli_ui.is_interactive_terminal(tty, tty) is True
    assert cli_ui.is_interactive_terminal(pipe, tty) is False
    assert cli_ui.is_interactive_terminal(tty, pipe) is False
    monkeypatch.setenv("TERM", "dumb")
    assert cli_ui.is_interactive_terminal(tty, tty) is False


def test_key_reader_is_a_noop_for_non_tty_streams() -> None:
    reader = cli_ui.TerminalKeyReader(StringIO())
    with reader:
        assert reader.active is False
        assert reader.read(0.01) is None


def test_posix_key_reader_sets_cbreak_reads_one_key_and_restores_terminal(monkeypatch) -> None:
    # Exercise the POSIX branch on every runner; Windows select() is socket-only.
    monkeypatch.setattr(cli_ui.os, "name", "posix")
    state = ["original"]

    class FakeTermios:
        TCSADRAIN = 1
        error = RuntimeError
        saved_restore = []

        @classmethod
        def tcgetattr(cls, fd):
            assert fd == 42
            return cls.saved

        @classmethod
        def tcsetattr(cls, fd, when, attrs):
            cls.saved_restore.append((fd, when, attrs))

    class FakeTty:
        calls: list[int] = []

        @classmethod
        def setcbreak(cls, fd):
            cls.calls.append(fd)

    FakeTermios.saved = state
    fake_termios = SimpleNamespace(
        TCSADRAIN=1, error=RuntimeError,
        tcgetattr=FakeTermios.tcgetattr, tcsetattr=FakeTermios.tcsetattr,
    )
    fake_tty = SimpleNamespace(setcbreak=lambda fd: FakeTty.calls.append(fd))
    monkeypatch.setitem(sys.modules, "termios", fake_termios)
    monkeypatch.setitem(sys.modules, "tty", fake_tty)
    stream = SimpleNamespace(isatty=lambda: True, fileno=lambda: 42)
    monkeypatch.setattr(cli_ui.os, "read", lambda fd, amount: b"q")
    monkeypatch.setattr(cli_ui.select, "select", lambda reads, writes, errors, timeout: (reads, [], []))
    reader = cli_ui.TerminalKeyReader(stream)
    with reader:
        assert reader.active is True
        assert reader.read(0.01) == "q"
        assert FakeTty.calls == [42]
    assert FakeTermios.saved_restore == [(42, 1, state)]


def test_windows_key_reader_uses_msvcrt_and_skips_function_key_pairs(monkeypatch) -> None:
    class FakeMsvcrt:
        def __init__(self):
            self.keys = iter(["\x00", "K", "q"])

        def kbhit(self):
            return True

        def getwch(self):
            return next(self.keys)

    monkeypatch.setattr(cli_ui.os, "name", "nt")
    monkeypatch.setitem(sys.modules, "msvcrt", FakeMsvcrt())
    stream = SimpleNamespace(isatty=lambda: True)
    reader = cli_ui.TerminalKeyReader(stream)
    with reader:
        assert reader.active is True
        assert reader.read(0.01) is None  # consumes the escaped function-key code
        assert reader.read(0.01) == "q"


def test_cli_source_modules_do_not_contain_chinese_console_text() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "seiscanvas"
    for name in ("cli.py", "cli_ui.py"):
        assert not re.search(r"[\u4e00-\u9fff]", (root / name).read_text(encoding="utf-8"))
