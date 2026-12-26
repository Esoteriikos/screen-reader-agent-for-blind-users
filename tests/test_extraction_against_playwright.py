"""Roles and names must agree with Playwright's own accessibility snapshot.

The extractor uses a reduced name computation. Playwright has an independent,
fuller one, so a control the two disagree on is an extractor bug. Two names for
a role are deliberate, because HTML-AAM gives these elements no ARIA role: a
file input is "upload" here and a button there, and the summary of a
collapsible section is a button here and unlisted there.
"""

from __future__ import annotations

import pathlib
from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest

PAGES = sorted((pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "pages").glob("*"))
ROLES = {
    "link",
    "button",
    "textbox",
    "searchbox",
    "spinbutton",
    "checkbox",
    "radio",
    "switch",
    "combobox",
    "heading",
    "dialog",
    "navigation",
}


def walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, list):
        for child in node:
            yield from walk(child)
    elif isinstance(node, dict):
        yield node
        yield from walk(node.get("children", []))


@pytest.mark.browser
def test_controls_and_headings_match_playwright(browser) -> None:
    differences = {}
    for page in PAGES:
        browser.goto(str(page))
        ours = Counter(
            ("button" if n.role == "upload" else n.role, n.name)
            for n in browser.read().nodes
            if n.role in ROLES | {"upload"} and n.tag != "summary"
        )
        snapshot = browser._page.locator("body").aria_snapshot_json()
        theirs = Counter(
            (n["role"], n.get("name") or n.get("text") or "")
            for n in walk(snapshot)
            if n.get("role") in ROLES
        )
        if ours != theirs:
            differences[page.name] = {"only ours": ours - theirs, "only theirs": theirs - ours}
    assert differences == {}
