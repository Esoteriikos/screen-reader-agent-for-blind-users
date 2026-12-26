"""The real browser on the real fixture: extraction, stable refs, acting, submitting."""

from __future__ import annotations

import pathlib

import pytest

from sra.agent import Agent

pytestmark = pytest.mark.browser
PAGES = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "pages"


def test_tree_has_roles_names_states(browser) -> None:
    browser.goto(str(PAGES / "contact.html"))
    tree = browser.read()
    assert tree.title == "Contact us - Riverside Council"
    roles = {n.role for n in tree.nodes}
    assert {"banner", "navigation", "main", "contentinfo", "search", "form"} <= roles
    name_field = next(n for n in tree.nodes if n.name == "Full name")
    assert name_field.role == "textbox" and name_field.required
    email = next(n for n in tree.nodes if n.name == "Email address")
    assert email.description == "We only use this to reply."
    topic = next(n for n in tree.nodes if n.name == "Topic")
    assert topic.role == "combobox" and "Parking fine" in topic.options
    current = next(n for n in tree.nodes if n.name == "Contact us" and n.role == "link")
    assert "current" in current.states
    skip = tree.nodes[0]
    assert skip.role == "link" and skip.name == "Skip to main content"
    assert not any(n.role == "img" for n in tree.nodes), "alt text is the link's name, not a node"


def test_refs_are_stable_across_reads(browser) -> None:
    browser.goto(str(PAGES / "contact.html"))
    first = browser.read()
    browser.fill(next(n.ref for n in first.nodes if n.name == "Full name"), "Ada")
    second = browser.read()
    assert [n.ref for n in first.nodes] == [n.ref for n in second.nodes]
    assert next(n for n in second.nodes if n.name == "Full name").value == "Ada"


def test_agent_completes_contact_form_with_confirmations(browser) -> None:
    agent = Agent(browser)
    summary = agent.open(str(PAGES / "contact.html"))
    assert "1 form" in summary
    script = [
        ("type Ada Lovelace into Full name", "yes"),
        ("fill in Email address with ada@example.org", "yes"),
        ("choose Parking fine in Topic", "yes"),
        ("type Hello into Your message", "yes"),
        ("tick Send me a copy", "yes"),
    ]
    for instruction, answer in script:
        agent.handle(instruction)
        assert agent.pending is not None
        assert agent.handle(answer).startswith("Done")
    assert agent.handle("click Send message") == "Press Send message?"
    first = agent.handle("yes")
    assert "sends the form" in first and "done.html" not in browser.url()
    second = agent.handle("yes")
    assert "done.html" in browser.url()
    assert "name=Ada+Lovelace" in browser.url() and "topic=Parking+fine" in browser.url()
    assert "Thank you" in second


def test_controls_inside_headings_are_kept(browser, tmp_path) -> None:
    page = tmp_path / "p.html"
    page.write_text(
        "<title>t</title><main><h2><a href='s.html'>Lead story</a></h2>"
        "<h2><button aria-expanded='false'>How do I return it?</button></h2>"
        "<div>Total <strong>49 pounds</strong></div>"
        "<fieldset><legend>Right to work</legend>"
        "<label><input type='radio' name='r'>Yes</label></fieldset></main>",
        encoding="utf-8",
    )
    browser.goto(str(page))
    tree = browser.read()
    seen = [(n.role, n.name) for n in tree.nodes]
    assert ("link", "Lead story") in seen
    assert ("button", "How do I return it?") in seen
    assert ("text", "Total 49 pounds") in seen
    assert tree.by_role("radio")[0].group == "Right to work"
    assert not tree.by_role("button")[0].irreversible, "it is outside any form"
