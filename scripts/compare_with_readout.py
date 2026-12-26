"""Compare the agent with reading the accessibility tree, on the 20 tasks.

All methods use the same pages, trees and controls. For each task this counts
the words a listener hears and the inputs they give, for:

- ``readout``: the page read in document order until the needed control.
- ``quick_keys``: jumping between items of the same kind, as screen readers
  allow with one key per kind, hearing each item passed. This is the harder
  comparison: it assumes the user knows the kind of control in advance and
  makes no mistakes.
- ``agent``: the conversation, including its questions and the confirmations.

Both read-outs hear the page title on arrival, keep their place between steps,
and finish by hearing the result. Typing itself is one input for every method.

    uv run python scripts/compare_with_readout.py --offline
    uv run python scripts/compare_with_readout.py
"""

from __future__ import annotations

import argparse
import json
import pathlib
import platform
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import version

from sra.browser import PlaywrightBrowser
from sra.model import ModelSummariser
from sra.summarise import RuleSummariser
from sra.tasks import TaskResult, load_tasks, run_task
from sra.tree import Node, Tree

ROOT = pathlib.Path(__file__).resolve().parent.parent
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

    def hear(self, *nodes: Node) -> None:
        self.words += sum(len(n.spoken().split()) for n in nodes)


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
            cost.words += len(act.tree.title.split())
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
        cost.words += len(result.final.title.split())
    cost.hear(*_result_nodes(last, result.final))
    return cost


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rule-based summaries")
    parser.add_argument("--out", type=pathlib.Path, help="default: results/tasks-<summaries>.json")
    args = parser.parse_args()
    summariser = RuleSummariser() if args.offline else ModelSummariser()
    label = "rules" if args.offline else "model"
    rows, failed = [], []
    with PlaywrightBrowser() as browser:
        chromium = browser.version()
        for task in load_tasks(ROOT / "fixtures" / "tasks.json"):
            r = run_task(task, ROOT / "fixtures" / "pages", browser, summariser)
            row = {"task": task.id, "completed": r.ok, "failures": r.failures}
            if r.ok:
                order, keys = readout(r, by_kind=False), readout(r, by_kind=True)
                row |= {
                    "words": {"readout": order.words, "quick_keys": keys.words, "agent": r.words},
                    "inputs": {
                        "readout": order.inputs,
                        "quick_keys": keys.inputs,
                        "agent": r.inputs,
                    },
                    "agent_first_summary_words": r.summary_words,
                    "controls_needed": len(r.acts),
                    "controls_not_in_summary": r.not_in_summary,
                    "model_failures": r.model_failures,
                }
            else:
                failed.append(task.id)
            rows.append(row)
    done = [r for r in rows if r["completed"]]
    methods = ("readout", "quick_keys", "agent")
    totals = {
        "tasks": len(rows),
        "completed": len(done),
        "controls_needed": sum(r["controls_needed"] for r in done),
        "controls_not_in_summary": sum(len(r["controls_not_in_summary"]) for r in done),
        "words": {m: sum(r["words"][m] for r in done) for m in methods},
        "agent_first_summary_words": sum(r["agent_first_summary_words"] for r in done),
        "inputs": {m: sum(r["inputs"][m] for r in done) for m in methods},
        "tasks_where_agent_says_fewer_words_than": {
            m: sum(r["words"]["agent"] < r["words"][m] for r in done) for m in methods[:2]
        },
    }
    report = {
        "command": "uv run python scripts/compare_with_readout.py"
        + (" --offline" if args.offline else ""),
        "commit": _git("rev-parse", "HEAD") + ("-dirty" if _git("status", "--porcelain") else ""),
        "summaries": label,
        "model": None if args.offline else summariser.model,
        "source": "fixtures/tasks.json: tasks, pages and instructions written by the author",
        "software": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "playwright": version("playwright"),
            "chromium": chromium,
        },
        "totals": totals,
        "tasks": rows,
    }
    out = args.out or ROOT / "results" / f"tasks-{label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(totals, indent=2))
    print(f"written to {out}")
    if failed:
        print(f"not completed: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
