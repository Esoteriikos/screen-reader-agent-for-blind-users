"""Pages that break accessibility rules: what the agent repairs, and what it says it cannot do."""

from __future__ import annotations

import pathlib

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent
from sra.browser import PlaywrightBrowser
from sra.summarise import RuleSummariser
from sra.tasks import load_tasks, run_task
from sra.tree import Node, Tree

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures"
TASKS = load_tasks(FIXTURES / "broken-tasks.json")
# The agent does not look inside frames, does not drag, and does not use what a page hides.
OUT_OF_REACH = {"embedded-form", "drag-only", "hidden-button"}


def test_a_guess_is_said_as_a_guess_and_needs_two_confirmations() -> None:
    page = Tree("u", "Basket", [Node("e1", "button", "trash", place="Rain jacket", guessed=True)])
    browser = RecordingBrowser(page)
    agent = Agent(browser)
    agent.open("u")
    assert agent.handle("click trash") == "Press possibly trash, in Rain jacket?"
    assert agent.handle("yes").startswith("The page does not say what this button does.")
    assert browser.actions == [("goto", "u")]
    agent.handle("yes")
    assert browser.actions[-1] == ("click", "e1")


def test_a_button_without_any_name_can_still_be_found() -> None:
    browser = RecordingBrowser(Tree("u", "Basket", [Node("e1", "button", "", place="Rain jacket")]))
    agent = Agent(browser)
    agent.open("u")
    assert agent.handle("click unlabelled") == "Press the unlabelled button, in Rain jacket?"


@pytest.mark.browser
@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_broken_pages(browser, task) -> None:
    result = run_task(task, FIXTURES / "broken", browser, RuleSummariser())
    assert result.ok == (task.id not in OUT_OF_REACH), result.failures


@pytest.mark.browser
def test_a_covered_control_and_a_frame_are_explained(browser) -> None:
    agent = Agent(browser)
    agent.open(str(FIXTURES / "broken" / "covering-box.html"))
    agent.handle("open Hamlet")
    assert "something else on the page covers it" in agent.handle("yes")
    assert "1 embedded part that I cannot read" in agent.open(
        str(FIXTURES / "broken" / "embedded-form.html")
    )


@pytest.mark.browser
def test_repair_changes_nothing_on_well_made_pages(browser: PlaywrightBrowser) -> None:
    for page in sorted((FIXTURES / "pages").glob("*.html")):
        browser.goto(str(page))
        browser.repair = False
        plain = browser.read()
        browser.repair = True
        assert browser.read() == plain, page.name


@pytest.mark.browser
def test_text_never_lands_in_the_field_that_steals_the_focus(browser) -> None:
    agent = Agent(browser)
    agent.open(str(FIXTURES / "broken" / "focus-trap.html"))
    agent.handle("type When do you open into Your question")
    assert agent.handle("yes") == "Done."
    held = {n.name: n.value for n in browser.read().fields()}
    assert held == {"Newsletter email": "", "Your question": "When do you open"}
