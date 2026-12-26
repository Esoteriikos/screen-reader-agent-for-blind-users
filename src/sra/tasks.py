"""The task set: what each task needs, how it is driven, and how success is checked.

The driver plays a user who knows the goal and the name of each control. If a
control has not been named since the page loaded, the driver first asks for the
matching list, as a user would have to. When the agent asks for the goal, the
driver says it in one of the task's two wordings. It says yes only to a
proposal for the control the task expects, so a wrong proposal fails the task.
``hear`` stands between the driver and the agent, for speech recognition.
"""

from __future__ import annotations

import json
import pathlib
import re
from collections.abc import Callable, Generator
from dataclasses import dataclass, field

from sra.actions import parse
from sra.agent import Agent, Options
from sra.browser import Browser
from sra.goal import NOTHING
from sra.summarise import Summariser
from sra.tree import Node, Tree

MAX_CONFIRMATIONS = 3
DEFAULT = Options()


@dataclass(frozen=True)
class Step:
    say: str
    role: str
    name: str
    place: str = ""  # where it is, when other controls have the same name


@dataclass(frozen=True)
class Task:
    id: str
    page: str
    goal: str
    other_goal: str  # the same goal in other words, written before the matcher that reads it
    steps: tuple[Step, ...]
    success: dict[str, list[str]]

    def failures(self, url: str, text: str) -> list[str]:
        """What is wrong with the end state. An empty list is success."""
        out = [f"address lacks {s!r}" for s in self.success.get("url", []) if s not in url]
        out += [f"address has {s!r}" for s in self.success.get("url_not", []) if s in url]
        out += [f"page lacks {s!r}" for s in self.success.get("text", []) if s not in text]
        out += [f"page has {s!r}" for s in self.success.get("text_not", []) if s in text]
        return out


@dataclass
class Act:
    """One performed step: the page as it was, and the control that was used."""

    tree: Tree
    ref: str
    offered: bool  # named before the user had to ask for a list
    new_page: bool


@dataclass
class TaskResult:
    task: Task
    failures: list[str] = field(default_factory=list)
    acts: list[Act] = field(default_factory=list)
    words: int = 0
    summary_words: int = 0  # the part of words spent on arriving at the first page
    inputs: int = 0
    model_failures: int = 0
    final: Tree | None = None
    said: list[str] = field(default_factory=list)  # by the agent, in order
    heard: list[str] = field(default_factory=list)  # what the user said, as it was heard

    @property
    def ok(self) -> bool:
        return not self.failures

    @property
    def not_offered(self) -> list[str]:
        return [n.name for a in self.acts if not a.offered and (n := a.tree.find(a.ref))]


def load_tasks(path: str | pathlib.Path) -> list[Task]:
    raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return [Task(**{**t, "steps": tuple(Step(**s) for s in t["steps"])}) for t in raw]


def names(text: str, node: Node) -> bool:
    """The text says this control's exact name, with its question and place if it has them.

    Whole words and the same capitals, so that a field called "To" is not
    counted as named by any sentence with "to" in it.
    """
    wanted = [w for w in (node.name, node.group, node.place) if w]
    return all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in wanted)


def _list_command(role: str) -> str:
    return {"link": "list links", "button": "list buttons"}.get(role, "list fields")


def _find(agent: Agent, step: Step) -> Node | None:
    assert agent.tree is not None
    named = [n for n in agent.tree.by_role(step.role) if n.name == step.name]
    if step.place:
        named = [n for n in named if agent.places.get(n.ref) == step.place]
    return named[0] if named else None


def _together(steps: list[Step], agent: Agent, heard: str) -> list[tuple[Node, str, str]]:
    """The next steps that a user who has heard the fields could say in one sentence."""
    out = []
    for step in steps:
        node, parsed = _find(agent, step), parse(step.say)
        if not (node and node.is_field and parsed and names(heard, node)):
            break
        kind, _, text = parsed
        if node.role == "radio":
            out.append((node, node.group or "", node.name))
        elif node.role in {"checkbox", "switch"}:
            on = "checked" not in node.states if kind == "click" else kind == "check"
            out.append((node, node.name, "yes" if on else "no"))
        elif kind in {"fill", "select"}:
            out.append((node, node.name, text))
        else:
            break
    return out


def user(
    task: Task, agent: Agent, result: TaskResult, summary: str, other_words: bool = False
) -> Generator[str, str, None]:
    """The user of a task. Yields what they say next and is sent what the agent answers."""
    options = agent.options
    heard, new_page = summary, True
    if options.goal_first:
        reply = yield task.other_goal if other_words else task.goal
        if reply.startswith(NOTHING):
            reply += " " + (yield "read page")
        heard += " " + reply
    steps = list(task.steps)
    while steps:
        tree = agent.tree
        assert tree is not None
        together = _together(steps, agent, heard) if options.several_fields else []
        if len(together) > 1:
            reply = yield ", ".join(f"{label} {value}" for _, label, value in together)
            planned = [agent.pending, *agent.also] if agent.pending else []
            if [a.ref for a in planned] != [n.ref for n, _, _ in together]:
                result.failures.append(f"the fields were not all understood: {reply}")
                break
            reply = yield "yes"
            result.acts += [
                Act(tree, n.ref, True, new_page and i == 0) for i, (n, _, _) in enumerate(together)
            ]
            if not reply.startswith("Done"):
                result.failures.append(f"the fields were not all filled in: {reply}")
                break
            new_page, heard = False, f"{heard} {reply}"
            del steps[: len(together)]
            continue
        step = steps.pop(0)
        node = _find(agent, step)
        if node is None:
            result.failures.append(f"no {step.role} called {step.name!r} on the page")
            break
        offered = names(heard, node)
        if not offered:
            heard += " " + (yield _list_command(step.role))
        if agent.pending is None or agent.pending.ref != node.ref:
            reply = yield step.say
        if agent.pending is None or agent.pending.ref != node.ref:
            result.failures.append(f"{step.say!r} did not propose {step.name!r}: {reply}")
            break
        for _ in range(MAX_CONFIRMATIONS):
            if agent.pending is None:
                break
            reply = yield "yes"
        result.acts.append(Act(tree, node.ref, offered, new_page))
        if agent.pending is not None or not reply.startswith("Done"):
            result.failures.append(f"{step.say!r} was not carried out: {reply}")
            break
        new_page = agent.tree is not None and agent.tree.url != tree.url
        heard = reply if new_page else f"{heard} {reply}"
    if result.ok:
        result.failures = task.failures(agent.browser.url(), agent.browser.text())


def run_task(
    task: Task,
    pages: pathlib.Path,
    browser: Browser,
    summariser: Summariser,
    log: Callable[[str], None] | None = None,
    options: Options = DEFAULT,
    other_words: bool = False,
    hear: Callable[[str], str] = str,
) -> TaskResult:
    result = TaskResult(task)
    agent = Agent(browser, summariser, options)
    summary = agent.open(str(pages / task.page))
    if log:
        log(f"Agent: {summary}")
    result.summary_words = len(summary.split())
    script = user(task, agent, result, summary, other_words)
    words = next(script, None)
    while words is not None:
        result.inputs += 1
        reply = agent.handle(hear(words))
        if log:
            log(f"You: {words}")
            log(f"Agent: {reply}")
        try:
            words = script.send(reply)
        except StopIteration:
            words = None
    result.words = agent.words_said()
    result.said = [e.text for e in agent.events if e.kind == "said"]
    result.heard = [e.text for e in agent.events if e.kind == "heard"]
    result.model_failures = agent.model_failures
    result.final = agent.tree
    return result
