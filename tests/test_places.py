"""Controls with the same name are told apart by where they are."""

from __future__ import annotations

import pathlib

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent, Options
from sra.summarise import RuleSummariser
from sra.tasks import load_tasks, run_task
from sra.tree import Node, Tree

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures"
REPEATED = load_tasks(FIXTURES / "repeated-tasks.json")
PLACES = ("Home address", "Work address", "Parents")


def make(**options):
    nodes = [Node(f"e{i}", "button", "Remove", place=p) for i, p in enumerate(PLACES)]
    browser = RecordingBrowser(Tree("u", "Addresses", nodes))
    agent = Agent(browser, options=Options(**options))
    agent.open("u")
    browser.actions.clear()
    return browser, agent


def test_the_place_picks_the_control_and_is_said_back() -> None:
    browser, agent = make()
    assert agent.handle("click Remove for work address") == "Press Remove, in Work address?"
    agent.handle("yes")
    assert browser.actions == [], "removing still needs a second yes"
    agent.handle("yes")
    assert browser.actions == [("click", "e1")]


def test_without_a_place_the_user_is_asked_and_hears_the_places() -> None:
    browser, agent = make()
    said = agent.handle("click Remove")
    assert all(p in said for p in PLACES) and agent.pending is None
    assert agent.handle("the third") == "Press Remove, in Parents?"
    assert browser.actions == []


def test_an_unknown_place_is_not_guessed() -> None:
    _, agent = make()
    assert "Several controls match" in agent.handle("click Remove for the holiday home")
    assert agent.pending is None


def test_lists_say_where_each_one_is() -> None:
    _, agent = make()
    assert "Remove, in Work address" in agent.handle("list buttons")


def test_the_full_summary_says_where_each_one_is() -> None:
    browser, agent = make()
    assert "Remove in Home address, Remove in Work address" in agent.handle("read page")


@pytest.mark.browser
def test_places_come_from_cards_and_rows(browser) -> None:
    browser.goto(str(FIXTURES / "pages" / "addresses.html"))
    tree = browser.read()
    assert [n.place for n in tree.by_role("button") if n.name == "Edit"] == list(PLACES)
    assert [n.place for n in tree.by_role("link") if n.name == "Track"] == [
        "Wool jumper",
        "Rain jacket",
        "Walking socks",
    ]
    assert next(n for n in tree.nodes if n.name == "Accessibility statement").place is None


@pytest.mark.browser
@pytest.mark.parametrize("task", REPEATED, ids=lambda t: t.id)
def test_repeated_controls_are_used_in_the_right_place(browser, task) -> None:
    result = run_task(task, FIXTURES / "pages", browser, RuleSummariser())
    assert result.failures == []
    without = Options(by_place=False)
    result = run_task(task, FIXTURES / "pages", browser, RuleSummariser(), options=without)
    assert "Several controls match" in result.failures[0]
