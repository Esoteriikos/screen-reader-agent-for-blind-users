"""Turn an accessibility tree into a short spoken summary.

Two summarisers share one interface:

- ``ModelSummariser``: any OpenAI-compatible chat endpoint, normally vLLM.
- ``RuleSummariser``: the offline mode. It has a fixed shape: every form field
  and every button is always named; links in the main landmark are named up to
  a budget; whatever is cut is counted so the user can ask for it.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from sra.tree import Node, Tree

TEXT_ROLES = ("paragraph", "listitem", "cell", "columnheader", "rowheader", "text")

SHORT_TEXT = 12  # announcing shorter text would take as long as reading it


class Summariser(Protocol):
    def summarise(self, tree: Tree) -> str: ...


def _join(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _field_phrase(n: Node) -> str:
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
    s = n.name or "unlabelled field"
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
    return s


def _field_phrases(fields: list[Node]) -> list[str]:
    """One phrase per field; a group's question is said once, before its first option."""
    out, group = [], None
    for f in fields:
        phrase = _field_phrase(f)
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
        words = " ".join(n.name for n in tree.by_role(*TEXT_ROLES)).split()
        if len(words) > SHORT_TEXT:
            lines.append(f"{len(words)} words of text. Say 'read text' to hear them.")
        elif words:
            lines.append(f"Text: {' '.join(words)}.")
        return re.sub(r"([.?!])\.(?=\s|$)", r"\1", " ".join(line for line in lines if line))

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
            button_names = _join([b.name or "unlabelled" for b in buttons])
            if form and form.role == "search":
                parts = _field_phrases(fields)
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
            parts = _field_phrases(fields)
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
            parts.append(f"Fields: {'; '.join(_field_phrases(loose))}.")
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
        shown = _join([link.name or "unnamed" for link in links[: self.link_budget]])
        more = len(links) - self.link_budget
        return shown + (f", and {more} more. Say 'list links' to hear them all" if more > 0 else "")

    def _button_phrase(self, b: Node) -> str:
        s = b.name or "unlabelled"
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


def tree_as_text(tree: Tree) -> str:
    """The tree as one line per node, the way the model and the baseline see it."""
    return "\n".join(f"[{n.ref}] {n.spoken()}" for n in tree.nodes)


@dataclass
class ModelSummariser:
    """OpenAI-compatible chat completions. Settings from arguments or SRA_MODEL_* env vars."""

    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    timeout: float = 60.0
    fallback: Summariser | None = None

    PROMPT = (
        "You write what a screen reader should say about a web page to a blind user. "
        "You are given the page's accessibility tree, one node per line, with a reference "
        "in brackets. Write a short spoken summary, under 120 words, in this order: the page "
        "title and its landmarks; the headings; every form with its fields, saying which are "
        "required; every button by its exact name; the main links by exact name. Never invent "
        "a control. Never drop a form field or a button. Use the exact accessible names so the "
        "user can refer to them. Plain sentences, no lists, no markdown."
    )

    def summarise(self, tree: Tree) -> str:
        base = (self.base_url or os.environ.get("SRA_MODEL_BASE_URL") or "").rstrip("/")
        model = self.model or os.environ.get("SRA_MODEL_NAME") or ""
        key = self.api_key or os.environ.get("SRA_MODEL_API_KEY") or ""
        if not base or not model:
            if self.fallback:
                return self.fallback.summarise(tree)
            raise RuntimeError("Set SRA_MODEL_BASE_URL and SRA_MODEL_NAME to use the model.")
        body = json.dumps(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": self.PROMPT},
                    {"role": "user", "content": tree_as_text(tree)},
                ],
                "temperature": 0,
            }
        ).encode()
        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key or 'none'}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                data = json.loads(resp.read())
            return data["choices"][0]["message"]["content"].strip()
        except Exception:
            if self.fallback:
                return self.fallback.summarise(tree)
            raise


def make_summariser(kind: str) -> Summariser:
    if kind == "rule":
        return RuleSummariser()
    if kind == "model":
        return ModelSummariser(fallback=RuleSummariser())
    raise ValueError(f"unknown summariser {kind!r}; use rule or model")
