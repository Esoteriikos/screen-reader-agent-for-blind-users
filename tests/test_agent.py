"""The confirmation gate: no browser action before a yes, two for irreversible ones."""

from __future__ import annotations

from sra.agent import Agent
from sra.fake import FakeBrowser
from sra.summarise import ScriptedSummariser


def make(tree):
    browser = FakeBrowser(tree)
    agent = Agent(browser, ScriptedSummariser({tree.title: "Canned summary."}))
    agent.open(tree.url)
    return browser, agent


def test_open_speaks_summary(tree) -> None:
    browser, agent = make(tree)
    assert agent.events[-1].text == "Canned summary."
    assert browser.actions == [("goto", tree.url)]


def test_no_action_before_yes(tree) -> None:
    browser, agent = make(tree)
    reply = agent.handle("type Ada into Full name")
    assert "I propose" in reply
    assert browser.actions == [("goto", tree.url)], "proposal must not touch the browser"
    agent.handle("what time is it")  # anything that is not a yes
    assert browser.actions == [("goto", tree.url)]


def test_yes_executes_reversible_action_once(tree) -> None:
    browser, agent = make(tree)
    agent.handle("type Ada into Full name")
    reply = agent.handle("yes")
    assert browser.actions[-1] == ("fill", "e17", "Ada")
    assert reply.startswith("Done.")
    assert agent.pending is None


def test_no_cancels(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    reply = agent.handle("no")
    assert "Cancelled" in reply
    assert browser.actions == [("goto", tree.url)]
    assert agent.handle("yes") != "Done."  # nothing pending to confirm
    assert browser.actions == [("goto", tree.url)]


def test_irreversible_needs_two_confirmations_and_names_consequence(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Send message")
    first = agent.handle("yes")
    assert "submits the form" in first
    assert "required" in first  # names the empty required fields
    assert browser.actions == [("goto", tree.url)], "one yes must not submit"
    second = agent.handle("yes")
    assert browser.actions[-1] == ("click", "e22")
    assert second.startswith("Done")


def test_irreversible_second_no_stops(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Send message")
    agent.handle("yes")
    agent.handle("no")
    assert browser.actions == [("goto", tree.url)]
    assert agent.pending is None


def test_new_instruction_drops_pending(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    reply = agent.handle("click Services")
    assert reply.startswith("Dropped the earlier proposal.")
    agent.handle("ok")
    assert browser.actions[-1] == ("click", "e5")


def test_every_browser_action_follows_a_yes(tree) -> None:
    """Replay a long mixed session and check the invariant on the event log."""
    browser, agent = make(tree)
    script = [
        "list links",
        "click Services",
        "no",
        "type Ada into Full name",
        "yes",
        "fill in Email address with ada@example.org",
        "yes",
        "tick Send me a copy",
        "yes",
        "click Send message",
        "yes",
        "no",
        "click Send message",
        "yes",
        "yes",
    ]
    for line in script:
        agent.handle(line)
    heard = [e for e in agent.events if e.kind in {"heard", "action"}]
    for i, e in enumerate(heard):
        if e.kind == "action":
            assert heard[i - 1].kind == "heard" and heard[i - 1].text in {"yes", "ok"}
    assert [a[0] for a in browser.actions] == ["goto", "fill", "fill", "check", "click"]


def test_list_and_read_commands(tree) -> None:
    _, agent = make(tree)
    assert "Accessibility statement" in agent.handle("list links")
    assert "Other ways to reach us" in agent.handle("list headings")
    assert "Full name" in agent.handle("list fields")
    assert "heading level 1" in agent.handle("read everything")
