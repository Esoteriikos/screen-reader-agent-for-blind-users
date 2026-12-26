"""Turn an accessibility tree into a short spoken summary.

Three summarisers share one interface:

- ``RuleSummariser``: no model, fixed shape, the default. Its shape gives the
  coverage guarantee: every form field and every button is always named;
  links in the main landmark are named up to a budget; whatever is cut is
  counted so the user can ask for it.
- ``ModelSummariser``: any OpenAI-compatible chat endpoint. The tree is given
  as text and the model is asked for the same shape. Never used in tests.
- ``ScriptedSummariser``: returns canned text keyed by page title, for tests.
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from sra.tree import Node, Tree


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


@dataclass
class RuleSummariser:
    """Fixed-shape summary. ``link_budget`` caps named links per landmark."""

    link_budget: int = 8
    heading_budget: int = 6

    def summarise(self, tree: Tree) -> str:
        lines: list[str] = []
        lines.append(self._title_line(tree))
        headings = self._headings(tree)
        if headings:
            lines.append(headings)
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
        return " ".join(line for line in lines if line)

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
        form_names = {n.name for n in tree.by_role("form", "search") if n.name}
        title = (tree.title or "").lower()
        hs = [
            h
            for h in tree.headings()
            if h.name not in form_names and not (h.level == 1 and h.name.lower() in title)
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
                parts = [_field_phrase(f) for f in fields]
                line = f"Search: {_join(parts)}"
                if buttons:
                    line += f", button {button_names}"
                out.append(line + ".")
                continue
            label = f"Form {form.name}" if form and form.name else "A form"
            required = sum(1 for f in fields if f.required)
            head = f"{label}, {len(fields)} fields"
            if required:
                head += f", {required} required"
            parts = [_field_phrase(f) for f in fields]
            line = f"{head}: {_join(parts)}." if parts else head + "."
            if buttons:
                line += f" Then {'button' if len(buttons) == 1 else 'buttons'} {button_names}."
            out.append(line)
        return out

    def _actions(self, tree: Tree) -> str:
        in_form = {m.ref for members in tree.forms().values() for m in members}
        buttons = [n for n in tree.by_role("button") if n.ref not in in_form]
        main_links = [
            n
            for n in tree.by_role("link")
            if n.landmark and n.landmark.startswith(("main", "region", "complementary"))
        ]
        loose_links = [n for n in tree.by_role("link") if not n.landmark]
        parts = []
        if buttons:
            parts.append(f"Buttons: {_join([self._button_phrase(b) for b in buttons])}.")
        for label, links in (("In the main content, links", main_links), ("Links", loose_links)):
            if not links:
                continue
            shown = links[: self.link_budget]
            text = _join([link.name or "unnamed" for link in shown])
            more = len(links) - len(shown)
            s = f"{label}: {text}"
            if more > 0:
                s += f", and {more} more. Say 'list links' to hear them all"
            parts.append(s + ".")
        return " ".join(parts)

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
        out = []
        navs = [n for n in tree.landmarks() if n.role == "navigation"]
        for nav in navs:
            key = f"navigation {nav.name}" if nav.name else "navigation"
            links = [n for n in tree.by_role("link") if n.landmark == key]
            if not links:
                continue
            shown = links[: self.link_budget]
            label = f"{nav.name} navigation" if nav.name else "Navigation"
            s = f"{label}: {_join([link.name for link in shown])}"
            more = len(links) - len(shown)
            if more > 0:
                s += f", and {more} more"
            out.append(s + ".")
        return out


@dataclass
class ScriptedSummariser:
    """Canned summaries for tests, keyed by page title; falls back to rules."""

    script: dict[str, str] | Callable[[Tree], str]

    def summarise(self, tree: Tree) -> str:
        if callable(self.script):
            return self.script(tree)
        if tree.title in self.script:
            return self.script[tree.title]
        return RuleSummariser().summarise(tree)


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
    if kind == "scripted":
        return ScriptedSummariser({})
    raise ValueError(f"unknown summariser {kind!r}; use rule, model or scripted")
