"""What is different between two readings of a page, and how much of it to say.

Items are compared by their reference. Pages that rebuild their content give
the same words new references, so an item that left and an identical one that
came cancel out.

A page can mark a part as live, which is its author's way of saying "read this
out when it changes". Those parts are read. Anything else that changes without
the user having acted is only counted, or a clock would talk over the user.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from sra.tree import TEXT_ROLES, Node, Tree

MOST_NEW = 6  # new items named after an action; the rest are counted


def _content(n: Node) -> tuple[object, ...]:
    return (n.role, n.name, n.value or "", n.states, n.landmark or "")


def _phrase(n: Node) -> str:
    if n.role in TEXT_ROLES or n.role in {"status", "alert", "log"}:
        return n.name
    return f"{n.role} {n.name or 'unlabelled'}"


@dataclass
class Changes:
    new: list[Node] = field(default_factory=list)
    gone: list[Node] = field(default_factory=list)
    changed: list[Node] = field(default_factory=list)  # as they are now

    def __bool__(self) -> bool:
        return bool(self.new or self.gone or self.changed)

    def live(self, *kinds: str) -> list[Node]:
        """New or changed text the page asks to have read out."""
        kinds = kinds or ("polite", "assertive")
        return [n for n in self.new + self.changed if n.live in kinds and n.name]

    def quiet(self) -> list[Node]:
        """Everything else, except parts the page marks as not worth saying, such as timers."""
        return [n for n in self.new + self.changed + self.gone if not n.live]

    def after_action(self) -> str:
        """The user caused this, so what appeared is probably what they wanted."""
        said = [n.name for n in self.live()]
        new = [_phrase(n) for n in self.new if not n.live and (n.name or n.interactive)]
        if new:
            more = len(new) - MOST_NEW
            said.append(
                "New: " + "; ".join(new[:MOST_NEW]) + (f"; {more} more" if more > 0 else "")
            )
        if not said and self.changed:
            said.append("Changed: " + "; ".join(map(_now, self.changed[:MOST_NEW])))
        if not said and self.gone:
            said.append(f"{len(self.gone)} item{'s' if len(self.gone) > 1 else ''} gone")
        return " ".join(s if s.endswith((".", "!", "?")) else s + "." for s in said)

    def in_full(self) -> str:
        parts = [
            ("New", [_phrase(n) for n in self.new if n.name]),
            ("Changed", [_now(n) for n in self.changed]),
            ("Gone", [_phrase(n) for n in self.gone if n.name]),
        ]
        said = [f"{label}: {'; '.join(items)}." for label, items in parts if items]
        return " ".join(said) or "Nothing has changed."


def _now(n: Node) -> str:
    states = ", ".join(s for s in n.states if s not in {"required", "multi line"})
    return ", ".join(p for p in (_phrase(n), n.value or "", states) if p)


def compare(before: Tree, after: Tree) -> Changes:
    old = {n.ref: n for n in before.nodes}
    now = {n.ref for n in after.nodes}
    new = [n for n in after.nodes if n.ref not in old]
    gone = [n for n in before.nodes if n.ref not in now]
    changed = [n for n in after.nodes if n.ref in old and _content(n) != _content(old[n.ref])]
    moved = Counter(map(_content, new)) & Counter(map(_content, gone))
    return Changes(_without(new, moved), _without(gone, moved), changed)


def _without(nodes: list[Node], moved: Counter[tuple[object, ...]]) -> list[Node]:
    left, out = Counter(moved), []
    for n in nodes:
        if left[_content(n)] > 0:
            left[_content(n)] -= 1
        else:
            out.append(n)
    return out
