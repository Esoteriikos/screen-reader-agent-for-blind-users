"""From an instruction in words to one concrete, confirmable action.

The agent never executes anything here. It proposes an ``Action`` naming the
element by role and accessible name; ``agent.py`` holds the confirmation gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sra.goal import COMMON
from sra.tree import Node, Tree

STOP_WORDS = frozenset({"button", "link", "field", "box", "checkbox"})


@dataclass(frozen=True)
class Action:
    kind: str  # click, fill, check, uncheck, select, press
    ref: str
    node: Node
    text: str = ""
    place: str = ""  # said when other controls have the same name

    @property
    def irreversible(self) -> bool:
        if self.kind == "press":
            # Enter in a form field submits the form, whatever the field is called.
            n = self.node
            submits = self.text == "Enter" and n.is_field and "multi line" not in n.states
            searching = (n.landmark or "").startswith("search")
            return n.irreversible or (submits and bool(n.form) and not searching)
        return self.kind == "click" and self.node.irreversible

    @property
    def spoken_text(self) -> str:
        """The typed text as it may be said aloud. Passwords never are."""
        return "the password you gave" if self.node.input_type == "password" else f"'{self.text}'"

    def describe(self) -> str:
        n = self.node
        label = f"the {_role_word(n)} '{n.said}'"
        if n.group:
            label += f" under '{n.group}'"
        if self.place:
            label += f" in '{self.place}'"
        if self.kind == "click":
            return f"Click {label}"
        if self.kind == "fill":
            return f"Type {self.spoken_text} into {label}"
        if self.kind == "check":
            return f"Check {label}"
        if self.kind == "uncheck":
            return f"Uncheck {label}"
        if self.kind == "select":
            return f"Choose '{self.text}' in {label}"
        if self.kind == "press":
            return f"Press {self.text} in {label}"
        return f"{self.kind} {label}"

    def question(self, short: bool = False) -> str:
        """The proposal as it is said. The short form tells the kind of control by its verb."""
        if not short:
            return f"I propose: {self.describe()}. Yes to continue?"
        n = self.node
        name = n.said if n.name else f"the unlabelled {_role_word(n)}"
        if self.kind == "click":
            said = f"{'Open' if n.role == 'link' else 'Press'} {name}"
        elif self.kind == "fill":
            said = f"Type {self.spoken_text} into {name}"
        elif self.kind == "select":
            said = f"Set {name} to {self.text}"
        elif self.kind == "press":
            said = f"Press {self.text} in {name}"
        elif n.role == "radio":
            return f"Choose {name}{f' for {n.group}' if n.group else ''}".rstrip("?") + "?"
        else:
            said = f"{'Check' if self.kind == 'check' else 'Uncheck'} {name}"
        if n.group:
            said += f" under {n.group}"
        if self.place:
            said += f", in {self.place}"
        return said.rstrip("?") + "?"

    def worked(self, after: Tree) -> bool:
        """The page now holds what was asked for. Only for actions that set a field."""
        n = after.find(self.ref)
        if n is None:
            return False
        if self.kind == "fill":
            if n.input_type == "password":
                return bool(n.value)  # what it holds is never read
            return " ".join((n.value or "").split()) == " ".join(self.text.split())
        if self.kind == "select":
            return n.value == self.text
        return ("checked" in n.states) == (self.kind == "check")

    def consequence(self, tree: Tree, short: bool = False) -> str:
        """What an irreversible action will do, for the second confirmation."""
        n = self.node
        if n.form:
            fields = [m for m in tree.nodes if m.form == n.form and m.is_field]
            filled = [m for m in fields if m.value or "checked" in m.states]
            empty_required = [
                m for m in fields if m.required and not m.value and "checked" not in m.states
            ]
            if short:
                s = f"This sends the form, {len(filled)} of {len(fields)} fields filled"
                if empty_required:
                    s += f". Still empty: {', '.join(m.name for m in empty_required)}"
                return s + ". It cannot be undone."
            s = f"This submits the form with {len(fields)} fields"
            if filled:
                s += f", {len(filled)} filled in"
            if empty_required:
                s += f". {len(empty_required)} required field(s) still empty: " + ", ".join(
                    m.name for m in empty_required
                )
            return s + ". It cannot be undone from this page."
        if n.guessed or not n.name:
            return "The page does not say what this button does. It may not be possible to undo."
        return (
            "It cannot be undone."
            if short
            else (f"'{n.name}' sounds like an action that cannot be undone.")
        )


@dataclass
class Proposal:
    action: Action | None
    message: str
    choices: list[Action] = field(default_factory=list)
    also: list[Action] = field(default_factory=list)  # done with the same yes, fields only
    wish: bool = False  # names no control here, so it may be what the user wants to achieve


def _role_word(n: Node) -> str:
    if n.role == "combobox" and n.tag == "input":
        return "text field"
    return {
        "textbox": "text field",
        "searchbox": "search field",
        "combobox": "drop-down",
        "spinbutton": "number field",
        "upload": "file upload",
        "radio": "radio button",
    }.get(n.role, n.role)


def _tokens(s: str) -> list[str]:
    said = re.findall(r"[a-z0-9]+", s.lower())
    # "about" should find the link "About", but not when it is one word of a sentence.
    return [t for t in said if t not in COMMON and t not in STOP_WORDS] or said


def score(query: str, node: Node | str) -> float:
    """How well a spoken description matches a node's accessible name. 0 means no match."""
    q = query.strip().lower()
    ref, name = ("", node) if isinstance(node, str) else (node.ref, node.name or "unlabelled")
    name = name.lower()
    if not q or not name:
        return 0.0
    if q == name:
        return 3.0
    if q == ref:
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


