"""One conversation with the agent, described for a page.

The page can do two things: open a local page, and say words. Both go through
``Agent``, so the confirmation gate is the same one as on the command line. A
task is replayed by the same script that drives it when it is measured.
"""

from __future__ import annotations

import contextlib
import pathlib
import re
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

from sra.actions import Action
from sra.agent import Agent
from sra.browser import BrowserError, Picture, PlaywrightBrowser
from sra.summarise import Summariser
from sra.tasks import Task, TaskResult, load_tasks, user
from sra.tree import Node, Tree

FIRST_TASK = "inbox-delete-one"
MAX_ENTRIES = 60
HIDDEN = "[password hidden]"
NAMED_ROLES = {"heading", "status", "alert"}


class Moved(Exception):
    """The words were meant for an earlier answer than the last one."""


@dataclass
class Caption:
    who: str  # agent, you, script, note
    text: str
    entries: list[dict[str, Any]] = field(default_factory=list)
    more: int = 0  # entries that are not listed


def _about(agent: Agent, reply: str, acted: list[str]) -> list[Node]:
    """The parts of the page an answer is about: what waits, what was used, or what it names."""
    tree = agent.tree
    if tree is None:
        return []
    waiting = [agent.pending, *agent.also] if agent.pending else agent.choices
    if waiting:
        return [n for a in waiting if (n := tree.find(a.ref))]
    used = [n for ref in acted if (n := tree.find(ref))]
    # Longest first, so that a link called "Trash" is not found inside "moved to Trash".
    found = set()
    for name in sorted({n.name for n in tree.nodes if n.name}, key=len, reverse=True):
        rest = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " ", reply)
        if rest != reply:
            found.add(name)
            reply = rest
    named = [
        n
        for n in tree.nodes
        if n.name in found and n not in used and (n.interactive or n.role in NAMED_ROLES)
    ]
    return used + named


def _entry(node: Node) -> dict[str, Any]:
    states = [s.replace("_", " ") for s in node.states]
    return {
        "ref": node.ref,
        "role": node.role,
        "name": node.said,
        "guessed": node.guessed,
        "value": node.value or "",
        "states": states,
        "within": node.place or node.landmark or "",
        "group": node.group or "",
        "description": node.description or "",
        "href": node.href or "",
    }


def _effect(action: Action, tree: Tree) -> str:
    """What a yes leads to, in the agent's own words where it has them."""
    if action.irreversible:
        return action.consequence(tree, short=True)
    if action.kind == "click":
        link = action.node.role == "link" and action.node.href
        return f"Opens {action.node.href}" if link else "Presses the button."
    if action.kind == "press":
        return f"Presses {action.text}."
    return "Changes the field on the page."


