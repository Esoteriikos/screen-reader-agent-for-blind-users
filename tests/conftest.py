from __future__ import annotations

import pytest

from sra.browser import PlaywrightBrowser
from sra.tree import Node, Tree


def contact_tree() -> Tree:
    """A hand-built tree shaped like fixtures/pages/contact.html."""
    return Tree(
        url="file:///contact.html",
        title="Contact us - Riverside Council",
        nodes=[
            Node("e1", "link", "Skip to main content", "a", href="#main"),
            Node("e2", "banner", "", "header"),
            Node("e3", "link", "Riverside Council home", "a", landmark="banner"),
            Node("e4", "navigation", "Main", "nav", landmark="banner"),
            Node("e5", "link", "Services", "a", landmark="navigation Main"),
            Node("e6", "link", "Bins and recycling", "a", landmark="navigation Main"),
            Node("e7", "link", "Parking", "a", landmark="navigation Main"),
            Node("e8", "link", "Contact us", "a", states=("current",), landmark="navigation Main"),
            Node("e9", "search", "Site search", "form", landmark="banner"),
            Node(
                "e10",
                "searchbox",
                "Search the site",
                "input",
                landmark="search Site search",
                form="e9",
                input_type="search",
            ),
            Node(
                "e11",
                "button",
                "Search",
                "button",
                landmark="search Site search",
                form="e9",
                input_type="submit",
            ),
            Node("e12", "main", "", "main"),
            Node("e13", "heading", "Contact us", "h1", level=1, landmark="main"),
            Node(
                "e14",
                "paragraph",
                "Use this form to send a message to the council.",
                "p",
                landmark="main",
            ),
            Node("e15", "form", "Send us a message", "form", landmark="main"),
            Node(
                "e16",
                "heading",
                "Send us a message",
                "h2",
                level=2,
                landmark="form Send us a message",
            ),
            Node(
                "e17",
                "textbox",
                "Full name",
                "input",
                states=("required",),
                landmark="form Send us a message",
                form="e15",
                input_type="text",
            ),
            Node(
                "e18",
                "textbox",
                "Email address",
                "input",
                states=("required",),
                landmark="form Send us a message",
                form="e15",
                input_type="email",
                description="We only use this to reply.",
            ),
            Node(
                "e19",
                "combobox",
                "Topic",
                "select",
                landmark="form Send us a message",
                form="e15",
                value="General enquiry",
                options=("General enquiry", "Missed bin collection", "Parking fine"),
            ),
            Node(
                "e20",
                "textbox",
                "Your message",
                "textarea",
                states=("required", "multi line"),
                landmark="form Send us a message",
                form="e15",
            ),
            Node(
                "e21",
                "checkbox",
                "Send me a copy of this message",
                "input",
                states=("not checked",),
                landmark="form Send us a message",
                form="e15",
                input_type="checkbox",
            ),
            Node(
                "e22",
                "button",
                "Send message",
                "button",
                landmark="form Send us a message",
                form="e15",
                input_type="submit",
            ),
            Node("e23", "heading", "Other ways to reach us", "h2", level=2, landmark="main"),
            Node("e24", "contentinfo", "", "footer"),
            Node("e25", "navigation", "Footer", "nav", landmark="contentinfo"),
            Node("e26", "link", "Privacy", "a", landmark="navigation Footer"),
            Node("e27", "link", "Accessibility statement", "a", landmark="navigation Footer"),
        ],
    )


@pytest.fixture
def tree() -> Tree:
    return contact_tree()


@pytest.fixture(scope="session")
def browser():
    """One Chromium for the whole run; starting and stopping it is the slow part."""
    with PlaywrightBrowser() as b:
        yield b
