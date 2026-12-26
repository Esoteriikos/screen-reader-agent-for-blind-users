"""Compare the agent with reading the accessibility tree, on the 20 tasks.

All methods use the same pages, trees and controls. For each task this counts
the words a listener hears and the inputs they give, for:

- ``readout``: the page read in document order until the needed control.
- ``quick_keys``: jumping between items of the same kind, as screen readers
  allow with one key per kind, hearing each item passed. This is the harder
  comparison: it assumes the user knows the kind of control in advance and
  makes no mistakes.
- ``agent``: the conversation, including its questions and the confirmations.
- ``agent_other_words``: the same with the second wording of each goal, which was
  written before the goal matcher.
- ``agent_full_summary``: the agent before any of the changes that make it say less.

Both read-outs hear the page title on arrival, keep their place between steps,
and finish by hearing the result. Typing itself is one input for every method.

    uv run python scripts/compare_with_readout.py --offline
    uv run python scripts/compare_with_readout.py
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from dataclasses import dataclass, field, fields

from report import ROOT, about, write
from sra.agent import Options
from sra.browser import PlaywrightBrowser
from sra.model import ModelSummariser
from sra.summarise import RuleSummariser
from sra.tasks import TaskResult, load_tasks, run_task
from sra.tree import Node, Tree

AGENTS = {
    "agent_full_summary": (Options(**{f.name: False for f in fields(Options)}), False),
    "agent": (Options(), False),
    "agent_other_words": (Options(), True),
}
METHODS = ("readout", "quick_keys", *AGENTS)
KINDS = [
    {"link"},
    {"button"},
    {"heading"},
    {"checkbox", "switch"},
    {"radio"},
    {"textbox", "searchbox", "spinbutton"},
    {"combobox", "listbox"},
]


@dataclass
class Cost:
    words: int = 0
    inputs: int = 0
    heard: list[str] = field(default_factory=list)

    def hear(self, *nodes: Node) -> None:
        self.hear_text(*(n.spoken() for n in nodes))

    def hear_text(self, *texts: str) -> None:
        self.heard += texts
        self.words += sum(len(t.split()) for t in texts)


def _kind(node: Node) -> set[str]:
    return next((k for k in KINDS if node.role in k), {node.role})


def _path(nodes: list[Node], start: int, target: int) -> list[Node]:
    """Items heard going from ``start`` (exclusive) to ``target``, in either direction."""
    if target > start:
        return nodes[start + 1 : target + 1]
    return nodes[target:start][::-1] or [nodes[target]]


def _result_nodes(before: Tree, after: Tree) -> list[Node]:
    """What tells the user it worked: the new page's first heading, or what appeared."""
    if after.url != before.url:
        return after.headings()[:1]
    old = {(n.ref, n.name) for n in before.nodes}
    return [n for n in after.nodes if (n.ref, n.name) not in old and not n.is_field]


def readout(result: TaskResult, by_kind: bool) -> Cost:
    """Cost of the same acts by reading out the tree, in order or by kind of item."""
    cost, place = Cost(), -1
    for act in result.acts:
        nodes = act.tree.nodes
        if act.new_page:
            cost.hear_text(act.tree.title)
            place = -1
        target = next(i for i, n in enumerate(nodes) if n.ref == act.ref)
        heard = _path(nodes, place, target)
        if by_kind:
            kind = _kind(nodes[target])
            heard = [n for n in heard if n.role in kind]
        cost.hear(*heard)
        cost.inputs += len(heard) + 1  # one key per item, one to use the control
        place = target
    assert result.final is not None
    last = result.acts[-1].tree
    if result.final.url != last.url:
        cost.hear_text(result.final.title)
    cost.hear(*_result_nodes(last, result.final))
    return cost


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rule-based summaries")
    parser.add_argument("--out", type=pathlib.Path, help="default: results/tasks-<summaries>.json")
    args = parser.parse_args()
    summariser = RuleSummariser() if args.offline else ModelSummariser()
    label = "rules" if args.offline else "model"
    rows = []
    with PlaywrightBrowser() as browser:
        for task in load_tasks(ROOT / "fixtures" / "tasks.json"):
            runs = {
                name: run_task(
                    task,
                    ROOT / "fixtures" / "pages",
                    browser,
                    summariser,
                    options=options,
                    other_words=other_words,
                )
                for name, (options, other_words) in AGENTS.items()
            }
            row = {
                "task": task.id,
                "completed": all(r.ok for r in runs.values()),
                "failures": {name: r.failures for name, r in runs.items() if r.failures},
            }
            if row["completed"]:
                # One control at a time, so each read-out starts from the last control used.
                acts = runs["agent_full_summary"]
                costs = {
                    "readout": readout(acts, by_kind=False),
                    "quick_keys": readout(acts, by_kind=True),
                    **{name: Cost(r.words, r.inputs) for name, r in runs.items()},
                }
                row |= {
                    "words": {name: c.words for name, c in costs.items()},
                    "inputs": {name: c.inputs for name, c in costs.items()},
                    "controls_needed": len(acts.acts),
                    "controls_not_offered": {name: r.not_offered for name, r in runs.items()},
                    "model_failures": sum(r.model_failures for r in runs.values()),
                }
            rows.append(row)
    done = [r for r in rows if r["completed"]]
    totals = {
        "tasks": len(rows),
        "completed": len(done),
        "controls_needed": sum(r["controls_needed"] for r in done),
        "controls_not_offered": {
            name: sum(len(r["controls_not_offered"][name]) for r in done) for name in AGENTS
        },
        "words": {m: sum(r["words"][m] for r in done) for m in METHODS},
        "inputs": {m: sum(r["inputs"][m] for r in done) for m in METHODS},
        "tasks_where_agent_is_lower_than": {
            f"{m}, {unit}": sum(r[unit]["agent"] < r[unit][m] for r in done)
            for m in METHODS[:2]
            for unit in ("words", "inputs")
        },
        "tasks_where_agent_is_higher_than": {
            f"{m}, {unit}": sum(r[unit]["agent"] > r[unit][m] for r in done)
            for m in METHODS[:2]
            for unit in ("words", "inputs")
        },
    }
    report = about("scripts/compare_with_readout.py" + (" --offline" if args.offline else "")) | {
        "summaries": label,
        "model": None if args.offline else summariser.model,
        "totals": totals,
        "tasks": rows,
    }
    write(args.out or ROOT / "results" / f"tasks-{label}.json", report)
    print(json.dumps(totals, indent=2))
    failed = [r["task"] for r in rows if not r["completed"]]
    if failed:
        print(f"not completed: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
