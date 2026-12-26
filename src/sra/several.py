"""Several fields in one sentence: "Full name Ada, Email address ada@example.org".

The sentence is cut at the names of the page's own fields. A name counts only
at the start, or after a comma, semicolon, full stop, "and" or "then", so a
field called "To" is not found in the middle of a message. What was
understood is read back before anything is filled in. Buttons and links are never part
of it, so a form cannot be sent this way.
"""

from __future__ import annotations

import re

from sra.actions import Action, Proposal, resolve
from sra.tree import Node, Tree

_LEAD = re.compile(r"^\s*(?:please\s+)?(?:(?:fill in|fill|set|enter|put)\b[:,]?\s*)?", re.I)
_YES = {"", "yes", "on", "checked", "ticked", "true"}
_NO = {"no", "off", "unchecked", "unticked", "false"}


def _labels(tree: Tree) -> dict[str, list[Node]]:
    """Every name a field answers to. A radio group answers to its question."""
    out: dict[str, list[Node]] = {}
    for n in tree.fields():
        label = (n.group or "") if n.role == "radio" else n.name
        if label and not n.disabled and n.role != "upload":
            out.setdefault(label.lower(), []).append(n)
    return out


def _cut(sentence: str, labels: dict[str, list[Node]]) -> list[tuple[str, str]]:
    """Pairs of field name and value, or nothing when it does not start with a field name."""
    if not labels:
        return []
    names = "|".join(re.escape(name) for name in sorted(labels, key=len, reverse=True))
    text = _LEAD.sub("", sentence, count=1)
    found = re.compile(
        rf"(?:^|[,;.]\s+(?:(?:and|then)\s+)*|\s+(?:and|then)\s+)(?:(?:my|the)\s+)?"
        rf"(?P<name>{names})(?!\w)",
        re.I,
    )
    marks, seen = [], set()
    for m in found.finditer(text):
        name = m.group("name").lower()
        if name not in seen:  # said again, it is part of a value
            seen.add(name)
            marks.append((m.start(), m.end(), name))
    if len(marks) < 2 or marks[0][0] != 0:
        return []
    ends = [start for start, _, _ in marks[1:]] + [len(text)]
    return [(name, text[end:stop]) for (_, end, name), stop in zip(marks, ends, strict=True)]


def _value(said: str, node: Node) -> str:
    value = re.sub(r"^\s*(?:[:=]|is\b)?\s*", "", said).rstrip(" ,;")
    return value if "multi line" in node.states else value.rstrip(".")


def propose_several(tree: Tree, sentence: str) -> Proposal | None:
    """One proposal for all the fields named, or None when fewer than two are."""
    labels = _labels(tree)
    actions: list[Action] = []
    for name, said in _cut(sentence, labels):
        nodes = labels[name]
        value = _value(said, nodes[0])
        if nodes[0].role == "radio":
            nodes = [n for n in nodes if n.name.lower() == value.lower()] or [
                n for n in nodes if value and value.lower() in n.name.lower()
            ]
            if len(nodes) != 1:
                choices = ", ".join(n.name for n in labels[name])
                return _problem(f"Choose one of these for {labels[name][0].group}: {choices}.")
        if len(nodes) > 1:
            return _problem(f"{len(nodes)} fields are called {nodes[0].name}. Fill those alone.")
        node = nodes[0]
        if node.role == "radio":
            kind = "check"
        elif node.role in {"checkbox", "switch"}:
            if value.lower() not in _YES | _NO:
                return _problem(f"Say yes or no for {node.name}.")
            kind = "check" if value.lower() in _YES else "uncheck"
        elif not value:
            return _problem(f"Say what to put in {node.name}.")
        else:
            kind = "fill"
        one = resolve(kind, node, value)
        if one.action is None:
            return _problem(one.message)
        actions.append(one.action)
    if not actions:
        return None
    return Proposal(actions[0], question(actions), also=actions[1:])


def _problem(message: str) -> Proposal:
    return Proposal(None, f"{message} Nothing was filled in.")


def question(actions: list[Action]) -> str:
    """Every value is read back, because one yes covers them all."""
    said = []
    for a in actions:
        n = a.node
        if n.role == "radio":
            said.append(f"{n.group}, {n.name}")
        elif a.kind in {"check", "uncheck"}:
            said.append(f"{n.name}, {'yes' if a.kind == 'check' else 'no'}")
        else:
            said.append(f"{n.name}, {a.spoken_text.strip(chr(39))}")
    return f"{'; '.join(said)}. Fill in these {len(actions)}?"
