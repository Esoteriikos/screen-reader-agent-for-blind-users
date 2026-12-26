"""axe-core on the page, in each state a visitor meets. Rules a program can check, no more."""

from __future__ import annotations

import pytest
from axe_playwright_python.sync_playwright import Axe

from test_ui import ask, captions, fixtures, open_task, page, server  # noqa: F401

pytestmark = pytest.mark.browser
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


def violations(page) -> list[str]:  # noqa: F811
    report = Axe().run(page, options={"runOnly": {"type": "tag", "values": RULES}}).response
    assert len(report["passes"]) > 20, "the checks ran"
    return [
        f"{v['id']}: {n['target']} {n['failureSummary']}"
        for v in report["violations"]
        for n in v["nodes"]
    ]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [1280, 390])
def test_no_violations(page, server, scheme, width) -> None:  # noqa: F811
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": width, "height": 760})
    open_task(page, server)
    assert violations(page) == []
    for count in (3, 5, 7, 10):
        page.locator("#step").click()
        captions(page, count)
        if count >= 7:
            page.locator("#captions summary").last.click()
            page.wait_for_timeout(500)  # the outline has arrived
            assert violations(page) == []


def test_no_violations_with_an_error_and_a_long_answer(page, server) -> None:  # noqa: F811
    page.goto(f"{server.address}#page=nasty.html")
    page.locator("#page-name", has_text="nasty.html").wait_for()
    page.fill("#words", "read everything")
    page.keyboard.press("Enter")
    captions(page, 3)
    ask(server, "/api/start", {"page": "contact.html"})  # as if from another tab
    page.locator("[data-say=help]").click()
    page.locator("#problem", has_text="moved on").wait_for()
    assert violations(page) == []
    page.wrong.clear()  # the browser logs the refused request


def test_every_control_has_a_visible_focus_and_enough_size(page, server) -> None:  # noqa: F811
    open_task(page, server)
    seen = set()
    for _ in range(70):
        page.keyboard.press("Tab")
        at = page.evaluate(
            """() => { const e = document.activeElement, r = e.getBoundingClientRect();
            const s = getComputedStyle(e);
            return [e.id || e.textContent, e.tagName, s.outlineStyle, r.width, r.height]; }"""
        )
        if at[1] == "BODY":
            break
        seen.add(at[0])
        assert at[2] == "solid", at
        assert at[3] >= 24 and at[4] >= 24, at
    assert {"filter", "page-choice", "captions-box", "step", "play", "again", "words"} <= seen
    assert {"Yes", "No", "picture-box", "behind-box"} <= seen
