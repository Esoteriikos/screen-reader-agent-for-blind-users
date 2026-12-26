from __future__ import annotations

import pathlib
import socket

import pytest

import sra.cli
import sra.ui.server
from sra.cli import main

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture
def shared_browser(browser, monkeypatch):
    """Let the commands use the run's one Chromium instead of starting another."""

    class Shared:
        def __init__(self, headless: bool = True) -> None:
            pass

        def __enter__(self):
            return browser

        def __exit__(self, *exc: object) -> None:
            pass

    monkeypatch.setattr(sra.cli, "PlaywrightBrowser", Shared)


def test_help_names_the_commands(capsys) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0
    out = capsys.readouterr().out
    assert all(command in out for command in ("open", "read", "tasks"))


def test_model_settings_are_asked_for(capsys, monkeypatch) -> None:
    monkeypatch.delenv("SRA_MODEL_BASE_URL", raising=False)
    assert main(["open", "x.html"]) == 2
    assert "--offline" in capsys.readouterr().err


@pytest.mark.browser
def test_open_holds_a_conversation(shared_browser, capsys) -> None:
    page = str(FIXTURES / "pages" / "faq.html")
    words = ["open How do I reset my password?", "yes", "quit", "never reached"]
    assert main(["open", page, "--offline", *(a for w in words for a in ("--say", w))]) == 0
    out = capsys.readouterr().out
    assert "Agent: Help and FAQs" in out
    assert "follow the emailed link" in out
    assert "never reached" not in out


@pytest.mark.browser
def test_read_prints_the_tree_in_order(shared_browser, capsys) -> None:
    assert main(["read", str(FIXTURES / "pages" / "contact.html")]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "link, Skip to main content"
    assert lines.index("heading level 1, Contact us") < lines.index("button, Send message")


@pytest.mark.browser
def test_one_task_prints_its_conversation(shared_browser, capsys) -> None:
    file = str(FIXTURES / "tasks.json")
    assert main(["tasks", "--offline", "--file", file, "--only", "inbox-delete-one"]) == 0
    out = capsys.readouterr().out
    assert "You: yes" in out and "1 of 1 tasks completed" in out
    assert main(["tasks", "--offline", "--file", file, "--only", "nope"]) == 2


def test_ui_says_why_it_does_not_start(tmp_path, capsys) -> None:
    assert main(["ui", "--offline", "--fixtures", str(tmp_path)]) == 2
    assert "no fixture pages" in capsys.readouterr().err
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = str(taken.getsockname()[1])
        assert main(["ui", "--offline", "--port", port]) == 2
    assert "cannot listen on port" in capsys.readouterr().err


def test_ui_takes_a_free_port_when_its_own_is_in_use(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sra.ui.server.Server, "serve_forever", lambda self: None)
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = taken.getsockname()[1]
        monkeypatch.setattr(sra.cli, "UI_PORT", port)
        assert main(["ui", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "Open http://127.0.0.1:" in out and f":{port}/" not in out
