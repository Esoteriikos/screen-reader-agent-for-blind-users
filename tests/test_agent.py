"""The confirmation gate: no browser action before a yes, two for irreversible ones."""

from __future__ import annotations

from dataclasses import replace

import pytest

from doubles import CannedSummariser, RecordingBrowser
from sra.agent import Agent, Options

DEFAULT = Options()
LONG_TURNS = Options(short_turns=False)


def make(tree, options=DEFAULT):
    browser = RecordingBrowser(tree)
    agent = Agent(browser, CannedSummariser({tree.title: "Canned summary."}), options)
    agent.open(tree.url)
    return browser, agent


def test_open_speaks_summary(tree) -> None:
    browser, agent = make(tree, Options(goal_first=False))
    assert agent.events[-1].text == "Canned summary."
    assert browser.actions == [("goto", tree.url)]


def test_no_action_before_yes(tree) -> None:
    browser, agent = make(tree, LONG_TURNS)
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
    assert agent.handle("yes") == "Nothing is waiting for a yes."
    assert browser.actions == [("goto", tree.url)]


def test_irreversible_needs_two_confirmations_and_names_consequence(tree) -> None:
    browser, agent = make(tree, LONG_TURNS)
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


@pytest.mark.parametrize(
    "words",
    ["ok, don't", "go to Services", "yes but change my name first", "yesterday", "sure, why?"],
)
def test_only_a_plain_yes_confirms(tree, words) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    agent.handle(words)
    assert browser.actions == [("goto", tree.url)]


@pytest.mark.parametrize("words", ["Yes.", "yes please", "OK", "go ahead", "Yes, do it!"])
def test_plain_yes_variants_confirm(tree, words) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    agent.handle(words)
    assert browser.actions[-1] == ("click", "e7")


def test_yes_is_refused_when_the_page_changed(tree) -> None:
    browser, agent = make(tree)
    agent.handle("click Parking")
    browser.tree = replace(
        tree, nodes=[replace(n, name="Delete all") if n.ref == "e7" else n for n in tree.nodes]
    )
    assert "page changed" in agent.handle("yes")
    assert browser.actions == [("goto", tree.url)]


def test_consequence_is_repeated_when_the_form_changed(tree) -> None:
    browser, agent = make(tree, LONG_TURNS)
    agent.handle("click Send message")
    first = agent.handle("yes")
    browser.fill("e17", "Ada")
    done_before = list(browser.actions)
    second = agent.handle("yes")
    assert second != first and "Say yes again" in second
    assert browser.actions == done_before
    agent.handle("yes")
    assert browser.actions[-1] == ("click", "e22")


def test_choosing_by_number_still_needs_a_yes(tree) -> None:
    tree.nodes.append(replace(tree.nodes[6], ref="e99", href="other.html"))
    browser, agent = make(tree)
    assert "Say the number" in agent.handle("click Parking")
    assert agent.handle("the second one") == "Open Parking?"
    assert browser.actions == [("goto", tree.url)]
    agent.handle("yes")
    assert browser.actions[-1] == ("click", "e99")


def test_arrival_is_short_and_asks_for_the_goal(tree) -> None:
    _, agent = make(tree)
    said = agent.events[-1].text
    assert said.startswith("Contact us - Riverside Council.")
    assert said.endswith("What do you want to do?")
    assert "1 form, 8 links" in said


def test_a_goal_is_answered_without_touching_the_page(tree) -> None:
    browser, agent = make(tree)
    said = agent.handle("I have to send you a message")
    assert "Full name, required" in said and "button Send message" in said
    assert "Not mentioned: 1 field, 1 button and 8 links." in said
    assert agent.pending is None
    assert browser.actions == [("goto", tree.url)]
    assert "Canned summary." in agent.handle("read page")


def test_a_named_control_with_a_wrong_value_is_not_taken_as_a_goal(tree) -> None:
    _, agent = make(tree)
    assert "has no option 'Purple'" in agent.handle("choose Purple in Topic")
    assert "cannot find a text field" in agent.handle("type Ada into Nickname")


def test_short_turns_keep_both_confirmations(tree) -> None:
    browser, agent = make(tree)
    assert agent.handle("click Send message") == "Press Send message?"
    first = agent.handle("yes")
    assert first.startswith("This sends the form, 1 of 5 fields filled. Still empty: Full name")
    assert first.endswith("It cannot be undone. Yes again?")
    assert browser.actions == [("goto", tree.url)], "one yes must not submit"
    browser.fill("e17", "Ada")
    done_before = list(browser.actions)
    assert "2 of 5" in agent.handle("yes"), "a changed form is described again"
    assert browser.actions == done_before
    agent.handle("yes")
    assert browser.actions[-1] == ("click", "e22")


def test_short_report_says_when_the_page_holds_something_else(tree, monkeypatch) -> None:
    browser, agent = make(tree)
    assert agent.handle("type Ada into Full name") == "Type 'Ada' into Full name?"
    assert agent.handle("yes") == "Done."
    monkeypatch.setattr(browser, "fill", lambda ref, text: browser._replace(ref, value="020 7946"))
    agent.handle("type 0207946 into Full name")
    assert agent.handle("yes") == "I did it, but Full name now says 020 7946."


def test_short_questions_say_the_kind_of_control_by_the_verb(tree) -> None:
    _, agent = make(tree)
    assert agent.handle("click Services") == "Open Services?"
    assert agent.handle("choose Parking fine in Topic").endswith("Set Topic to Parking fine?")
    assert agent.handle("tick Send me a copy").endswith("Check Send me a copy of this message?")
