"""Several fields from one sentence, filled in after one yes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from doubles import RecordingBrowser
from sra.agent import Agent, Options
from sra.browser import BrowserError
from sra.several import propose_several
from sra.tree import Node, Tree


def make(tree, **options):
    browser = RecordingBrowser(tree)
    agent = Agent(browser, options=Options(**options))
    agent.open(tree.url)
    browser.actions.clear()
    return browser, agent


def understood(tree, sentence):
    p = propose_several(tree, sentence)
    return [(a.kind, a.node.name, a.text) for a in [p.action, *p.also]] if p and p.action else p


def test_every_value_is_read_back_and_one_yes_fills_them(tree) -> None:
    browser, agent = make(tree)
    said = agent.handle(
        "Full name Ada Lovelace, email address is ada@example.org, topic parking fine, "
        "and send me a copy of this message yes."
    )
    assert said == (
        "Full name, Ada Lovelace; Email address, ada@example.org; Topic, Parking fine; "
        "Send me a copy of this message, yes. Fill in these 4?"
    )
    assert browser.actions == []
    assert agent.handle("yes") == "Done. 4 fields filled in."
    assert [a[0] for a in browser.actions] == ["fill", "fill", "select", "check"]
    assert agent.handle("yes") == "Nothing is waiting for a yes."


def test_no_and_other_words_fill_nothing(tree) -> None:
    browser, agent = make(tree)
    for words in ("no", "yes but not the name", "list links"):
        agent.handle("Full name Ada, Topic parking fine")
        agent.handle(words)
        assert agent.also == [] and browser.actions == []


def test_a_message_may_hold_commas_and_field_names(tree) -> None:
    said = "Your message Please reply to my email address, not by post. Thank you., Full name Ada"
    assert understood(tree, said) == [
        ("fill", "Your message", "Please reply to my email address, not by post. Thank you."),
        ("fill", "Full name", "Ada"),
    ]


@pytest.mark.parametrize(
    "words", ["Full name Ada", "I want to give my full name, topic parking", "click Send message"]
)
def test_other_sentences_are_left_alone(tree, words) -> None:
    assert propose_several(tree, words) is None


@pytest.mark.parametrize(
    ("words", "problem"),
    [
        ("Full name Ada, Topic purple", "has no option 'purple'"),
        ("Full name, Topic parking fine", "Say what to put in Full name."),
        ("Full name Ada, send me a copy of this message maybe", "Say yes or no"),
    ],
)
def test_one_bad_value_fills_nothing(tree, words, problem) -> None:
    browser, agent = make(tree)
    said = agent.handle(words)
    assert problem in said and said.endswith("Nothing was filled in.")
    agent.handle("yes")
    assert browser.actions == []


def test_radio_question_and_password() -> None:
    page = Tree(
        "u",
        "t",
        [
            Node("a", "radio", "Standard", group="Delivery"),
            Node("b", "radio", "Next day", group="Delivery"),
            Node("p", "textbox", "Password", input_type="password"),
        ],
    )
    p = propose_several(page, "Delivery next day, password hunter2")
    assert p and p.message == (
        "Delivery, Next day; Password, the password you gave. Fill in these 2?"
    )
    assert [a.ref for a in [p.action, *p.also]] == ["b", "p"]


def test_it_stops_at_the_first_failure_and_says_what_was_done(tree, monkeypatch) -> None:
    browser, agent = make(tree)

    def refuse(ref, option):
        raise BrowserError("the list did not open")

    monkeypatch.setattr(browser, "select", refuse)
    agent.handle("Full name Ada, Topic parking fine, Email address a@b.org")
    said = agent.handle("yes")
    assert said.startswith("Filled in Full name. Topic did not work: the list did not open.")
    assert said.endswith("Not filled in: Topic, Email address.")
    assert [a[0] for a in browser.actions] == ["fill"]


def test_it_stops_when_a_later_field_goes_away(tree, monkeypatch) -> None:
    browser, agent = make(tree)
    fill = browser.fill

    def fill_and_change(ref, text):
        fill(ref, text)
        browser.tree = replace(
            browser.tree, nodes=[n for n in browser.tree.nodes if n.ref != "e18"]
        )

    monkeypatch.setattr(browser, "fill", fill_and_change)
    agent.handle("Full name Ada, Email address a@b.org")
    said = agent.handle("yes")
    assert "page changed, so I stopped. Not filled in: Email address." in said
    assert len(browser.actions) == 1


def test_a_page_that_changed_before_the_yes_is_not_filled(tree) -> None:
    browser, agent = make(tree)
    agent.handle("Full name Ada, Email address a@b.org")
    browser.tree = replace(
        tree, nodes=[replace(n, name="PIN") if n.ref == "e18" else n for n in tree.nodes]
    )
    assert "page changed" in agent.handle("yes")
    assert browser.actions == []


def test_sending_still_needs_its_own_two_confirmations(tree) -> None:
    browser, agent = make(tree)
    agent.handle("Full name Ada, Email address a@b.org, Your message Hello, send message yes")
    agent.handle("yes")
    assert {a[0] for a in browser.actions} == {"fill"}
