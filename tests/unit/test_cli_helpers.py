from __future__ import annotations

from types import SimpleNamespace

import seiscanvas.cli as cli


def test_browser_opener_waits_for_a_started_server_then_opens_its_url(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url))
    server = SimpleNamespace(started=True, should_exit=False)
    cli._open_browser_when_ready(server, "http://127.0.0.1:8765")
    assert opened == ["http://127.0.0.1:8765"]


def test_browser_opener_does_not_open_a_url_after_an_aborted_startup(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url))
    server = SimpleNamespace(started=False, should_exit=True)
    cli._open_browser_when_ready(server, "http://127.0.0.1:8765")
    assert opened == []


def test_interactive_key_dispatch_calls_help_reload_open_and_quits(monkeypatch) -> None:
    calls: list[str] = []

    class FakeKeys:
        active = True

        def __init__(self):
            self.keys = iter(["h", "o", "r", "q"])

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        def read(self, timeout=0.2):
            del timeout
            return next(self.keys, None)

    monkeypatch.setattr(cli.cli_ui, "TerminalKeyReader", FakeKeys)
    monkeypatch.setattr(cli.cli_ui, "print_shortcuts", lambda: calls.append("h"))
    monkeypatch.setattr(cli, "_reload_project", lambda application: calls.append("r") or True)
    monkeypatch.setattr(cli, "_open_browser_now", lambda url: calls.append("o") or True)
    server = SimpleNamespace(should_exit=False)

    class FakeThread:
        def is_alive(self) -> bool:
            return True

    cli._run_interactive_keys(object(), server, FakeThread(), "http://127.0.0.1:8765")
    assert calls == ["h", "o", "r"]
    assert server.should_exit is True


def test_browser_action_reports_success_and_failure(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url) or True)
    assert cli._open_browser_now("http://127.0.0.1:8765") is True
    assert opened == ["http://127.0.0.1:8765"]

    def unavailable(_url):
        raise RuntimeError("no browser")

    monkeypatch.setattr(cli.webbrowser, "open", unavailable)
    assert cli._open_browser_now("http://127.0.0.1:8765") is False
