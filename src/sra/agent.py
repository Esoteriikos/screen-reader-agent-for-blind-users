"""The agent loop: summarise, propose one action, act only after a yes.

Everything the agent says goes through ``say``; everything the user says comes
in through ``handle``. The confirmation gate lives here and nowhere else:
``_act`` is the only place that acts on the page, and it is reached only from a
confirmed ``pending`` action.
"""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass, field, replace

from sra.actions import Action, propose
from sra.browser import Browser, BrowserError
from sra.changes import Changes, compare
from sra.goal import arrival, tidy
from sra.several import propose_several
from sra.summarise import RuleSummariser, Summariser, SummaryError, tree_as_text
from sra.tree import TEXT_ROLES, Node, Tree

# A yes must be the whole utterance. "ok, don't" and "go to Parking" are not a yes.
YES = re.compile(
    r"(?:yes|y|yeah|yep|yup|ok|okay|sure|confirm|go ahead|do it|proceed)"
    r"(?:[ ,]+(?:please|go ahead|do it|confirm))?"
)
NO = re.compile(r"(?:no|n|nope|stop|cancel|don't|do not|never mind|nevermind|abort|wait)\b.*")
ORDINALS = {
    "1": 0, "one": 0, "first": 0,
    "2": 1, "two": 1, "second": 1,
    "3": 2, "three": 2, "third": 2,
    "4": 3, "four": 3, "fourth": 3,
}  # fmt: skip


WHAT_CHANGED = {"what changed", "what has changed", "what's new", "anything new"}
NO_CHANGE = "Done. The page did not change."


@dataclass(frozen=True)
class Options:
    """Ways to say less. Each can be turned off, so its saving can be measured alone."""

    goal_first: bool = True  # ask what the user wants instead of summarising the page
    short_turns: bool = True  # name the action and ask; report only what is not as asked
    several_fields: bool = True  # fill several fields from one sentence, with one yes
    changes_only: bool = True  # say what is new, gone or different, not what was there before
    by_place: bool = True  # tell controls with one name apart by where they are


@dataclass
class Event:
    kind: str  # said, heard, action, page
    text: str


def _sentences(nodes: list[Node]) -> str:
    return tidy(" ".join(f"{n.name}." for n in nodes))


def _still_there(action: Action, tree: Tree) -> bool:
    now = tree.find(action.ref)
    named = (action.node.role, action.node.name)
    return now is not None and (now.role, now.name) == named and not now.disabled


