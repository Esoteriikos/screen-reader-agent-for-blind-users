"""Which controls a goal needs, and what is said about the rest."""

from __future__ import annotations

from sra.goal import NOTHING, answer, arrival, relevant, words
from sra.tree import Node, Tree


def test_word_forms_match() -> None:
    assert words("cookies registering libraries") == words("cookie register library")
    assert words("What do I want to do with this page?") == set()


def test_one_field_brings_its_whole_form(tree) -> None:
    said = answer(tree, relevant(tree, "ask about a missed bin collection"))
    for name in ("Full name", "Email address", "Topic", "Your message", "Send message"):
        assert name in said


def test_everything_is_named_or_counted(tree) -> None:
    said = answer(tree, relevant(tree, "privacy"))
    assert said == "Link Privacy. Not mentioned: 6 fields, 2 buttons and 7 links."


def test_no_match_says_how_to_hear_everything(tree) -> None:
    assert answer(tree, relevant(tree, "fly to the moon")) == NOTHING


def test_radio_question_and_choices_are_said_together() -> None:
    nodes = [
        Node("f", "form", "Apply"),
        Node("y", "radio", "Yes", form="f", group="Right to work", states=("checked",)),
        Node("n", "radio", "No", form="f", group="Right to work", states=("not checked",)),
    ]
    page = Tree("u", "t", nodes)
    assert "Form Apply: Right to work: Yes, on, or No." in answer(page, relevant(page, "apply"))


def test_arrival_puts_dialogs_and_messages_before_counts() -> None:
    nodes = [
        Node("h", "heading", "Welcome", level=1),
        Node("d", "dialog", "We use cookies"),
        Node("s", "alert", "Your session ends soon."),
        Node("l", "link", "Home"),
    ]
    assert arrival(Tree("u", "Shop", nodes)) == (
        "Shop. Welcome. A dialog is open: We use cookies. Your session ends soon. 1 link."
    )
