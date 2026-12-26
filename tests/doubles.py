"""Test doubles: a browser that records what it was asked to do, and canned summaries."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from sra.summarise import RuleSummariser
from sra.tree import Node, Tree


@dataclass
class RecordingBrowser:
    tree: Tree
    actions: list[tuple[str, ...]] = field(default_factory=list)
    _url: str = ""

    def goto(self, url: str) -> None:
        self._url = url
        self.actions.append(("goto", url))

    def read(self) -> Tree:
        return replace(self.tree)  # a new reading each time, as from a real page

    def _node(self, ref: str) -> Node:
        n = self.tree.find(ref)
        if n is None:
            raise KeyError(ref)
        return n

    def _replace(self, ref: str, **changes: object) -> None:
        self.tree.nodes = [replace(n, **changes) if n.ref == ref else n for n in self.tree.nodes]

    def click(self, ref: str) -> None:
        self._node(ref)
        self.actions.append(("click", ref))

    def fill(self, ref: str, text: str) -> None:
        self._node(ref)
        self._replace(ref, value=text)
        self.actions.append(("fill", ref, text))

    def check(self, ref: str, checked: bool = True) -> None:
        n = self._node(ref)
        states = tuple(s for s in n.states if s not in {"checked", "not checked"})
        self._replace(ref, states=states + (("checked",) if checked else ("not checked",)))
        self.actions.append(("check", ref, str(checked)))

    def select(self, ref: str, option: str) -> None:
        self._node(ref)
        self._replace(ref, value=option)
        self.actions.append(("select", ref, option))

    def press(self, ref: str, key: str) -> None:
        self._node(ref)
        self.actions.append(("press", ref, key))

    def url(self) -> str:
        return self._url or self.tree.url

    def text(self) -> str:
        return "\n".join(n.name for n in self.tree.nodes if n.name)

    def close(self) -> None:
        pass


@dataclass
class CannedSummariser:
    """Fixed summaries keyed by page title; other pages get the rule-based one."""

    by_title: dict[str, str]

    def summarise(self, tree: Tree) -> str:
        return self.by_title.get(tree.title) or RuleSummariser().summarise(tree)

    def answer(self, tree: Tree, wish: str) -> str:
        return RuleSummariser().answer(tree, wish)
