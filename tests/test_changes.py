"""Saying only what changed, after an action and when a page moves on by itself."""

from __future__ import annotations

import pathlib
from dataclasses import replace

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent, Options
from sra.changes import compare
from sra.tree import Node, Tree

PAGES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "pages"


def make(tree, **options):
    browser = RecordingBrowser(tree)
    agent = Agent(browser, options=Options(**options))
    agent.open(tree.url)
    browser.actions.clear()
    return browser, agent


def add(browser, *nodes):
    browser.tree = replace(browser.tree, nodes=[*browser.tree.nodes, *nodes])


def test_rebuilt_content_is_not_a_change() -> None:
    row = Node("e1", "cell", "Leeds")
    before = Tree("u", "t", [row, Node("e2", "cell", "York")])
    after = Tree("u", "t", [replace(row, ref="e8"), Node("e9", "cell", "Hull")])
    found = compare(before, after)
    assert [n.name for n in found.new] == ["Hull"]
    assert [n.name for n in found.gone] == ["York"]


def test_live_text_is_read_and_the_rest_is_counted_once(tree) -> None:
    browser, agent = make(tree)
    add(
        browser,
        Node("x1", "status", "Office closes at noon", live="polite"),
        Node("x2", "text", "09:01", live="off"),
        Node("x3", "paragraph", "31 seats left"),
    )
    said = agent.handle("where am i")
    assert said.startswith("Office closes at noon. 1 other change on the page. You are on Contact")
    browser._replace("x3", name="30 seats left")
    assert agent.handle("where am i").startswith("You are on"), "a restless part is counted once"
    assert agent.handle("what changed") == "Changed: 30 seats left."
    browser._replace("x3", name="29 seats left")
    assert agent.handle("what changed") == "Changed: 29 seats left."


def test_silence_asks_for_news(tree) -> None:
    browser, agent = make(tree)
    assert agent.handle("  ") == "I did not hear anything."
    add(browser, Node("x1", "alert", "Your session ends soon", live="assertive"))
    assert agent.handle("") == "Your session ends soon."


def test_an_alert_after_the_question_is_said_before_an_irreversible_action(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Send message")
    agent.handle("yes")
    add(browser, Node("x1", "alert", "The price is now 90 pounds", live="assertive"))
    said = agent.handle("yes")
    assert said.startswith("The price is now 90 pounds. This sends the form")
    assert browser.actions == []
    agent.handle("yes")
    assert browser.actions == [("click", "e22")]


def test_a_polite_change_does_not_block_the_yes(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    add(browser, Node("x1", "status", "3 people are looking", live="polite"))
    assert agent.handle("yes").endswith("3 people are looking.")
    assert browser.actions == [("click", "e7")]


def test_a_field_that_appears_after_a_choice_is_named(tree, monkeypatch) -> None:
    browser, agent = make(tree)
    select = browser.select

    def select_and_show(ref, option):
        select(ref, option)
        add(browser, Node("x1", "textbox", "Registration number", form="e15"))

    monkeypatch.setattr(browser, "select", select_and_show)
    agent.handle("choose Parking fine in Topic")
    assert agent.handle("yes") == "Done. New: textbox Registration number."


def test_a_page_that_moves_on_by_itself_is_announced(tree) -> None:
    browser, agent = make(tree)
    browser.tree = Tree("file:///out.html", "Signed out", [])
    assert agent.handle("list links").startswith("The page moved on by itself. Signed out.")


@pytest.mark.browser
def test_departures_board_speaks_each_announcement_once(browser) -> None:
    agent = Agent(browser)
    agent.open(str(PAGES / "departures.html"))
    said = []
    for _ in range(10):
        browser._page.evaluate("step()")
        said.append(agent.handle(""))
    text = " ".join(said)
    for once in (
        "expected at 09:14.",
        "leaves from platform 11.",
        "King's Cross is cancelled.",
        "expected at 09:25.",
    ):
        assert text.count(once) == 1
    assert "09:01" not in text, "the clock is marked as a timer"
