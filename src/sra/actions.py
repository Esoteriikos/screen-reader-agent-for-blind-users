"""From an instruction in words to one concrete, confirmable action.

The agent never executes anything here. It proposes an ``Action`` naming the
element by role and accessible name; ``agent.py`` holds the confirmation gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sra.tree import Node, Tree

STOP_WORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "to",
        "on",
        "in",
        "into",
        "for",
        "of",
        "button",
        "link",
        "field",
        "box",
        "checkbox",
        "please",
        "and",
        "with",
        "my",
        "me",
        "it",
        "that",
        "this",
    }
)


@dataclass(frozen=True)
class Action:
    kind: str  # click, fill, check, uncheck, select, press
    ref: str
    node: Node
    text: str = ""

    @property
    def irreversible(self) -> bool:
        return self.kind in {"click", "press"} and self.node.irreversible

    def describe(self) -> str:
        n = self.node
        label = f"the {_role_word(n)} '{n.name or 'unlabelled'}'"
        if self.kind == "click":
            return f"Click {label}"
        if self.kind == "fill":
            return f"Type '{self.text}' into {label}"
        if self.kind == "check":
            return f"Check {label}"
        if self.kind == "uncheck":
            return f"Uncheck {label}"
        if self.kind == "select":
            return f"Choose '{self.text}' in {label}"
        if self.kind == "press":
            return f"Press {self.text} in {label}"
        return f"{self.kind} {label}"

    def consequence(self, tree: Tree) -> str:
        """What an irreversible action will do, for the second confirmation."""
        n = self.node
        if n.form:
            fields = [m for m in tree.nodes if m.form == n.form and m.is_field]
            filled = [m for m in fields if m.value or "checked" in m.states]
            empty_required = [m for m in fields if m.required and not m.value]
            s = f"This submits the form with {len(fields)} fields"
            if filled:
                s += f", {len(filled)} filled in"
            if empty_required:
                s += f". {len(empty_required)} required field(s) still empty: " + ", ".join(
                    m.name for m in empty_required
                )
            return s + ". It cannot be undone from this page."
        return f"'{n.name}' sounds like an action that cannot be undone."


@dataclass
class Proposal:
    action: Action | None
    message: str
    candidates: list[Node] = field(default_factory=list)


def _role_word(n: Node) -> str:
    return {
        "textbox": "text field",
        "searchbox": "search field",
        "combobox": "drop-down",
        "spinbutton": "number field",
        "upload": "file upload",
    }.get(n.role, n.role)


def _tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in STOP_WORDS]


def score(query: str, node: Node) -> float:
    """How well a spoken description matches a node's accessible name. 0 means no match."""
    q = query.strip().lower()
    name = (node.name or "").lower()
    if not q or not name:
        return 0.0
    if q == name:
        return 3.0
    if q == node.ref:
        return 3.0
    if q in name:
        return 2.0 + len(q) / max(len(name), 1)
    qt, nt = set(_tokens(q)), set(_tokens(name))
    if not qt or not nt:
        return 0.0
    overlap = len(qt & nt)
    if overlap == 0:
        return 0.0
    return overlap / len(qt) + 0.5 * overlap / len(nt)


def match(tree: Tree, query: str, roles: frozenset[str] | None = None) -> list[Node]:
    """Nodes that match the query, best first. Disabled controls are excluded."""
    pool = [n for n in tree.interactive() if not n.disabled]
    if roles:
        pool = [n for n in pool if n.role in roles]
    scored = [(score(query, n), n) for n in pool]
    scored = [(s, n) for s, n in scored if s > 0]
    scored.sort(key=lambda p: -p[0])
    if not scored:
        return []
    best = scored[0][0]
    return [n for s, n in scored if s >= best - 0.25]


CLICK_ROLES = frozenset(
    {"button", "link", "tab", "menuitem", "switch", "checkbox", "radio", "option"}
)
TEXT_ROLES = frozenset({"textbox", "searchbox", "spinbutton", "combobox"})
CHECK_ROLES = frozenset({"checkbox", "radio", "switch", "menuitemcheckbox", "menuitemradio"})
SELECT_ROLES = frozenset({"combobox", "listbox"})

