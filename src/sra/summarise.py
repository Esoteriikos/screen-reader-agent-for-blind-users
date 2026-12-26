"""Turn an accessibility tree into a short spoken summary, by rules.

This is the offline mode. The summary has a fixed shape: every form field and
every button is named; links are named up to a budget; whatever is cut is
counted so the user can ask for it. ``model.py`` holds the model-written one.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from sra import goal
from sra.tree import TEXT_ROLES, Node, Tree

SHORT_TEXT = 12  # announcing shorter text would take as long as reading it


class SummaryError(RuntimeError):
    """The summariser could not produce a summary."""


class Summariser(Protocol):
    def summarise(self, tree: Tree) -> str:
        """The whole page."""

    def answer(self, tree: Tree, wish: str) -> str:
        """Only what the user's wish needs."""


def _join(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def field_phrase(n: Node) -> str:
    role = {
        "searchbox": "search field",
        "combobox": "drop-down",
        "listbox": "list",
        "spinbutton": "number field",
        "upload": "file upload",
        "slider": "slider",
        "switch": "switch",
        "checkbox": "checkbox",
        "radio": "radio button",
    }.get(n.role, "")
    if n.role == "combobox" and n.tag == "input":
        role = "with suggestions"
    s = n.said if n.name else "unlabelled field"
    if role:
        s += f" {role}"
    if n.required:
        s += ", required"
    if n.role in {"checkbox", "radio", "switch"}:
        s += ", checked" if "checked" in n.states else ", not checked"
    elif n.value:
        s += f", currently {n.value}"
    elif n.role == "combobox" and n.options:
        s += f", {len(n.options)} options"
    if n.disabled:
        s += ", disabled"
    return s + _place(n)


def _place(n: Node) -> str:
    return f" in {n.place}" if n.place else ""


def field_phrases(fields: list[Node]) -> list[str]:
    """One phrase per field; a group's question is said once, before its first option."""
    out, group = [], None
    for f in fields:
        phrase = field_phrase(f)
        if f.group and f.group != group:
            phrase = f"{f.group}: {phrase}"
        group = f.group
        out.append(phrase)
    return out


@dataclass
class RuleSummariser:
    """Fixed-shape summary. ``link_budget`` caps named links per landmark."""

    link_budget: int = 8
    heading_budget: int = 6

    def summarise(self, tree: Tree) -> str:
        lines = [self._title_line(tree)]
        headings = self._headings(tree)
        if headings:
            lines.append(headings)
        lines.extend(self._dialogs(tree))
        for form_line in self._forms(tree):
            lines.append(form_line)
        actions = self._actions(tree)
        if actions:
            lines.append(actions)
        for nav_line in self._navigation(tree):
            lines.append(nav_line)
        status = tree.by_role("status", "alert")
        for s in status:
            if s.name:
                lines.append(f"Status message: {s.name}.")
        if unread := len(tree.by_role("unreadable")):
            lines.append(f"Embedded parts that I cannot read: {unread}.")
        words = " ".join(n.name for n in tree.by_role(*TEXT_ROLES)).split()
        if len(words) > SHORT_TEXT:
            lines.append(f"{len(words)} words of text. Say 'read text' to hear them.")
        elif words:
            lines.append(f"Text: {' '.join(words)}.")
        return goal.tidy(" ".join(line for line in lines if line))

    def answer(self, tree: Tree, wish: str) -> str:
        return goal.answer(tree, goal.relevant(tree, wish))

    def _title_line(self, tree: Tree) -> str:
        landmarks = [n for n in tree.landmarks() if n.role not in {"form", "search"}]
        names = []
        for lm in landmarks:
            label = {
                "banner": "header",
                "navigation": "navigation",
                "main": "main content",
                "complementary": "sidebar",
                "contentinfo": "footer",
                "region": "region",
            }.get(lm.role, lm.role)
            if lm.role in {"navigation", "region", "complementary"} and lm.name:
                label = f"{lm.name} {label}"
            names.append(label)
        line = f"Page: {tree.title or 'untitled'}."
        if names:
            line += f" Landmarks: {_join(names)}."
        return line

    def _headings(self, tree: Tree) -> str:
        said_elsewhere = {
            n.name for n in tree.by_role("form", "search", "dialog", "region", "link", "button")
        }
        title = (tree.title or "").lower()
        hs = [
            h
            for h in tree.headings()
            if h.name not in said_elsewhere and not (h.level == 1 and h.name.lower() in title)
        ]
        if not hs:
            return ""
        shown = hs[: self.heading_budget]
        text = _join([f"{h.name}" for h in shown])
        more = len(hs) - len(shown)
        line = f"Headings: {text}"
        if more > 0:
            line += f", and {more} more"
        return line + "."

    def _dialogs(self, tree: Tree) -> list[str]:
        return [f"A dialog is open: {d.name or 'unnamed'}." for d in tree.by_role("dialog")]

    def _forms(self, tree: Tree) -> list[str]:
        out = []
        for form_ref, members in tree.forms().items():
            form = tree.find(form_ref)
            fields = [m for m in members if m.is_field]
            buttons = [m for m in members if m.role == "button"]
            if not fields and not buttons:
                continue
            button_names = _join([b.said + _place(b) for b in buttons])
            if form and form.role == "search":
                parts = field_phrases(fields)
                line = f"Search: {'; '.join(parts)}"
                if buttons:
                    line += f", button {button_names}"
                out.append(line + ".")
                continue
            label = f"Form {form.name}" if form and form.name else "A form"
            required = sum(1 for f in fields if f.required)
            head = f"{label}, {len(fields)} field{'' if len(fields) == 1 else 's'}"
            if required:
                head += f", {required} required"
            parts = field_phrases(fields)
            line = f"{head}: {'; '.join(parts)}." if parts else head + "."
            if buttons:
                line += f" Then {'button' if len(buttons) == 1 else 'buttons'} {button_names}."
            out.append(line)
        return out

    def _actions(self, tree: Tree) -> str:
        """Controls outside forms. Every link lands in exactly one group, so none is uncounted."""
        in_form = {m.ref for members in tree.forms().values() for m in members}
        parts = []
        loose = [n for n in tree.fields() if n.ref not in in_form]
        if loose:
            parts.append(f"Fields: {'; '.join(field_phrases(loose))}.")
        buttons = [n for n in tree.by_role("button") if n.ref not in in_form]
        if buttons:
            parts.append(f"Buttons: {_join([self._button_phrase(b) for b in buttons])}.")
        links = [n for n in tree.by_role("link") if not _in(n, "navigation")]
        main = [n for n in links if _in(n, "main", "region", "complementary", "dialog", "form")]
        other = [n for n in links if n not in main]
        for label, group in (("Links in the content", main), ("Other links", other)):
            if group:
                parts.append(f"{label}: {self._links(group)}.")
        return " ".join(parts)

    def _links(self, links: list[Node]) -> str:
        shown = _join([k.said + _place(k) for k in links[: self.link_budget]])
        more = len(links) - self.link_budget
        return shown + (f", and {more} more. Say 'list links' to hear them all" if more > 0 else "")

    def _button_phrase(self, b: Node) -> str:
        s = b.said + _place(b)
        if "expanded" in b.states:
            s += " (expanded)"
        elif "collapsed" in b.states:
            s += " (collapsed)"
        if b.disabled:
            s += " (disabled)"
        return s

    def _navigation(self, tree: Tree) -> list[str]:
        groups: dict[str, list[Node]] = {}
        for link in tree.by_role("link"):
            if _in(link, "navigation"):
                groups.setdefault(link.landmark or "", []).append(link)
        return [
            f"{(key.removeprefix('navigation') + ' navigation').strip().capitalize()}: "
            f"{self._links(links)}."
            for key, links in groups.items()
        ]


def _in(node: Node, *roles: str) -> bool:
    return (node.landmark or "").split(" ")[0] in roles


def tree_as_text(tree: Tree, private: bool = False) -> str:
    """The tree as one line per node. ``private`` hides what the user typed into text fields."""
    lines = []
    for n in tree.nodes:
        typed = n.role in {"textbox", "searchbox", "spinbutton"} or n.tag == "input"
        if private and n.value and typed:
            n = replace(n, value="filled in")
        lines.append(f"[{n.ref}] {n.spoken()}")
    return "\n".join(lines)
