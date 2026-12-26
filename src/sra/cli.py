"""Command line entry point."""

from __future__ import annotations

import argparse
import contextlib
import pathlib
import sys

from sra import __version__
from sra.agent import Agent
from sra.browser import BrowserError, PlaywrightBrowser
from sra.model import ModelSummariser
from sra.speech import SpeechError, make_voice
from sra.summarise import RuleSummariser, Summariser, SummaryError
from sra.tasks import load_tasks, run_task

UI_PORT = 8765
QUIT = {"quit", "exit", "goodbye"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sra",
        description="Hear a short summary of a web page, then act on it one confirmed step at a "
        "time.",
    )
    parser.add_argument("--version", action="version", version=f"sra {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    offline = argparse.ArgumentParser(add_help=False)
    offline.add_argument(
        "--offline",
        action="store_true",
        help="rule-based summaries, with no model endpoint",
    )

    page = commands.add_parser("open", parents=[offline], help="open a page and talk to it")
    page.add_argument("page", help="a URL or the path of an HTML file")
    page.add_argument("--voice", choices=["text", "speech"], default="text")
    page.add_argument("--show", action="store_true", help="show the browser window")
    page.add_argument(
        "--say", action="append", metavar="WORDS", help="say this instead of asking; repeatable"
    )

    read = commands.add_parser("read", help="read out the whole accessibility tree")
    read.add_argument("page", help="a URL or the path of an HTML file")

    tasks = commands.add_parser("tasks", parents=[offline], help="run the task set")
    tasks.add_argument("--file", type=pathlib.Path, default=pathlib.Path("fixtures/tasks.json"))
    tasks.add_argument("--only", metavar="ID", help="run one task and print the conversation")

    ui = commands.add_parser("ui", parents=[offline], help="watch and try the agent on a web page")
    ui.add_argument("--port", type=int, help="8765, or any free port if that is taken")
    ui.add_argument("--fixtures", type=pathlib.Path, default=pathlib.Path("fixtures"))
    return parser


def _summariser(offline: bool) -> Summariser:
    return RuleSummariser() if offline else ModelSummariser()


def _open(args: argparse.Namespace) -> int:
    summariser = _summariser(args.offline)
    voice = make_voice(args.voice, iter(args.say) if args.say else None)
    with PlaywrightBrowser(headless=not args.show) as browser:
        agent = Agent(browser, summariser)
        voice.say(agent.open(args.page))
        while (heard := voice.listen()) is not None:
            if heard.lower().strip(" .!") in QUIT:
                break
            voice.say(agent.handle(heard))
    return 0


def _read(args: argparse.Namespace) -> int:
    with PlaywrightBrowser() as browser:
        browser.goto(args.page)
        for node in browser.read().nodes:
            print(node.spoken())
    return 0


def _tasks(args: argparse.Namespace) -> int:
    tasks = [t for t in load_tasks(args.file) if args.only in (None, t.id)]
    if not tasks:
        print(f"No task is called {args.only!r}.", file=sys.stderr)
        return 2
    summariser = _summariser(args.offline)
    done = 0
    with PlaywrightBrowser() as browser:
        for task in tasks:
            log = print if args.only else None
            result = run_task(task, args.file.parent / "pages", browser, summariser, log)
            done += result.ok
            detail = f"{result.inputs} inputs, {result.words} words heard"
            print(f"{'done  ' if result.ok else 'FAILED'} {task.id}: {detail}")
            for failure in result.failures:
                print(f"       {failure}")
    print(f"{done} of {len(tasks)} tasks completed")
    return 0 if done == len(tasks) else 1


def _ui(args: argparse.Namespace) -> int:
    from sra.ui.server import Server
    from sra.ui.session import Session

    if not (args.fixtures / "tasks.json").is_file():
        print(f"sra: there are no fixture pages in {args.fixtures}", file=sys.stderr)
        return 2
    summariser = _summariser(args.offline)
    answers = "rules" if args.offline else f"the model {summariser.model}"
    ports = [UI_PORT, 0] if args.port is None else [args.port]
    for port in ports:
        try:
            server = Server(Session(args.fixtures, summariser, answers), port)
            break
        except OSError as exc:
            if port == ports[-1]:
                print(f"sra: cannot listen on port {port}: {exc.strerror}", file=sys.stderr)
                return 2
    print(f"Open {server.address} in a browser. Press Ctrl+C to stop.", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()
    server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return {"open": _open, "read": _read, "tasks": _tasks, "ui": _ui}[args.command](args)
    except (BrowserError, SummaryError, SpeechError) as exc:
        print(f"sra: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