_TARGET = r"(?:the\s+)?(?P<target>.+?)"
_TEXT = r"['\"]?(?P<text>.+?)['\"]?"
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^(?:type|enter|write|put|fill(?: in)?)\s+" + _TEXT + r"\s+"
            r"(?:in|into|in the|into the|to|for)\s+" + _TARGET + r"(?:\s+(?:field|box))?$"
        ),
        "fill",
    ),
    (
        re.compile(r"^(?:fill(?: in)?|set)\s+" + _TARGET + r"\s+(?:with|to|as)\s+" + _TEXT + "$"),
        "fill",
    ),
    (
        re.compile(
            r"^(?:choose|select|pick)\s+" + _TEXT + r"\s+(?:in|from|for|under)\s+" + _TARGET + "$"
        ),
        "select",
    ),
    (re.compile(r"^(?:uncheck|untick|turn off|disable)\s+" + _TARGET + "$"), "uncheck"),
    (re.compile(r"^(?:check|tick|turn on|enable)\s+" + _TARGET + "$"), "check"),
    (
        re.compile(
            r"^(?:press|hit)\s+(?P<text>enter|return|escape|space|tab)"
            r"(?:\s+(?:in|on)\s+(?:the\s+)?(?P<target>.+))?$"
        ),
        "press",
    ),
    (
        re.compile(
            r"^(?:click|press|push|tap|activate|open|follow|go to|select|choose|expand|collapse"
            r"|toggle|submit)\s+(?:on\s+)?" + _TARGET + r"(?:\s+(?:button|link|tab))?$"
        ),
        "click",
    ),
    (re.compile(r"^(?:search(?: the site)? for|search)\s+" + _TEXT + "$"), "search"),
]


def parse(instruction: str) -> tuple[str, str, str] | None:
    """Return (kind, target, text) or None when the words do not name an action."""
    s = instruction.strip().rstrip(".!").strip()
    low = s.lower()
    for pat, kind in _PATTERNS:
        m = pat.match(low)
        if not m:
            continue
        gd = m.groupdict()
        target = (gd.get("target") or "").strip().strip("'\"")
        text = (gd.get("text") or "").strip()
        # Keep the user's casing for text that is typed.
        if text:
            idx = low.find(text)
            text = s[idx : idx + len(text)] if idx >= 0 else text
        return kind, target, text
    return None


def propose(tree: Tree, instruction: str) -> Proposal:
    """One concrete action for the instruction, or a message saying what is missing."""
    parsed = parse(instruction)
    if parsed is None:
        return Proposal(
            None,
            "I did not understand that as an action. Say for example "
            "'click Send message' or 'type Ada into Full name'.",
        )
    kind, target, text = parsed
    if kind == "search":
        boxes = [
            n
            for n in tree.interactive()
            if n.role == "searchbox" or (n.role == "textbox" and "search" in (n.name or "").lower())
        ]
        if not boxes:
            return Proposal(None, "There is no search field on this page.")
        return Proposal(
            Action("fill", boxes[0].ref, boxes[0], text),
            f"I propose: {Action('fill', boxes[0].ref, boxes[0], text).describe()}. "
            "Yes to continue?",
        )
    if kind == "press" and not target:
        focused = [n for n in tree.interactive() if n.is_field]
        if not focused:
            return Proposal(None, "Say which field to press the key in.")
        node = focused[0]
        action = Action("press", node.ref, node, text.capitalize())
        return Proposal(action, f"I propose: {action.describe()}. Yes to continue?")
    roles = {
        "fill": TEXT_ROLES,
        "select": SELECT_ROLES,
        "check": CHECK_ROLES,
        "uncheck": CHECK_ROLES,
        "click": None,
        "press": None,
    }[kind]
    found = match(tree, target, roles)
    if not found and kind == "click":
        found = match(tree, target, None)
    if not found:
        what = {
            "fill": "text field",
            "select": "drop-down",
            "check": "checkbox",
            "uncheck": "checkbox",
        }.get(kind, "control")
        return Proposal(None, f"I cannot find a {what} called '{target}' on this page.")
    if len(found) > 1 and len({n.name for n in found}) > 1:
        names = ", ".join(f"'{n.name}' ({_role_word(n)})" for n in found[:4])
        return Proposal(None, f"Several controls match '{target}': {names}. Which one?", found)
    node = found[0]
    if kind == "click" and node.role in CHECK_ROLES:
        kind = "uncheck" if "checked" in node.states else "check"
    if kind == "select" and node.options and text:
        opts = [o for o in node.options if o.lower() == text.lower()] or [
            o for o in node.options if text.lower() in o.lower()
        ]
        if not opts:
            return Proposal(
                None,
                f"'{node.name}' has no option '{text}'. Options are: "
                + ", ".join(node.options)
                + ".",
            )
        text = opts[0]
    if kind == "press":
        text = text.capitalize()
    action = Action(kind, node.ref, node, text)
    msg = f"I propose: {action.describe()}. Yes to continue?"
    return Proposal(action, msg)
