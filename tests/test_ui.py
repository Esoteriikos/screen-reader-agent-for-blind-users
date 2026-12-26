"""The page that shows the agent: the same confirmations, by keyboard, with captions said once."""

from __future__ import annotations

import http.client
import json
import pathlib
import re
import shutil
import threading
from collections.abc import Iterator

import pytest

from sra.summarise import RuleSummariser
from sra.ui.server import Server
from sra.ui.session import HIDDEN, Session

pytestmark = pytest.mark.browser
FIXTURES = pathlib.Path(__file__).parents[1] / "fixtures"
TARGET = "Delete message from Northway Clothing"
GONE = "Message from Northway Clothing moved to Trash."
# Notes every text the live region is given, and every element that gets the focus.
WATCH = """() => {
  window.announced = []; window.focused = [];
  new MutationObserver(() => {
    const t = document.getElementById('announcer').textContent; if (t) window.announced.push(t);
  }).observe(document.getElementById('announcer'), { childList: true, characterData: true, subtree: true });
  document.addEventListener('focusin', (e) => window.focused.push(e.target.id || e.target.textContent));
}"""  # noqa: E501


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory) -> pathlib.Path:
    """The real pages, and two more: one with a password and one that tries to inject markup."""
    root = tmp_path_factory.mktemp("ui") / "fixtures"
    shutil.copytree(FIXTURES, root)
    (root / "pages" / "sign-in.html").write_text(
        "<title>Sign in</title><main><form action=done.html><label>Password "
        "<input type=password></label><button>Sign in</button></form></main>",
        encoding="utf-8",
    )
    nasty = "&lt;img src=x onerror=&quot;window.hit=1&quot;&gt;"
    (root / "pages" / "nasty.html").write_text(
        f"<title>{nasty}</title><main><button>{nasty} press</button>"
        f"<p>{'A very long paragraph. ' * 400}</p></main>",
        encoding="utf-8",
    )
    return root


@pytest.fixture(scope="module")
def server(fixtures) -> Iterator[Server]:
    s = Server(Session(fixtures, RuleSummariser(), "rules"))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.fixture
def page(browser, server):
    """The page in a fresh visitor's browser. Any console error or outside request fails."""
    context = browser._browser.new_context(viewport={"width": 1280, "height": 720})
    p = context.new_page()
    p.set_default_timeout(8000)
    wrong: list[str] = []
    p.on("console", lambda m: wrong.append(m.text) if m.type in {"error", "warning"} else None)
    p.on("pageerror", lambda e: wrong.append(str(e)))
    p.on(
        "request",
        lambda r: None if r.url.startswith((server.address, "data:")) else wrong.append(r.url),
    )
    p.wrong = wrong
    yield p
    context.close()
    assert wrong == []


def ask(server: Server, path: str, body: dict | None = None, **headers: str):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=30)
    if body is None:
        connection.request("GET", path, headers=headers)
    else:
        headers = {"Content-Type": "application/json", **headers}
        connection.request("POST", path, json.dumps(body), headers)
    reply = connection.getresponse()
    data = reply.read()
    kind = reply.headers["Content-Type"]
    return reply.status, json.loads(data) if kind == "application/json" else data


def open_task(page, server: Server, task: str = "inbox-delete-one") -> None:
    ask(server, "/api/start", {"task": task})
    page.goto(server.address)
    page.locator("#captions li").first.wait_for()
    page.evaluate(WATCH)


def captions(page, count: int) -> list[str]:
    page.locator("#captions li").nth(count - 1).wait_for()
    return page.locator("#captions li .text").all_inner_texts()


def tab_to(page, selector: str) -> None:
    for _ in range(80):
        if page.evaluate("s => document.activeElement.matches(s)", selector):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"{selector} cannot be reached with Tab")


def body_text(server: Server) -> str:
    return server.on_session(lambda s: s._browser.text())


def test_a_task_by_keyboard_alone(page, server) -> None:
    open_task(page, server)
    tab_to(page, "#step")
    for count in (3, 5, 7):
        page.keyboard.press("Enter")
        said = captions(page, count)
    assert said[-1] == "It cannot be undone. Yes again?"
    assert "First yes: given" in page.inner_text("#waiting")
    assert "Second yes: waiting" in page.inner_text("#waiting")
    assert page.locator(".mark.waiting").count() == 1
    assert GONE not in body_text(server)
    page.keyboard.press("Enter")
    said = captions(page, 10)
    assert said[-2] == f"Done. {GONE}" and said[-1].endswith("the task is completed.")
    assert GONE in body_text(server)
    assert page.inner_text("#count-inputs") == "4"
    words = sum(len(s.split()) for s in said[0:1] + said[2:9:2])
    assert page.inner_text("#count-words") == str(words)
    focused = page.evaluate("window.focused")
    assert focused[-1] == "step" and focused.count("step") == 1, "the focus never moved"


