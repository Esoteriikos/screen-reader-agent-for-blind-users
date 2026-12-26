"""All 20 tasks on the fixture pages, driven end to end through the real browser."""

from __future__ import annotations

import pathlib

import pytest

from sra.agent import Options
from sra.summarise import RuleSummariser, field_phrase
from sra.tasks import Task, load_tasks, names, run_task

FIXTURES = pathlib.Path(__file__).resolve().parent.parent / "fixtures"
TASKS = load_tasks(FIXTURES / "tasks.json")
# Links past the summary's budget. The summary counts them and "list links" names them.
FULL_SUMMARY = Options(goal_first=False)
BEYOND_BUDGET = {"news-chip-story": ["Chip shortage eases for carmakers"]}


def test_there_are_twenty_tasks_on_existing_pages() -> None:
    assert len({t.id for t in TASKS}) == 20
    assert all((FIXTURES / "pages" / t.page).exists() for t in TASKS)
    assert all(t.success for t in TASKS)


def test_success_check_reports_each_problem() -> None:
    task = Task("t", "p", "g", "h", (), {"url": ["a=1"], "url_not": ["b="], "text": ["Thank you"]})
    assert task.failures("done?a=1", "Thank you") == []
    assert len(task.failures("done?b=2", "Oops")) == 3


@pytest.mark.browser
@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_task_completes_and_summary_names_its_controls(browser, task) -> None:
    result = run_task(task, FIXTURES / "pages", browser, RuleSummariser(), options=FULL_SUMMARY)
    assert result.failures == []
    assert result.not_offered == BEYOND_BUDGET.get(task.id, [])


@pytest.mark.browser
@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
@pytest.mark.parametrize("other_words", [False, True], ids=["goal", "other-words"])
def test_task_completes_from_a_goal(browser, task, other_words) -> None:
    result = run_task(task, FIXTURES / "pages", browser, RuleSummariser(), other_words=other_words)
    assert result.failures == []


@pytest.mark.browser
def test_a_misheard_instruction_fails_the_task(browser) -> None:
    task = next(t for t in TASKS if t.id == "inbox-delete-one")
    heard = run_task(task, FIXTURES / "pages", browser, RuleSummariser(), hear=str.upper)
    assert heard.ok, "capitals do not matter"
    assert heard.said and heard.heard[-1] == "YES"
    lost = run_task(task, FIXTURES / "pages", browser, RuleSummariser(), hear=lambda _: "mumble")
    assert not lost.ok


@pytest.mark.browser
def test_every_field_and_button_on_every_page_is_in_its_summary(browser) -> None:
    for page in sorted((FIXTURES / "pages").glob("*.html")):
        browser.goto(str(page))
        tree = browser.read()
        summary = RuleSummariser().summarise(tree)
        for node in tree.fields():
            assert field_phrase(node) in summary, (page.name, node.name)
        for node in tree.by_role("button"):
            assert names(summary, node), (page.name, node.name)
