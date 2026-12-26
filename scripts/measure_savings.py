"""What each way of saying less saves, on the same 20 tasks.

Runs the task set with every change off, with each one alone, with all but
one, and with all of them. The goal is said in the task's own wording, and
again in the second wording that was written before the goal matcher.

It also measures two things the 20 tasks do not exercise: keeping up with a
page that updates by itself, and pages where many controls share a name.

    uv run python scripts/measure_savings.py
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields, replace

from report import ROOT, about, write
from sra.agent import Agent, Options
from sra.browser import PlaywrightBrowser
from sra.summarise import RuleSummariser
from sra.tasks import load_tasks, run_task

PAGES = ROOT / "fixtures" / "pages"
SWITCHES = [f.name for f in fields(Options)]
ALL = Options()
NONE = Options(**dict.fromkeys(SWITCHES, False))
STEPS = 10  # events on the departures board
ANNOUNCED = ("expected at 09:14", "leaves from platform 11", "is cancelled", "expected at 09:25")


def variants() -> dict[str, tuple[Options, bool]]:
    """Name of each run, with its options and whether the second wording is used."""
    out = {"none": (NONE, False)}
    out |= {f"only {s}": (replace(NONE, **{s: True}), False) for s in SWITCHES}
    out |= {f"all but {s}": (replace(ALL, **{s: False}), False) for s in SWITCHES}
    out["all"] = (ALL, False)
    out["only goal_first, other words"] = (replace(NONE, goal_first=True), True)
    out["all, other words"] = (ALL, True)
    return out


def run(name: str) -> tuple[str, dict[str, object]]:
    options, other_words = variants()[name]
    rows = []
    with PlaywrightBrowser() as browser:
        for task in load_tasks(ROOT / "fixtures" / "tasks.json"):
            r = run_task(
                task, PAGES, browser, RuleSummariser(), options=options, other_words=other_words
            )
            rows.append(
                {
                    "task": task.id,
                    "completed": r.ok,
                    "failures": r.failures,
                    "words": r.words,
                    "arrival_words": r.summary_words,
                    "inputs": r.inputs,
                    "controls_needed": len(r.acts),
                    "controls_not_offered": r.not_offered,
                }
            )
    return name, {
        "completed": sum(r["completed"] for r in rows),
        "words": sum(r["words"] for r in rows),
        "arrival_words": sum(r["arrival_words"] for r in rows),
        "inputs": sum(r["inputs"] for r in rows),
        "controls_needed": sum(r["controls_needed"] for r in rows),
        "controls_not_offered": sum(len(r["controls_not_offered"]) for r in rows),
        "tasks": rows,
    }


def live_page() -> dict[str, object]:
    """Keep up with the departures board, asking once after each event."""
    out = {}
    ways = {"full summary each time": (NONE, "read page"), "changes only": (ALL, "")}
    with PlaywrightBrowser() as browser:
        for name, (options, words) in ways.items():
            agent = Agent(browser, options=options)
            agent.open(str(PAGES / "departures.html"))
            heard = []
            for _ in range(STEPS):
                browser._page.evaluate("step()")
                heard.append(agent.handle(words))
            text = " ".join(heard)
            out[name] = {
                "events": STEPS,
                "words": len(text.split()),
                "announcements_heard": sum(a in text for a in ANNOUNCED),
                "announcements_made": len(ANNOUNCED),
                "times_each_was_heard": [text.count(a) for a in ANNOUNCED],
            }
    return out


def repeated_controls() -> dict[str, object]:
    out = {}
    tasks = load_tasks(ROOT / "fixtures" / "repeated-tasks.json")
    with PlaywrightBrowser() as browser:
        for name, options in {"without places": replace(ALL, by_place=False), "all": ALL}.items():
            done = [run_task(t, PAGES, browser, RuleSummariser(), options=options) for t in tasks]
            out[name] = {
                "tasks": len(tasks),
                "completed": sum(r.ok for r in done),
                "words": sum(r.words for r in done),
                "inputs": sum(r.inputs for r in done),
                "failures": [f for r in done for f in r.failures],
            }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--out", type=pathlib.Path, default=ROOT / "results" / "savings-rules.json")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.jobs) as pool:
        live, repeated = pool.submit(live_page), pool.submit(repeated_controls)
        runs = dict(pool.map(run, variants()))
        report = about("scripts/measure_savings.py") | {
            "runs": runs,
            "live_page": live.result(),
            "repeated_controls": repeated.result(),
        }
    write(args.out, report)
    for name, r in runs.items():
        print(f"{name:32} {r['words']:5} words {r['inputs']:4} inputs {r['completed']:3} completed")
    print(json.dumps({k: report[k] for k in ("live_page", "repeated_controls")}, indent=2))
    return 0 if all(r["completed"] == len(r["tasks"]) for r in runs.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
