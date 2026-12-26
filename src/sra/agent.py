"""The agent loop: summarise, propose one action, act only after a yes.

Everything the agent says goes through ``say``; everything the user says comes
in through ``handle``. The confirmation gate lives here and nowhere else:
``_execute`` is the only place that touches the browser, and it is reached only
from a confirmed ``pending`` action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sra.actions import Action, propose
from sra.browser import Browser
from sra.summarise import RuleSummariser, Summariser, tree_as_text
from sra.tree import Tree

YES = re.compile(
    r"^\s*(yes|y|yeah|yep|yup|ok|okay|sure|go ahead|do it|confirm|confirmed|proceed"
    r"|go)\b[\w\s,'-]*$",
    re.I,
)
NO = re.compile(r"^\s*(no|n|nope|stop|cancel|don't|do not|never mind|nevermind|abort|wait)\b", re.I)


@dataclass
class Event:
    kind: str  # said, heard, action, page
    text: str


@dataclass
class Agent:
    browser: Browser
    summariser: Summariser = field(default_factory=RuleSummariser)
    events: list[Event] = field(default_factory=list)
    tree: Tree | None = None
    pending: Action | None = None
    confirmations: int = 0

    # ----- speaking and listening -----

    def say(self, text: str) -> str:
        self.events.append(Event("said", text))
        return text

    def words_said(self) -> int:
        return sum(len(e.text.split()) for e in self.events if e.kind == "said")

    def actions_done(self) -> list[str]:
        return [e.text for e in self.events if e.kind == "action"]

    # ----- page -----

    def open(self, url: str) -> str:
        self.browser.goto(url)
        return self.describe()

    def refresh(self) -> Tree:
        self.tree = self.browser.read()
        return self.tree

    def describe(self) -> str:
        tree = self.refresh()
        self.events.append(Event("page", tree.url))
        return self.say(self.summariser.summarise(tree))

    # ----- the one entry point for the user's words -----

    def handle(self, utterance: str) -> str:
        self.events.append(Event("heard", utterance))
        text = utterance.strip()
        if not text:
            return self.say("I did not hear anything.")
        if self.pending is not None:
            if YES.match(text):
                return self._confirm()
            if NO.match(text):
                self.pending, self.confirmations = None, 0
                return self.say("Cancelled. Nothing was done.")
            self.pending, self.confirmations = None, 0
            prefix = "Dropped the earlier proposal. "
            return self.say(prefix + self._respond(text))
        return self.say(self._respond(text))

    def _respond(self, text: str) -> str:
        low = text.lower().rstrip(".!?")
        tree = self.tree or self.refresh()
        if low in {"help", "what can i say"}:
            return (
                "Say 'read page' for a summary, 'list links', 'list headings', 'list forms' "
                "or 'list buttons' for detail, 'read everything' for the whole page, or an "
                "action like 'click Send message' or 'type Ada into Full name'. I always ask "
                "before acting."
            )
        if low in {
            "read page",
            "describe",
            "describe page",
            "summary",
            "summarise",
            "summarize",
            "what is on this page",
            "what's on this page",
        }:
            return self.summariser.summarise(self.refresh())
        if low in {"where am i", "what page is this"}:
            return f"You are on {tree.title or 'an untitled page'}, at {tree.url}."
        if low in {"list links", "links"}:
            return self._list(tree, ("link",), "link")
        if low in {"list headings", "headings"}:
            return self._list(tree, ("heading",), "heading")
        if low in {"list buttons", "buttons"}:
            return self._list(tree, ("button",), "button")
        if low in {"list forms", "list fields", "forms", "fields"}:
            fields = tree.fields()
            if not fields:
                return "There are no form fields on this page."
            parts = [
                f"{n.name or 'unlabelled'} ({n.role}{', required' if n.required else ''})"
                for n in fields
            ]
            return f"{len(fields)} fields: " + "; ".join(parts) + "."
        if low in {"read everything", "read all", "read the whole page"}:
            return tree_as_text(tree).replace("\n", ". ")
        proposal = propose(tree, text)
        if proposal.action is None:
            return proposal.message
        self.pending = proposal.action
        self.confirmations = 0
        return proposal.message

    def _list(self, tree: Tree, roles: tuple[str, ...], word: str) -> str:
        nodes = tree.by_role(*roles)
        if not nodes:
            return f"There are no {word}s on this page."
        names = [n.name or "unnamed" for n in nodes]
        return f"{len(nodes)} {word}s: " + "; ".join(names) + "."

    # ----- the confirmation gate -----

    def _confirm(self) -> str:
        action = self.pending
        assert action is not None
        tree = self.tree or self.refresh()
        if action.irreversible and self.confirmations == 0:
            self.confirmations = 1
            return self.say(f"{action.consequence(tree)} Say yes again to go ahead, or no to stop.")
        self.pending, self.confirmations = None, 0
        return self.say(self._execute(action))

    def _execute(self, action: Action) -> str:
        before = self.tree or self.refresh()
        b = self.browser
        if action.kind == "click":
            b.click(action.ref)
        elif action.kind == "fill":
            b.fill(action.ref, action.text)
        elif action.kind == "check":
            b.check(action.ref, True)
        elif action.kind == "uncheck":
            b.check(action.ref, False)
        elif action.kind == "select":
            b.select(action.ref, action.text)
        elif action.kind == "press":
            b.press(action.ref, action.text)
        else:  # pragma: no cover - parse() never yields other kinds
            raise ValueError(action.kind)
        self.events.append(Event("action", f"{action.kind} {action.ref} {action.text}".strip()))
        after = self.refresh()
        return self._report(action, before, after)

    def _report(self, action: Action, before: Tree, after: Tree) -> str:
        if after.url != before.url or after.title != before.title:
            self.events.append(Event("page", after.url))
            return "Done. " + self.summariser.summarise(after)
        if action.kind == "fill":
            return f"Done. Typed '{action.text}' into {action.node.name}."
        if action.kind == "select":
            return f"Done. {action.node.name} is now {action.text}."
        if action.kind in {"check", "uncheck"}:
            state = "checked" if action.kind == "check" else "not checked"
            return f"Done. {action.node.name} is now {state}."
        messages = [n.name for n in after.by_role("status", "alert") if n.name]
        if messages:
            return "Done. " + " ".join(messages)
        gained = len(after.nodes) - len(before.nodes)
        if gained > 0:
            new_names = [
                n.name for n in after.nodes if n.ref not in {m.ref for m in before.nodes} and n.name
            ]
            shown = "; ".join(new_names[:6])
            return f"Done. {gained} new items appeared: {shown}."
        if gained < 0:
            return f"Done. {-gained} items disappeared."
        return "Done. The page did not change."