class Session:
    """Not safe to share between threads. The server keeps it, and its browser, on one."""

    def __init__(
        self,
        fixtures: pathlib.Path,
        summariser: Summariser,
        answers: str,
        browser: Callable[[], PlaywrightBrowser] | None = None,
    ) -> None:
        self.folder = fixtures / "pages"
        self.tasks = load_tasks(fixtures / "tasks.json")
        self.pages = sorted(p.name for p in self.folder.glob("*.html"))
        self.summariser = summariser
        self.answers = answers
        self._new_browser = browser or (lambda: PlaywrightBrowser(width=760))
        self._browser: PlaywrightBrowser | None = None
        self.outcomes: dict[str, str] = {}
        self.turn = 0  # goes up with every change, so that words cannot answer an old question
        self.conversation = 0  # the turn it began on
        self._clear()

    def _clear(self) -> None:
        self.agent: Agent | None = None
        self.captions: list[Caption] = []
        self.inputs = 0
        self.task: Task | None = None
        self.page = ""
        self.problem = ""
        self.picture: Picture | None = None
        self.result: TaskResult | None = None
        self._script: Generator[str, str, None] | None = None
        self.next_words: str | None = None

    # ----- opening -----

    def start(self, task: str | None = None, page: str | None = None) -> None:
        """Begin again with a task or a page. Raises KeyError for one that does not exist."""
        chosen = next((t for t in self.tasks if t.id == task), None) if task else None
        name = chosen.page if chosen else page
        if name not in self.pages:
            raise KeyError(task or page)
        self.turn += 1
        self.conversation = self.turn
        self._clear()
        self.task, self.page = chosen, name
        try:
            agent, reply = self._open(name)
        except BrowserError as exc:
            self.problem = f"The page did not open: {exc}."
            self._forget_browser()
            return
        self.agent = agent
        self._caption("agent", reply, [])
        if chosen:
            self.result = TaskResult(chosen)
            self._script = user(chosen, agent, self.result, reply)
            self.next_words = next(self._script, None)
        self._look()

    def _open(self, name: str) -> tuple[Agent, str]:
        for last in (False, True):
            if self._browser is None:
                self._browser = self._new_browser()
            agent = Agent(self._browser, self.summariser)
            try:
                return agent, agent.open(str(self.folder / name))
            except BrowserError:
                if last:
                    raise
                self._forget_browser()  # it may have been closed: try once with a new one
        raise AssertionError

    def _forget_browser(self) -> None:
        browser, self._browser = self._browser, None
        if browser is not None:
            with contextlib.suppress(Exception):
                browser.close()

    # ----- talking -----

    def say(self, words: str, turn: int) -> None:
        """What the visitor says. The script of a task only fits its own words, so it ends."""
        if turn != self.turn:
            raise Moved
        if self._script is not None:
            self._script, self.next_words = None, None
        self._tell("you", words)

    def step(self, turn: int) -> None:
        """Say the next words of the task's script."""
        if turn != self.turn or self.next_words is None or self._script is None:
            raise Moved
        reply = self._tell("script", self.next_words)
        try:
            self.next_words = self._script.send(reply)
        except StopIteration:
            self._script, self.next_words = None, None
            self._finish()
        except BrowserError as exc:
            self._script, self.next_words = None, None
            self.problem = f"The end of the task could not be checked: {exc}."

    def _tell(self, who: str, words: str) -> str:
        agent = self.agent
        if agent is None:
            raise Moved
        self.turn += 1
        self.inputs += 1
        self.problem = ""
        before = [agent.pending, *agent.also] if agent.pending else []
        done = len(agent.actions_done())
        reply = agent.handle(words)
        acted = [a.ref for a in before] if len(agent.actions_done()) > done else []
        self._caption(who, self._without_passwords(words), [])
        self._caption("agent", reply, _about(agent, reply, acted))
        self._look()
        return reply

    def _without_passwords(self, words: str) -> str:
        agent = self.agent
        if agent is None:
            return words
        for a in [agent.pending, *agent.also] if agent.pending else agent.choices:
            if a.text and a.node.input_type == "password":
                words = words.replace(a.text, HIDDEN)
        return words

    def _finish(self) -> None:
        assert self.task and self.result
        if self.result.ok:
            self.outcomes[self.task.id] = "completed"
            text = "The script has ended. The page was checked and the task is completed."
        else:
            self.outcomes[self.task.id] = "not completed"
            text = f"The script has ended. Not completed: {'; '.join(self.result.failures)}."
        self._caption("note", text, [])

    def _caption(self, who: str, text: str, about: list[Node]) -> None:
        entries = [_entry(n) for n in about[:MAX_ENTRIES]]
        self.captions.append(Caption(who, text, entries, max(0, len(about) - MAX_ENTRIES)))

    # ----- showing -----

    def _last_entries(self) -> list[dict[str, Any]]:
        return next((c.entries for c in reversed(self.captions) if c.who == "agent"), [])

    def _look(self) -> None:
        try:
            assert self._browser is not None
            self.picture = self._browser.picture([e["ref"] for e in self._last_entries()])
        except BrowserError as exc:
            self.picture = None
            self.problem = f"There is no picture of the page: {exc}."

    def _waiting(self) -> dict[str, Any] | None:
        agent = self.agent
        if agent is None or agent.pending is None or agent.tree is None:
            return None
        first = agent.pending
        return {
            "actions": [a.describe() for a in [first, *agent.also]],
            "effect": _effect(first, agent.tree),
            "needed": 2 if first.irreversible else 1,
            "given": 1 if agent.warned is not None else 0,
            "refs": [a.ref for a in [first, *agent.also]],
        }

    def state(self) -> dict[str, Any]:
        agent, picture = self.agent, self.picture
        tree = agent.tree if agent else None
        return {
            "turn": self.turn,
            "conversation": self.conversation,
            "answers": self.answers,
            "tasks": [
                {"id": t.id, "goal": t.goal, "page": t.page, "outcome": self.outcomes.get(t.id, "")}
                for t in self.tasks
            ],
            "pages": self.pages,
            "task": self.task.id if self.task else None,
            "page": self.page,
            "title": tree.title if tree else "",
            "url": tree.url if tree else "",
            "captions": [vars(c) for c in self.captions],
            "words": agent.words_said() if agent else 0,
            "inputs": self.inputs,
            "waiting": self._waiting(),
            "next": self.next_words,
            "problem": self.problem,
            "picture": picture
            and {
                "src": f"/page/{self.turn}.png",
                "width": picture.width,
                "height": picture.height,
                "boxes": picture.boxes,
            },
        }

    def close(self) -> None:
        self._forget_browser()