@dataclass
class Agent:
    browser: Browser
    summariser: Summariser = field(default_factory=RuleSummariser)
    options: Options = Options()
    events: list[Event] = field(default_factory=list)
    tree: Tree | None = None
    pending: Action | None = None
    also: list[Action] = field(default_factory=list)  # more fields under the same yes
    model_failures: int = 0
    choices: list[Action] = field(default_factory=list)
    places: dict[str, str] = field(default_factory=dict)  # where controls with one name are
    changes: Changes = field(default_factory=Changes)  # the last ones, for "what changed"
    counted: set[str] = field(default_factory=set)  # quiet items already counted once
    warned: str | None = None  # the consequence already spoken for the pending action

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
        self.places = {n.ref: n.place for n in self.tree.nodes if n.place}
        if not self.options.by_place:
            self.tree.nodes = [replace(n, place=None) for n in self.tree.nodes]
        return self.tree

    def describe(self) -> str:
        tree = self.refresh()
        self.events.append(Event("page", tree.url))
        if self.options.goal_first:
            return self.say(f"{arrival(tree)} What do you want to do?")
        return self.say(self._summarise(tree))

    def _summarise(self, tree: Tree, wish: str | None = None) -> str:
        """The page, or only what a wish needs.

        A failed model is announced, never hidden: the user should know what they are hearing.
        """

        def ask(summariser: Summariser) -> str:
            return summariser.summarise(tree) if wish is None else summariser.answer(tree, wish)

        try:
            return ask(self.summariser)
        except SummaryError as exc:
            self.model_failures += 1
            return f"{exc} This answer is by rules. {ask(RuleSummariser())}"

    # ----- the one entry point for the user's words -----

    def handle(self, utterance: str) -> str:
        try:
            return self._hear(utterance)
        except BrowserError as exc:
            self._drop()
            return self.say(f"I cannot read the page: {exc}. Nothing was done.")

    def _hear(self, utterance: str) -> str:
        self.events.append(Event("heard", utterance))
        text = utterance.strip()
        if not text:
            news = self._news() if self.options.changes_only and not self.pending else ""
            return self.say(news or "I did not hear anything.")
        words = text.lower().strip(" .!?")
        choices, self.choices = self.choices, []
        if self.pending is None:
            chosen = self._chosen(words, choices)
            if chosen is not None:
                self.pending = chosen
                return self.say(chosen.question(self.options.short_turns))
            if YES.fullmatch(words):
                return self.say("Nothing is waiting for a yes.")
            return self.say(self._respond(text, self._news()))
        if YES.fullmatch(words):
            return self._confirm()
        self._drop()
        if NO.fullmatch(words):
            return self.say("Cancelled. Nothing was done.")
        return self.say("Dropped the earlier proposal. " + self._respond(text, self._news()))

    @staticmethod
    def _chosen(words: str, choices: list[Action]) -> Action | None:
        m = re.fullmatch(r"(?:the |number |option )*(\w+)(?: one)?", words)
        index = ORDINALS.get(m.group(1), -1) if m else -1
        return choices[index] if 0 <= index < len(choices) else None

    def _drop(self) -> None:
        self.pending, self.also, self.warned = None, [], None

    def _news(self) -> str:
        """Read the page again and say what it did by itself since the last reading."""
        before = self.tree
        if not self.options.changes_only or before is None:
            return ""
        after = self.refresh()
        if after.url != before.url:
            self.changes = Changes()
            return f"The page moved on by itself. {self._arrive(after)}"
        found = compare(before, after)
        if found:
            self.changes = found
        said = _sentences(found.live())
        quiet = {n.ref for n in found.quiet()} - self.counted
        self.counted |= quiet
        if quiet:
            said += f" {len(quiet)} other change{'s' if len(quiet) > 1 else ''} on the page."
        return said.strip()

    def _arrive(self, tree: Tree) -> str:
        self.events.append(Event("page", tree.url))
        self.counted.clear()
        return arrival(tree) if self.options.goal_first else self._summarise(tree)

    def _respond(self, text: str, news: str = "") -> str:
        """The answer to anything but a yes or a no, after any news from the page."""
        low = text.lower().rstrip(".!?")
        if low in WHAT_CHANGED and self.options.changes_only:
            return news if news and not self.changes else self.changes.in_full()
        return f"{news} {self._reply(text, low)}".strip()

    def _reply(self, text: str, low: str) -> str:
        tree = self.tree or self.refresh()
        if low in {"help", "what can i say"}:
            return (
                "Say 'read page' for a summary, 'list links', 'list headings', 'list forms' "
                "or 'list buttons' for detail, 'read text' for the words, 'what changed' for news, "
                "'read everything' for the whole page, or an action like 'click Send message' or "
                "'type Ada into Full name'. Fill several fields at once with their names, like "
                "'Full name Ada, Email address ada@example.org'. I always ask before acting."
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
            return self._summarise(self.refresh())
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
            parts = [f"{n.said} ({n.role}{', required' if n.required else ''})" for n in fields]
            return f"{len(fields)} fields: " + "; ".join(parts) + "."
        if low in {"read text", "read the text"}:
            text = [n.name for n in tree.by_role(*TEXT_ROLES) if n.name]
            return " ".join(text) or "There is no other text on this page."
        if low in {"read everything", "read all", "read the whole page"}:
            return tree_as_text(tree).replace("\n", ". ")
        several = propose_several(tree, text) if self.options.several_fields else None
        proposal = several or propose(tree, text)
        self.pending, self.choices = proposal.action, proposal.choices
        self.also = proposal.also
        if self.options.goal_first and proposal.wish:
            return self._summarise(tree, wish=text)
        if proposal.action and not self.also:
            return proposal.action.question(self.options.short_turns)
        return proposal.message

    def _list(self, tree: Tree, roles: tuple[str, ...], word: str) -> str:
        nodes = tree.by_role(*roles)
        if not nodes:
            return f"There are no {word}s on this page."
        names = [n.said + (f", in {n.place}" if n.place else "") for n in nodes]
        return f"{len(nodes)} {word}s: " + "; ".join(names) + "."

    # ----- the confirmation gate -----

    def _confirm(self) -> str:
        action = self.pending
        assert action is not None
        old = self.tree
        tree = self.refresh()
        planned = [action, *self.also]
        while_waiting = compare(old, tree) if old and self.options.changes_only else Changes()
        news = _sentences(while_waiting.live())
        if (old and tree.url != old.url) or not all(_still_there(a, tree) for a in planned):
            self._drop()
            changed = "The page changed since I asked. Nothing was done. Say it again."
            return self.say(f"{news} {changed}".strip())
        if action.irreversible:
            short = self.options.short_turns
            consequence = action.consequence(tree, short)
            # An alert that arrived since the question may change the answer, so ask again.
            if consequence != self.warned or while_waiting.live("assertive"):
                self.warned = consequence
                again = "Yes again?" if short else "Say yes again to go ahead, or no to stop."
                return self.say(f"{news} {consequence} {again}".strip())
        self._drop()
        done_before = len(self.actions_done())
        try:
            result = self._fill_in(planned) if len(planned) > 1 else self._execute(action)
        except BrowserError as exc:
            if len(self.actions_done()) > done_before:
                return self.say(f"I did it, but then I could not read the page: {exc}.")
            result = f"That did not work: {exc}. Check the page before trying again."
            with contextlib.suppress(BrowserError):
                self.refresh()
        return self.say(f"{result} {news}".strip())

    def _fill_in(self, actions: list[Action]) -> str:
        """Fill fields in order. Stop at the first surprise and say what was and was not done."""
        start = self.tree or self.refresh()
        done: list[str] = []
        odd: list[str] = []
        for i, action in enumerate(actions):
            left = ", ".join(a.node.name for a in actions[i:])
            so_far = f"Filled in {', '.join(done)}. " if done else ""
            before = self.tree or self.refresh()
            if not _still_there(action, before):
                return f"{so_far}The page changed, so I stopped. Not filled in: {left}."
            acted = len(self.actions_done())
            try:
                after = self._act(action)
            except BrowserError as exc:
                if len(self.actions_done()) > acted:
                    left = ", ".join(a.node.name for a in actions[i + 1 :]) or "nothing"
                    return (
                        f"Filled in {', '.join([*done, action.node.name])}, but then I could not "
                        f"read the page: {exc}. Not filled in: {left}."
                    )
                with contextlib.suppress(BrowserError):
                    self.refresh()
                return f"{so_far}{action.node.name} did not work: {exc}. Not filled in: {left}."
            done.append(action.node.name)
            if after.url != before.url or after.title != before.title:
                return f"Filled in {', '.join(done)}. {self._report(action, before, after)}"
            if not action.worked(after):
                odd.append(self._not_as_asked(action, after))
        result = " ".join(odd) or f"Done. {len(done)} fields filled in."
        if self.options.changes_only and self.tree:
            result += " " + self._caused(actions, start, self.tree)
        return result.strip()

    def _execute(self, action: Action) -> str:
        before = self.tree or self.refresh()
        return self._report(action, before, self._act(action))

    def _act(self, action: Action) -> Tree:
        """The only place that touches the page. Reached only from ``_confirm``."""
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
        self.events.append(Event("action", action.describe()))
        return self.refresh()

    def _report(self, action: Action, before: Tree, after: Tree) -> str:
        if after.url != before.url or after.title != before.title:
            return f"Done. {self._arrive(after)}"
        result = self._field_report(action, after)
        if self.options.changes_only:
            changes = self._caused([action], before, after)
            return f"{result or 'Done.'} {changes}" if changes else result or NO_CHANGE
        if result:
            return result
        messages = [n.name for n in after.by_role("status", "alert") if n.name]
        if messages:
            return "Done. " + " ".join(messages)
        gained = len(after.nodes) - len(before.nodes)
        if gained > 0:
            old = {m.ref for m in before.nodes}
            new_names = [n.name for n in after.nodes if n.ref not in old and n.name]
            return f"Done. {gained} new items appeared: {'; '.join(new_names[:6])}."
        if gained < 0:
            return f"Done. {-gained} items disappeared."
        return NO_CHANGE

    def _field_report(self, action: Action, after: Tree) -> str:
        """What became of a field, or nothing for a click or a key."""
        if action.kind in {"click", "press"}:
            return ""
        if self.options.short_turns:
            return "Done." if action.worked(after) else self._not_as_asked(action, after)
        if action.kind == "fill":
            return f"Done. Typed {action.spoken_text} into {action.node.name}."
        if action.kind == "select":
            return f"Done. {action.node.name} is now {action.text}."
        state = "checked" if action.kind == "check" else "not checked"
        return f"Done. {action.node.name} is now {state}."

    def _caused(self, actions: list[Action], before: Tree, after: Tree) -> str:
        """What else changed because of these actions, besides the fields themselves."""
        found = compare(before, after)
        self.changes = found
        set_here = {a.ref for a in actions if a.kind not in {"click", "press"}}
        groups = {a.node.group for a in actions if a.node.role == "radio" and a.node.group}
        others = [
            n
            for n in found.changed
            if n.ref not in set_here and not (n.role == "radio" and n.group in groups)
        ]
        return Changes(found.new, found.gone, others).after_action()

    @staticmethod
    def _not_as_asked(action: Action, after: Tree) -> str:
        """The page accepted the action but holds something else, such as a reformatted number."""
        n = after.find(action.ref)
        name = action.node.name or "the field"
        if n is None:
            return f"I did it, but {name} is no longer on the page."
        if action.kind in {"check", "uncheck"}:
            state = "checked" if "checked" in n.states else "not checked"
            return f"I did it, but {name} is {state}."
        return f"I did it, but {name} now says {n.value or 'nothing'}."
