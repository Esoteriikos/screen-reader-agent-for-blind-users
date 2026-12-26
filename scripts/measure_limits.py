"""How far the agent gets on pages with broken accessibility, and on very large pages.

Broken pages: eleven tasks, each on a page with a common accessibility failure,
with the agent's repairs off and on. Large pages: the time to read a page and
answer, and the words said, as the number of controls grows.

    uv run python scripts/measure_limits.py
"""

from __future__ import annotations

import argparse
import pathlib
import statistics
import sys
import tempfile
import time
from collections.abc import Callable

from report import ROOT, about, write
from sra.agent import Agent
from sra.browser import PlaywrightBrowser
from sra.goal import answer, relevant
from sra.summarise import RuleSummariser, tree_as_text
from sra.tasks import load_tasks, run_task

SIZES = (100, 1000, 5000, 10000)
REPEATS = 5


def broken_pages() -> dict[str, object]:
    out = {}
    for name, repair in {"without repairs": False, "with repairs": True}.items():
        rows = []
        with PlaywrightBrowser(repair=repair) as browser:
            for task in load_tasks(ROOT / "fixtures" / "broken-tasks.json"):
                r = run_task(task, ROOT / "fixtures" / "broken", browser, RuleSummariser())
                rows.append({"task": task.id, "completed": r.ok, "failures": r.failures})
        out[name] = {"tasks": len(rows), "completed": sum(r["completed"] for r in rows)}
        out[name]["results"] = rows
    return out


def large_page(controls: int, repeated: bool) -> str:
    """Half links and half buttons, in sections with a heading and a sentence."""
    sections = "".join(
        f"<section><h2>Item {i}</h2><p>Some words about this item, number {i}.</p>"
        f"<a href='#{i}'>{'Details' if repeated else f'Details of item {i}'}</a> "
        f"<button type='button'>{'Remove' if repeated else f'Remove item {i}'}</button></section>"
        for i in range(controls // 2)
    )
    return f"<!DOCTYPE html><title>Large page</title><main><h1>Items</h1>{sections}</main>"


def _milliseconds(work: Callable[[], object]) -> float:
    times = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        work()
        times.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(times), 1)


def large_pages() -> list[dict[str, object]]:
    rows = []
    with PlaywrightBrowser() as browser, tempfile.TemporaryDirectory() as folder:
        for repeated in (False, True):
            for controls in SIZES:
                page = pathlib.Path(folder) / f"{controls}-{repeated}.html"
                page.write_text(large_page(controls, repeated), encoding="utf-8")
                agent = Agent(browser)
                arrival = agent.open(str(page))
                tree = agent.tree
                assert tree is not None
                last = controls // 2 - 1
                wish = f"remove item {last}"
                rows.append(
                    {
                        "controls": controls,
                        "names": "repeated" if repeated else "distinct",
                        "items_in_tree": len(tree.nodes),
                        "read_ms": _milliseconds(browser.read),
                        "goal_answer_ms": _milliseconds(
                            lambda t=tree, w=wish: answer(t, relevant(t, w))
                        ),
                        "whole_turn_ms": _milliseconds(lambda a=agent: a.handle("where am i")),
                        "arrival_words": len(arrival.split()),
                        "full_summary_words": len(RuleSummariser().summarise(tree).split()),
                        "tree_characters_sent_to_a_model": len(tree_as_text(tree, private=True)),
                    }
                )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=pathlib.Path, default=ROOT / "results" / "limits-rules.json")
    args = parser.parse_args()
    report = about("scripts/measure_limits.py") | {
        "broken_pages": broken_pages(),
        "large_pages": {"repeats": REPEATS, "statistic": "median", "rows": large_pages()},
    }
    write(args.out, report)
    for name, r in report["broken_pages"].items():
        print(f"{name}: {r['completed']} of {r['tasks']} tasks")
    for row in report["large_pages"]["rows"]:
        print(row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
