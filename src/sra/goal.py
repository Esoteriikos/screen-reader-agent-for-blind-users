"""What to say on arrival, and which controls a goal needs.

The rules match the words of the goal with the words of each control. They do
not know that "close my account" means "delete". The served model does that
part (``model.py``); these rules check its answer and stand in when offline.

A goal that touches one control of a form gets the whole form, because a
required field left out would stop the user later. Whatever is not mentioned
is counted, never silently dropped.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

from sra.tree import TEXT_ROLES, Node, Tree

MOST_PARTS = 3  # parts of the page named in one answer
CLOSE = 0.6  # a part is named too when it scores this share of the best one
COMMON = frozenset(  # words that say nothing about which control is meant
    """a about all am an and any are as at be but by can do does for from get go has have how i i'd
    if in into is it its like me more my need no not of off on one only or other out page please
    say so some that the their them then there these they this those to too up us want was we what
    when where which who will with would you your""".split()  # noqa: SIM905
)


def stem(word: str) -> str:
    """Enough to match "cookies" with "cookie" and "registering" with "register"."""
    endings = ("ations", "ation", "ings", "ing", "ers", "er", "es", "ed", "s", "e", "y")
    while ending := next((e for e in endings if word.endswith(e) and len(word) - len(e) >= 3), ""):
        word = word.removesuffix(ending)
    return word.rstrip("iy") if len(word) > 4 else word


def words(text: str) -> set[str]:
    found = re.findall(r"[^\W_]+(?:'[^\W_]+)?", text.lower())
    return {stem(w) for w in found if w not in COMMON}


@dataclass(frozen=True)
class Part:
    """A whole form, or one control that stands alone."""

    nodes: tuple[Node, ...]
    form: Node | None = None


def parts(tree: Tree) -> list[Part]:
    forms = tree.forms()
    out = [Part(tuple(members), tree.find(ref)) for ref, members in forms.items()]
    inside = {n.ref for members in forms.values() for n in members}
    out += [Part((n,)) for n in tree.interactive() if n.ref not in inside]
    return out


def _words_of(part: Part) -> set[str]:
    said = [part.form.name] if part.form else []
    for n in part.nodes:
        said += [n.name, n.group or "", n.place or "", *n.options]
    return words(" ".join(said))


def relevant(tree: Tree, goal: str) -> list[Part]:
    """The parts of the page whose words the goal uses, best first. Rare words count more."""
    wanted = words(goal)
    candidates = [(p, _words_of(p)) for p in parts(tree)]
    total = len(candidates)
    weight = {
        w: math.log(1 + total / sum(w in has for _, has in candidates))
        for w in wanted
        if any(w in has for _, has in candidates)
    }
    scored = [(sum(weight.get(w, 0) for w in has), p) for p, has in candidates]
    best = max((s for s, _ in scored), default=0)
    if best == 0:
        return []
    close = [(s, p) for s, p in scored if s >= CLOSE * best]
    close.sort(key=lambda sp: -sp[0])  # stable, so ties stay in page order
    return [p for _, p in close[:MOST_PARTS]]


def short_field(n: Node, mark_required: bool = True) -> str:
    """A field in as few words as it can be told apart and used."""
    kind = {
        "combobox": "drop-down",
        "listbox": "list",
        "upload": "file upload",
        "checkbox": "checkbox",
        "switch": "switch",
        "slider": "slider",
        "radio": "",  # said once for the group
    }.get(n.role, "")
    if n.role == "combobox" and n.tag == "input":
        kind = ""
    said = [f"{n.said if n.name else 'unlabelled field'} {kind}".strip()]
    if n.required and mark_required:
        said.append("required")
    if n.role in {"checkbox", "radio", "switch"}:
        said += ["on"] if "checked" in n.states else []
    elif n.value:
        said.append(f"now {n.value}")
    if n.disabled:
        said.append("disabled")
    return ", ".join(said)


def short_fields(fields: list[Node]) -> str:
    needed = [f for f in fields if f.role != "radio"]
    all_required = len(needed) > 1 and all(f.required for f in needed)
    said: list[str] = ["all required"] if all_required else []
    group = None
    for f in fields:
        phrase = short_field(f, mark_required=not all_required)
        if f.group and f.group != group:
            phrase = f"{f.group}: {phrase}"
        elif f.role == "radio" and f.group:
            said[-1] += f", or {phrase}"
            continue
        group = f.group
        said.append(phrase)
    return "; ".join(said)


def describe(part: Part) -> str:
    if part.form is None:
        n = part.nodes[0]
        if n.is_field:
            return f"{short_field(n)}{f', in {n.place}' if n.place else ''}."
        state = next((f", {s}" for s in n.states if s in {"expanded", "collapsed"}), "")
        off = ", disabled" if n.disabled else ""
        where = f", in {n.place}" if n.place else ""
        return f"{n.role.capitalize()} {n.said}{where}{state}{off}."
    fields = [n for n in part.nodes if n.is_field]
    buttons = [n.said for n in part.nodes if n.role == "button"]
    said = [short_fields(fields)] if fields else []
    if buttons:
        said.append(f"button{'s' if len(buttons) > 1 else ''} {', '.join(buttons)}")
    name = f"Form {part.form.name}" if part.form.name else "Form"
    return f"{name}: {'; '.join(said)}."


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _listed(items: list[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def not_mentioned(tree: Tree, mentioned: Iterable[Node]) -> str:
    """How much of the page an answer left out, so the user knows there is more."""
    said = {n.ref for n in mentioned}
    left = [n for n in tree.interactive() if n.ref not in said]
    kinds = {
        "field": sum(n.is_field for n in left),
        "button": sum(n.role == "button" for n in left),
        "link": sum(n.role == "link" for n in left),
    }
    counts = [_count(k, thing) for thing, k in kinds.items() if k]
    return f"Not mentioned: {_listed(counts)}." if counts else ""


def parts_with(tree: Tree, refs: Iterable[str]) -> list[Part]:
    """The parts holding these controls, in the order given."""
    everything = parts(tree)
    found: list[Part] = []
    for ref in refs:
        part = next((p for p in everything if any(n.ref == ref for n in p.nodes)), None)
        if part and part not in found:
            found.append(part)
    return found[:MOST_PARTS]


NOTHING = "I found nothing here for that. Say 'read page' to hear what there is."


def answer(tree: Tree, found: list[Part]) -> str:
    """What the goal needs and how much else there is, or how to hear everything."""
    if not found:
        return NOTHING
    mentioned = [n for p in found for n in p.nodes]
    return tidy(" ".join([*map(describe, found), not_mentioned(tree, mentioned)]))


def arrival(tree: Tree) -> str:
    """A new page in one breath: its title, anything urgent, and how much is on it."""
    title = tree.title or "Untitled page"
    said = [f"{title}."]
    first = next((h for h in tree.headings() if h.level == 1), None)
    if first and first.name.lower() not in title.lower():
        said.append(f"{first.name}.")
    said += [f"A dialog is open: {d.name or 'unnamed'}." for d in tree.by_role("dialog")]
    said += [f"{n.name}." for n in tree.by_role("alert", "status") if n.name]
    forms = [r for r in tree.forms() if (f := tree.find(r)) is None or f.role != "search"]
    inside = {n.ref for members in tree.forms().values() for n in members}
    loose = [n for n in tree.interactive() if n.ref not in inside]
    text = " ".join(n.name for n in tree.by_role(*TEXT_ROLES)).split()
    kinds = {
        "form": len(forms),
        "field": sum(n.is_field for n in loose),
        "button": sum(n.role == "button" for n in loose),
        "link": sum(n.role == "link" for n in loose),
        "word": len(text),
    }
    counts = [_count(k, thing) for thing, k in kinds.items() if k]
    if any(f.role == "search" for r in tree.forms() if (f := tree.find(r))):
        counts.append("a search box")
    if counts:
        said.append(f"{_listed(counts)}.")
    if unread := len(tree.by_role("unreadable")):
        said.append(f"{_count(unread, 'embedded part')} that I cannot read.")
    return tidy(" ".join(said))


def tidy(text: str) -> str:
    """One full stop where a name already ends its own sentence."""
    return re.sub(r"([.?!])\.(?=\s|$)", r"\1", " ".join(text.split()))