def test_each_caption_is_announced_once(page, server) -> None:
    open_task(page, server)
    for count in (3, 5, 7, 10):
        page.locator("#step").click()
        said = captions(page, count)
        page.wait_for_timeout(150)
    announced = page.evaluate("window.announced")
    assert len(announced) == 4
    for text in said[1:]:
        times = said[1:].count(text)
        assert sum(a.count(text) for a in announced) >= times
    assert " ".join(announced).count("It cannot be undone. Yes again?") == 1
    live = page.locator("[aria-live], [role=status], [role=alert], [role=log]")
    assert {e.get_attribute("id") for e in live.all()} == {"announcer", "problem"}
    # The same answer twice is two announcements, and typed words are not read back.
    for _ in range(2):
        page.fill("#words", "where am i")
        page.keyboard.press("Enter")
        page.wait_for_timeout(700)
    announced = page.evaluate("window.announced")[4:]
    assert len(announced) == 2 and announced[0] == announced[1]
    assert announced[0].startswith("You are on Inbox")


def test_nothing_happens_without_both_yeses(page, server) -> None:
    open_task(page, server)
    page.fill("#words", f"click {TARGET}")
    page.keyboard.press("Enter")
    assert captions(page, 3)[-1] == f"Press {TARGET}?"
    page.locator("#picture-image").click()
    page.locator("#waiting [data-say=yes]").click()
    captions(page, 5)
    page.locator("#waiting [data-say=no]").click()
    assert captions(page, 7)[-1] == "Cancelled. Nothing was done."
    page.locator("#waiting [data-say=yes]").click()
    assert captions(page, 9)[-1] == "Nothing is waiting for a yes."
    assert GONE not in body_text(server)


def test_a_key_held_down_is_one_yes(page, server) -> None:
    open_task(page, server)
    page.fill("#words", f"click {TARGET}")
    page.keyboard.press("Enter")
    captions(page, 3)
    page.locator("#waiting [data-say=yes]").focus()
    for _ in range(12):
        page.keyboard.down("Enter")  # the second and later ones are repeats
        page.wait_for_timeout(100)
    page.keyboard.up("Enter")
    assert len(captions(page, 5)) == 5
    assert GONE not in body_text(server)


def test_the_server_cannot_be_told_to_act(server) -> None:
    _, state = ask(server, "/api/start", {"task": "inbox-delete-one"})
    ref = next(
        n.ref
        for n in server.on_session(lambda s: s.agent.tree).by_role("button")
        if n.name == TARGET
    )
    assert ask(server, "/api/click", {"ref": ref, "turn": state["turn"]})[0] == 404
    _, asked = ask(server, "/api/say", {"words": f"click {TARGET}", "turn": state["turn"]})
    assert asked["waiting"]["needed"] == 2 and asked["waiting"]["given"] == 0
    # A yes that was meant for an earlier answer is not a yes to this question.
    status, refused = ask(server, "/api/say", {"words": "yes", "turn": state["turn"]})
    assert status == 409 and refused["state"]["waiting"]["given"] == 0
    assert GONE not in body_text(server)


def test_other_sites_cannot_use_it(server) -> None:
    say = {"words": "help", "turn": 1}
    assert ask(server, "/api/state", Host="evil.example")[0] == 403
    assert ask(server, "/api/say", say, Origin="https://evil.example")[0] == 403
    assert ask(server, "/api/say", say, **{"Content-Type": "text/plain"})[0] == 415
    assert ask(server, "/../cli.py")[0] == 404
    assert ask(server, "/api/start", {"page": "../tasks.json"})[0] == 400
    assert ask(server, "/api/start", {"page": "https://example.org"})[0] == 400
    assert server.server_address[0] == "127.0.0.1"


def test_every_task_completes_when_replayed(server) -> None:
    published = json.loads((FIXTURES.parent / "results" / "tasks-rules.json").read_text("utf-8"))
    for row in published["tasks"]:
        _, state = ask(server, "/api/start", {"task": row["task"]})
        while state["next"]:
            _, state = ask(server, "/api/step", {"turn": state["turn"]})
        assert state["problem"] == ""
        outcome = next(t["outcome"] for t in state["tasks"] if t["id"] == row["task"])
        assert outcome == "completed", state["captions"][-1]
        assert (state["words"], state["inputs"]) == (row["words"]["agent"], row["inputs"]["agent"])