_TYPE = re.compile(r"^(?:type|enter|write|put)\s+(?P<rest>.+)$", re.I | re.S)


def _parse_typing(s: str) -> tuple[str, str, str] | None:
    """Split "type X into Y" on the last separator, so X may contain "in" or "to"."""
    m = _TYPE.match(s)
    if not m:
        return None
    rest = m.group("rest")
    for sep in ("into", "in", "to", "for"):
        parts = re.split(rf"\s+{sep}\s+(?:the\s+)?", rest, flags=re.I)
        if len(parts) > 1:
            target = parts[-1]
            cut = re.search(rf"\s+{sep}\s+(?:the\s+)?{re.escape(target)}$", rest, re.I)
            text = rest[: cut.start()] if cut else parts[0]
            target = re.sub(r"\s+(?:field|box)$", "", target.lower())
            return "fill", target.strip(" '\""), text.strip().strip("'\"")
    return None


def parse(instruction: str) -> tuple[str, str, str] | None:
    """Return (kind, target, text) or None when the words do not name an action."""
    s = instruction.strip().rstrip(".!").strip()
    typing = _parse_typing(s)
    if typing:
        return typing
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
            wish=True,
        )
    kind, target, text = parsed
    if kind == "search":
        boxes = [
            n
            for n in tree.interactive()
            if n.role == "searchbox" or (n.role == "textbox" and "search" in n.name.lower())
        ]
        if not boxes:
            return Proposal(None, "There is no search field on this page.", wish=True)
        return resolve("fill", boxes[0], text)
    if kind == "press" and not target:
        return Proposal(None, f"Say which control to press {text} in.")
    roles = {
        "fill": TEXT_ROLES,
        "select": SELECT_ROLES,
        "check": CHECK_ROLES,
        "uncheck": CHECK_ROLES,
    }.get(kind)
    found = match(tree, target, roles)
    if kind == "select" and not found:
        # "choose Yes for Right to work" names a radio button by its group.
        radios = [n for n in tree.by_role("radio") if score(target, n.group or "") > 0]
        found = match(Tree(tree.url, tree.title, radios), text)
        kind = "check"
    if not found:
        what = {
            "fill": "text field",
            "select": "drop-down",
            "check": "checkbox",
            "uncheck": "checkbox",
        }.get(kind, "control")
        missing = f"I cannot find a {what} called '{target}' on this page."
        return Proposal(None, missing, wish=kind != "fill")
    # Links with one name and one destination are the same choice.
    distinct = list({(n.name, n.href or n.ref): n for n in reversed(found)}.values())[::-1]
    if len(distinct) > 1:
        distinct = _by_place(distinct, target)
    if len(distinct) > 1:
        return _ask_which(target, kind, distinct[:4], text)
    return resolve(kind, distinct[0], text)


def _by_place(nodes: list[Node], target: str) -> list[Node]:
    """ "Edit for Work address": use the words that are not in the name to find where it is.

    Every such word must fit. "The holiday home" is not "Home address", and
    asking costs less than removing the wrong one.
    """

    def fits(n: Node) -> bool:
        rest = set(_tokens(target)) - set(_tokens(n.name))
        return bool(rest) and rest <= set(_tokens(n.place or ""))

    return [n for n in nodes if fits(n)] or nodes


def _where(n: Node) -> str:
    return n.place or n.landmark or ""


def _ask_which(target: str, kind: str, nodes: list[Node], text: str) -> Proposal:
    resolved = [(n, resolve(kind, n, text).action) for n in nodes]
    options = [(n, a) for n, a in resolved if a is not None]
    spoken = "; ".join(
        f"{i}, {_role_word(n)} '{n.said}'" + (f" in {_where(n)}" if _where(n) else "")
        for i, (n, _) in enumerate(options, 1)
    )
    message = f"Several controls match '{target}': {spoken}. Say the number."
    return Proposal(None, message, [a for _, a in options])


def resolve(kind: str, node: Node, text: str) -> Proposal:
    """The final action for one chosen node."""
    if kind == "click" and node.role == "radio":
        kind = "check"
    elif kind == "click" and node.role in CHECK_ROLES:
        kind = "uncheck" if "checked" in node.states else "check"
    if kind == "uncheck" and node.role == "radio":
        return Proposal(None, "A radio button is cleared by choosing another option.")
    if kind == "fill" and node.tag == "select":
        kind = "select"  # "type Parking fine into Topic" on a drop-down
    elif kind == "select" and node.tag == "input" and node.role == "combobox":
        kind = "fill"
    if kind == "select" and node.options:
        exact = [o for o in node.options if o.lower() == text.lower()]
        partial = [o for o in node.options if text.lower() in o.lower()]
        chosen = exact or partial
        if len(chosen) != 1:
            why = "has no option" if not chosen else "has several options matching"
            names = ", ".join(chosen or node.options)
            return Proposal(None, f"'{node.name}' {why} '{text}'. Options are: {names}.")
        text = chosen[0]
    if kind == "press":
        text = "Enter" if text.lower() == "return" else text.capitalize()
    action = Action(kind, node.ref, node, text, node.place or "")
    return propose_action(action)


def propose_action(action: Action) -> Proposal:
    return Proposal(action, action.question())
