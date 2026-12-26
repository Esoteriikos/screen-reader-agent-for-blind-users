"""What every results file records about the run that produced it."""

from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
from importlib.metadata import version
from typing import Any

from sra.browser import PlaywrightBrowser

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def _commit() -> str:
    """The commit measured. Results written by an earlier script do not count as a change."""
    changed = _git("status", "--porcelain", "--", ".", ":!results")
    return _git("rev-parse", "HEAD") + ("-dirty" if changed else "")


def about(command: str) -> dict[str, Any]:
    with PlaywrightBrowser() as browser:
        chromium = browser.version()
    return {
        "command": f"uv run python {command}",
        "commit": _commit(),
        "source": "fixtures: tasks, pages and instructions written by the author",
        "machine": {"processors": os.cpu_count(), "architecture": platform.machine()},
        "software": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "playwright": version("playwright"),
            "chromium": chromium,
        },
    }


def write(path: pathlib.Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"written to {path}")
