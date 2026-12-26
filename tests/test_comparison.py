"""The read-out costs, counted by hand on a page small enough to check."""

from __future__ import annotations

from compare_with_readout import readout
from sra.tasks import Act, Task, TaskResult
from sra.tree import Node, Tree

PAGE = Tree(
    "a.html",
    "Two words",
    [
        Node("e1", "link", "Home"),  # "link, Home": 2 words
        Node("e2", "heading", "Join", level=1),  # "heading level 1, Join": 4
        Node("e3", "textbox", "Name"),  # 2
        Node("e4", "link", "Terms"),  # 2
        Node("e5", "textbox", "Email"),  # 2
        Node("e6", "button", "Send"),  # 2
    ],
)
DONE = Tree("b.html", "Done", [Node("e1", "heading", "Thank you", level=1)])  # 5 words


def result(*refs: str) -> TaskResult:
    acts = [Act(PAGE, ref, in_summary=True, new_page=i == 0) for i, ref in enumerate(refs)]
    return TaskResult(Task("t", "a.html", "", "", (), {}), acts=acts, final=DONE)


def test_document_order_hears_everything_up_to_each_control() -> None:
    cost = readout(result("e3", "e6"), by_kind=False)
    # title 2 + e1..e3 8 + e4..e6 6 + new title 1 + new heading 5
    assert cost.words == 22
    assert cost.inputs == (3 + 1) + (3 + 1)


def test_quick_keys_hear_only_the_same_kind() -> None:
    cost = readout(result("e5", "e6"), by_kind=True)
    # title 2 + two text fields 4 + one button 2 + new title 1 + new heading 5
    assert cost.words == 14
    assert cost.inputs == (2 + 1) + (1 + 1)


def test_going_back_up_the_page_is_counted() -> None:
    cost = readout(result("e6", "e4"), by_kind=False)
    # title 2 + all six 14 + back over e5, e4 4 + new title 1 + new heading 5
    assert cost.words == 26


def test_only_what_appeared_is_heard_when_the_page_stays() -> None:
    r = result("e6")
    r.final = Tree("a.html", "Two words", [*PAGE.nodes, Node("e7", "status", "Sent to Sam")])
    # title 2 + all six 14 + "status, Sent to Sam" 4
    assert readout(r, by_kind=False).words == 20
