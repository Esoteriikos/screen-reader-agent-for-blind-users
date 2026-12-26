"""The accessibility tree as the agent sees it.

A flat list of nodes in document order. Each node has a role, an accessible
name, states, and a stable reference (``ref``) that the browser can act on.
This is what a screen reader reads; it is not the DOM.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

LANDMARK_ROLES = frozenset(
    {"banner", "navigation", "main", "complementary", "contentinfo", "search", "form", "region"}
)
INTERACTIVE_ROLES = frozenset(
    {
        "link",
        "button",
        "textbox",
        "searchbox",
        "checkbox",
        "radio",
        "combobox",
        "listbox",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "upload",
    }
)
FIELD_ROLES = frozenset(
    {
        "textbox",
        "searchbox",
        "checkbox",
        "radio",
        "combobox",
        "listbox",
        "slider",
        "spinbutton",
        "switch",
        "upload",
    }
)
TEXT_ROLES = ("paragraph", "listitem", "cell", "columnheader", "rowheader", "text")
# Words in a control's name that mean the action is hard or impossible to undo.
IRREVERSIBLE_WORDS = (
    "submit|pay|buy|purchase|order|checkout|check out|delete|remove|send|confirm|transfer|book"
    "|unsubscribe|cancel subscription|sign up|register|apply|post|publish|save|erase|discard"
)
_IRREVERSIBLE = re.compile(rf"\b(?:{IRREVERSIBLE_WORDS})\b", re.I)


@dataclass(frozen=True)
class Node:
    ref: str
    role: str
    name: str
    tag: str = ""
    states: tuple[str, ...] = ()
    level: int | None = None
    landmark: str | None = None
    form: str | None = None
    value: str | None = None
    href: str | None = None
    description: str | None = None
    input_type: str | None = None
    options: tuple[str, ...] = ()
    group: str | None = None
    place: str | None = None  # where a control with a repeated or missing name is
    guessed: bool = False  # the page gives no name; this one comes from the words nearby
    live: str | None = None  # polite, assertive or off, when the page marks this part as live

    @property
    def said(self) -> str:
        """The name as it is spoken. A guess is never passed off as the page's own word."""
        if not self.name:
            return "unlabelled"
        return f"possibly {self.name}" if self.guessed else self.name

    @property
    def interactive(self) -> bool:
        return self.role in INTERACTIVE_ROLES

    @property
    def is_field(self) -> bool:
        return self.role in FIELD_ROLES

    @property
    def is_landmark(self) -> bool:
        return self.role in LANDMARK_ROLES

    @property
    def required(self) -> bool:
        return "required" in self.states

    @property
    def disabled(self) -> bool:
        return "disabled" in self.states

    @property
    def irreversible(self) -> bool:
        """A click on this control probably cannot be undone.

        A site search is a submit button too, but it only navigates. A link
        counts only when its name starts with such a word ("Delete account"),
        so that a headline mentioning a pay deal does not. A button that the
        page does not name could do anything, so it is treated as one.
        """
        if (self.landmark or "").startswith("search"):
            return False
        if self.role == "button":
            unknown = self.guessed or not self.name
            return unknown or self.input_type == "submit" or bool(_IRREVERSIBLE.search(self.name))
        if self.role == "link":
            return bool(_IRREVERSIBLE.match(self.name))
        return False

    def spoken(self) -> str:
        """How a screen reader would announce this node in a read-out."""
        parts: list[str] = []
        if self.role == "heading":
            parts.append(f"heading level {self.level or 2}")
        elif self.role in {"paragraph", "listitem", "cell", "columnheader", "rowheader", "text"}:
            pass
        else:
            parts.append(self.role.replace("_", " "))
        if self.name:
            parts.append(self.said)
        if self.value:
            parts.append(self.value)
        for s in self.states:
            parts.append(s.replace("_", " "))
        if self.description:
            parts.append(self.description)
        return ", ".join(parts)


@dataclass
class Tree:
    url: str
    title: str
    nodes: list[Node] = field(default_factory=list)

    def find(self, ref: str) -> Node | None:
        for n in self.nodes:
            if n.ref == ref:
                return n
        return None

    def by_role(self, *roles: str) -> list[Node]:
        return [n for n in self.nodes if n.role in roles]

    def interactive(self) -> list[Node]:
        return [n for n in self.nodes if n.interactive]

    def headings(self) -> list[Node]:
        return self.by_role("heading")

    def landmarks(self) -> list[Node]:
        return [n for n in self.nodes if n.is_landmark]

    def fields(self) -> list[Node]:
        return [n for n in self.nodes if n.is_field]

    def forms(self) -> dict[str, list[Node]]:
        """Fields grouped by the form they belong to, in document order."""
        out: dict[str, list[Node]] = {}
        for n in self.nodes:
            if n.form and (n.is_field or n.role == "button"):
                out.setdefault(n.form, []).append(n)
        return out

    def word_count(self) -> int:
        return sum(len(n.spoken().split()) for n in self.nodes)

    def to_dict(self) -> dict[str, Any]:
        return {"url": self.url, "title": self.title, "nodes": [asdict(n) for n in self.nodes]}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Tree:
        nodes = []
        for raw in data.get("nodes", []):
            raw = dict(raw)
            raw["states"] = tuple(raw.get("states") or ())
            raw["options"] = tuple(raw.get("options") or ())
            nodes.append(Node(**raw))
        return cls(url=data.get("url", ""), title=data.get("title", ""), nodes=nodes)

    @classmethod
    def from_json(cls, text: str) -> Tree:
        return cls.from_dict(json.loads(text))
