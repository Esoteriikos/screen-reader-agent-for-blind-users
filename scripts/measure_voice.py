"""How long the 20 tasks take to listen to, and whether they can be done by speaking.

Needs a CUDA GPU and the ``speech`` extra. Everything the agent says is spoken
by Kokoro, and so are the two read-outs of the same pages, in the same voice at
the same speed, so the word counts become seconds. Every instruction is also
spoken by Kokoro and heard by faster-whisper, and the agent gets what was
heard. That voice is clear and synthetic, so a person will be misheard more.

    uv run python scripts/measure_voice.py --offline
    uv run python scripts/measure_voice.py
"""

from __future__ import annotations

import argparse
import pathlib
import statistics
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from compare_with_readout import AGENTS, readout
from report import ROOT, about, write
from sra.agent import Options
from sra.browser import Browser, PlaywrightBrowser
from sra.model import ModelSummariser
from sra.speech import RATE_IN, RATE_OUT, KokoroSpeaker, WhisperListener
from sra.summarise import RuleSummariser, Summariser
from sra.tasks import Task, load_tasks, run_task


class Speaker(Protocol):
    def audio(self, text: str) -> Iterator[Any]: ...


class Listener(Protocol):
    def transcribe(self, samples: Any) -> str: ...


def resample(audio: Any) -> Any:
    """From the rate Kokoro produces to the rate Whisper expects."""
    import numpy

    length = int(len(audio) * RATE_IN / RATE_OUT)
    places = numpy.linspace(0, len(audio) - 1, length)
    return numpy.interp(places, numpy.arange(len(audio)), audio).astype("float32")


def plain(text: str) -> str:
    kept = "".join(c for c in text.lower() if c.isalnum() or c.isspace())
    return " ".join(kept.split())


@dataclass
class Voices:
    speaker: Speaker
    listener: Listener
    first_sound_ms: list[float] = field(default_factory=list)
    recognition_ms: list[float] = field(default_factory=list)
    misheard: list[dict[str, str]] = field(default_factory=list)
    spoken_seconds: float = 0.0  # by the user

    def speak(self, text: str) -> list[Any]:
        start = time.perf_counter()
        parts = []
        for samples in self.speaker.audio(text):
            if not parts:
                self.first_sound_ms.append((time.perf_counter() - start) * 1000)
            parts.append(samples)
        return parts

    def seconds(self, texts: list[str]) -> float:
        return sum(len(p) for t in texts if t for p in self.speak(t)) / RATE_OUT

    def hear(self, words: str) -> str:
        """What the agent hears when the user says these words."""
        import numpy

        samples = resample(numpy.concatenate(self.speak(words)))
        self.spoken_seconds += len(samples) / RATE_IN
        start = time.perf_counter()
        heard = self.listener.transcribe(samples)
        self.recognition_ms.append((time.perf_counter() - start) * 1000)
        if plain(heard) != plain(words):
            self.misheard.append({"said": words, "heard": heard})
        return heard


def _spread(times: list[float]) -> dict[str, float]:
    ordered = sorted(times)
    return {
        "median": round(statistics.median(ordered), 1),
        "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 1),
        "count": len(ordered),
    }


def measure(
    tasks: list[Task],
    pages: pathlib.Path,
    browser: Browser,
    summariser: Summariser,
    voices: Voices,
) -> dict[str, Any]:
    rows = []
    before, _ = AGENTS["agent_full_summary"]
    for task in tasks:
        typed = run_task(task, pages, browser, summariser, options=Options())
        acts = run_task(task, pages, browser, RuleSummariser(), options=before)
        spoken = run_task(task, pages, browser, summariser, options=Options(), hear=voices.hear)
        rows.append(
            {
                "task": task.id,
                "listening_seconds": {
                    "readout": round(voices.seconds(readout(acts, by_kind=False).heard), 2),
                    "quick_keys": round(voices.seconds(readout(acts, by_kind=True).heard), 2),
                    "agent": round(voices.seconds(typed.said), 2),
                },
                "completed_by_speaking": spoken.ok,
                "failures": spoken.failures,
            }
        )
    methods = ("readout", "quick_keys", "agent")
    return {
        "totals": {
            "tasks": len(rows),
            "listening_seconds": {
                m: round(sum(r["listening_seconds"][m] for r in rows), 1) for m in methods
            },
            "completed_by_speaking": sum(r["completed_by_speaking"] for r in rows),
            "user_speaking_seconds": round(voices.spoken_seconds, 1),
            "instructions": len(voices.recognition_ms),
            "instructions_misheard": len(voices.misheard),
            "first_sound_ms": _spread(voices.first_sound_ms),
            "recognition_ms": _spread(voices.recognition_ms),
        },
        "misheard": voices.misheard,
        "tasks": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rule-based summaries")
    parser.add_argument("--out", type=pathlib.Path, help="default: results/voice-<summaries>.json")
    args = parser.parse_args()
    try:
        import torch
    except ImportError:
        print("Install the speech extra first: uv sync --extra speech", file=sys.stderr)
        return 2
    if not torch.cuda.is_available():
        print("This measures the speech models on a CUDA GPU, and none was found.", file=sys.stderr)
        return 2
    summariser = RuleSummariser() if args.offline else ModelSummariser()
    label = "rules" if args.offline else "model"
    voices = Voices(KokoroSpeaker(), WhisperListener())
    voices.seconds(["Warming up."])
    voices.hear("Yes.")
    voices = Voices(voices.speaker, voices.listener)  # the first run loads kernels, so drop it
    with PlaywrightBrowser() as browser:
        measured = measure(
            load_tasks(ROOT / "fixtures" / "tasks.json"),
            ROOT / "fixtures" / "pages",
            browser,
            summariser,
            voices,
        )
    report = about("scripts/measure_voice.py" + (" --offline" if args.offline else "")) | {
        "gpu": torch.cuda.get_device_name(0),
        "speech": {"out": "hexgrad/Kokoro-82M, af_heart, speed 1.2", "in": "distil-large-v3"},
        "model": None if args.offline else summariser.model,
        **measured,
    }
    write(args.out or ROOT / "results" / f"voice-{label}.json", report)
    print(report["totals"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