def test_a_link_opens_a_page_to_try(page, server) -> None:
    page.goto(f"{server.address}#page=contact.html")
    page.locator("#page-name", has_text="contact.html").wait_for()
    page.fill("#words", "Full name Ada, Email address ada@example.org")
    page.keyboard.press("Enter")
    captions(page, 3)
    rows = page.locator("#behind tbody tr")
    assert rows.count() == 2 and "Full name" in rows.first.inner_text()
    assert page.locator(".mark.waiting").count() == 2
    assert "Second yes: not needed" in page.inner_text("#waiting")
    page.locator("#captions summary").last.click()
    assert page.locator("#captions table").last.is_visible()


def test_text_from_a_page_stays_text(page, server) -> None:
    page.goto(f"{server.address}#page=nasty.html")
    page.locator("#page-name", has_text="nasty.html").wait_for()
    page.fill("#words", "read everything")
    page.keyboard.press("Enter")
    assert "<img src=x" in captions(page, 3)[-1]
    assert page.evaluate("window.hit") is None
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#words").is_visible()


def test_a_password_is_not_shown(server) -> None:
    _, state = ask(server, "/api/start", {"page": "sign-in.html"})
    words = {"words": "type hunter2 into Password", "turn": state["turn"]}
    _, state = ask(server, "/api/say", words)
    assert HIDDEN in state["captions"][1]["text"]
    _, state = ask(server, "/api/say", {"words": "yes", "turn": state["turn"]})
    assert "hunter2" not in json.dumps(state)
    assert server.on_session(lambda s: s._browser._page.input_value("input")) == "hunter2"


def test_errors_are_said_and_can_be_left(page, server) -> None:
    ask(server, "/api/start", {"task": "inbox-delete-one"})
    page.goto(server.address)
    captions(page, 1)
    server.on_session(lambda s: s._browser._browser.close())
    page.locator("#step").click()
    page.locator("#problem", has_text="no longer running").wait_for()
    page.locator("#again").click()
    page.locator("#problem:empty").wait_for(state="attached")
    assert captions(page, 1)[0].startswith("Inbox (3)")
    page.route("**/api/**", lambda route: route.abort())
    page.locator("#step").click()
    page.locator("#problem", has_text="does not answer").wait_for()
    assert all("ERR_FAILED" in w for w in page.wrong)
    page.wrong.clear()


def test_playing_can_be_paused_and_motion_is_reduced(page, server) -> None:
    page.emulate_media(reduced_motion="reduce")
    open_task(page, server)
    page.locator("#play").click()
    captions(page, 3)
    assert page.inner_text("#play") == "Pause"
    page.locator("#play").click()
    page.wait_for_timeout(300)
    assert page.inner_text("#play") == "Play to the end"
    page.locator("#step").click()
    captions(page, 5)
    motion = (
        "e => { const s = getComputedStyle(e); return s.animationName + s.transitionDuration; }"
    )
    assert page.locator(".mark.waiting").evaluate(motion) == "none0s"
    page.emulate_media(reduced_motion="no-preference")
    assert page.locator(".mark.waiting").evaluate(motion) == "arrive0s"


def test_the_filter_and_a_narrow_screen(page, server) -> None:
    open_task(page, server)
    page.fill("#filter", "delete budget")
    assert page.locator("#tasks li:visible").count() == 1
    page.fill("#filter", "zebra")
    assert page.locator("#no-tasks").is_visible()
    page.set_viewport_size({"width": 320, "height": 640})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_all_on_one_screen(page, server) -> None:
    open_task(page, server)
    for _ in range(3):
        page.locator("#step").click()
        page.wait_for_timeout(400)
    for part in (
        "#tasks",
        "#captions-box",
        "#waiting",
        "#words",
        "#picture-box",
        "#behind",
        ".counts",
    ):
        box = page.locator(part).bounding_box()
        assert box and box["x"] >= 0 and box["y"] >= 0, part
        assert box["x"] + min(box["width"], 40) <= 1280 and box["y"] + 20 <= 720, part
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")


def test_what_the_page_says_about_itself(page, server) -> None:
    open_task(page, server)
    about = page.inner_text("#about")
    assert "Answers by rules" in about and "a script plays the user" in about
    assert re.search(r"Next line: .Delete the message", page.inner_text("#script"))
