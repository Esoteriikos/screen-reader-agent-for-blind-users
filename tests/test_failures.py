"""What the user hears when the model, the page or the browser fails."""

from __future__ import annotations

import pathlib
import socket
import threading

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent
from sra.browser import BrowserError, PlaywrightBrowser
from sra.model import ModelSummariser

PAGES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "pages"


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_stopped_model_server_does_not_stop_the_task(tree) -> None:
    browser = RecordingBrowser(tree)
    agent = Agent(browser, ModelSummariser(f"http://127.0.0.1:{closed_port()}/v1", "m", ""))
    agent.open(tree.url)
    assert "did not answer" in agent.handle("I have to send you a message")
    agent.handle("Full name Ada, Email address a@b.org, Your message Hello")
    agent.handle("yes")
    agent.handle("click Send message")
    agent.handle("yes")
    agent.handle("yes")
    assert browser.actions[-1] == ("click", "e22")
    assert agent.model_failures == 1


def test_a_silent_model_server_is_given_up_on(tree) -> None:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        held = []
        threading.Thread(target=lambda: held.append(server.accept()), daemon=True).start()
        url = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
        agent = Agent(RecordingBrowser(tree), ModelSummariser(url, "m", "", timeout=0.3))
        agent.open(tree.url)
        said = agent.handle("I have to send you a message")
        assert "timed out" in said and "Full name" in said


def test_a_page_that_cannot_be_read_is_said_and_nothing_is_done(tree, monkeypatch) -> None:
    browser = RecordingBrowser(tree)
    agent = Agent(browser)
    agent.open(tree.url)
    agent.handle("click Parking")

    def gone():
        raise BrowserError("the browser is no longer running")

    monkeypatch.setattr(browser, "read", gone)
    said = agent.handle("yes")
    assert said == "I cannot read the page: the browser is no longer running. Nothing was done."
    assert agent.pending is None
    assert browser.actions == [("goto", tree.url)]


def test_a_failure_after_the_action_says_that_it_was_done(tree, monkeypatch) -> None:
    browser = RecordingBrowser(tree)
    agent = Agent(browser)
    agent.open(tree.url)
    agent.handle("click Parking")
    click = browser.click

    def click_then_fail(ref):
        click(ref)

        def gone():
            raise BrowserError("the page did not respond in time")

        monkeypatch.setattr(browser, "read", gone)

    monkeypatch.setattr(browser, "click", click_then_fail)
    assert agent.handle("yes").startswith("I did it, but then I could not read the page")
    assert browser.actions[-1] == ("click", "e7")


def test_a_failure_part_way_through_several_fields(tree, monkeypatch) -> None:
    browser = RecordingBrowser(tree)
    agent = Agent(browser)
    agent.open(tree.url)
    agent.handle("Full name Ada, Email address a@b.org, Your message Hello")
    fill = browser.fill

    def fill_then_fail(ref, text):
        fill(ref, text)
        if ref == "e18":

            def gone():
                raise BrowserError("the page did not respond in time")

            monkeypatch.setattr(browser, "read", gone)

    monkeypatch.setattr(browser, "fill", fill_then_fail)
    said = agent.handle("yes")
    assert said.startswith("Filled in Full name, Email address, but then I could not read")
    assert said.endswith("Not filled in: Your message.")


@pytest.mark.browser
def test_a_page_that_does_not_load_and_the_next_one_does(browser) -> None:
    with pytest.raises(BrowserError, match="could not be loaded"):
        browser.goto(f"http://127.0.0.1:{closed_port()}/")
    browser.goto(str(PAGES / "faq.html"))
    assert browser.read().title.startswith("Help and FAQs")


@pytest.mark.browser
def test_a_page_with_a_failing_script_is_still_read(browser, tmp_path) -> None:
    page = tmp_path / "p.html"
    page.write_text(
        "<title>t</title><h1>Hours</h1><button onclick='nothere()'>Show</button>"
        "<script>throw new Error('broken')</script>",
        encoding="utf-8",
    )
    agent = Agent(browser)
    assert "1 button" in agent.open(str(page))
    agent.handle("click Show")
    assert agent.handle("yes") == "Done. The page did not change."


@pytest.mark.browser
def test_a_page_that_changes_between_question_and_yes(browser) -> None:
    agent = Agent(browser)
    agent.open(str(PAGES / "inbox.html"))
    agent.handle("click Delete message from Northway Clothing")
    browser._page.evaluate(
        "document.querySelector('[aria-label=\"Delete message from Northway Clothing\"]')"
        ".setAttribute('aria-label', 'Delete all messages')"
    )
    assert "Nothing was done" in agent.handle("yes")
    assert "moved to Trash" not in browser.text()


@pytest.mark.browser
def test_a_browser_that_was_closed(browser) -> None:
    class Second(PlaywrightBrowser):
        """A second page in the running browser, so that closing it harms no other test."""

        def __init__(self) -> None:
            self.repair = True
            self._page = browser._browser.new_page()

    second = Second()
    agent = Agent(second)
    agent.open(str(PAGES / "faq.html"))
    second._page.close()
    assert "no longer running" in agent.handle("list links")


@pytest.mark.browser
@pytest.mark.parametrize("repeated", [False, True], ids=["distinct", "repeated"])
def test_a_page_with_five_thousand_controls(browser, tmp_path, repeated) -> None:
    from measure_limits import large_page

    page = tmp_path / "large.html"
    page.write_text(large_page(5000, repeated), encoding="utf-8")
    agent = Agent(browser)
    arrival = agent.open(str(page))
    assert "2500 buttons, 2500 links" in arrival and len(arrival.split()) < 40
    wanted = "click Remove for Item 1999" if repeated else "click Remove item 1999"
    assert "Item 1999" in agent.handle(wanted) or "item 1999" in agent.events[-1].text
    assert agent.pending is not None
