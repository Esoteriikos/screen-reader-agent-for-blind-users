"""Voices: how the agent speaks and listens.

``TextVoice`` reads and writes lines. ``SpeechVoice`` speaks with Kokoro and
listens with faster-whisper, both on CUDA. Install it with the ``speech`` extra.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

RATE_IN = 16_000  # what Whisper expects
RATE_OUT = 24_000  # what Kokoro produces
BLOCK = 0.05  # seconds of audio per loudness reading


class SpeechError(RuntimeError):
    """Speech cannot start on this machine."""


class Voice(Protocol):
    def say(self, text: str) -> None: ...
    def listen(self) -> str | None: ...


@dataclass
class TextVoice:
    """Prints what the agent says and reads what the user says, from ``source`` if given."""

    source: Iterator[str] | None = None

    def say(self, text: str) -> None:
        print(f"Agent: {text}", flush=True)

    def listen(self) -> str | None:
        if self.source is None:
            try:
                return input("You: ")
            except EOFError:
                return None
        line = next(self.source, None)
        if line is not None:
            print(f"You: {line}", flush=True)
        return line


@dataclass
class Endpointer:
    """Decides when the user has finished speaking, from one loudness value per block.

    The first blocks set the room's noise level. Speech is anything well above
    it, and the utterance ends after ``quiet`` seconds back at that level.
    """

    quiet: float = 0.8
    longest: float = 20.0
    calibrate: float = 0.25
    ratio: float = 3.0
    floor: float = 0.005
    _levels: list[float] = field(default_factory=list)
    _noise: float = 0.0
    _silent: float = 0.0
    speaking: bool = False

    def feed(self, level: float) -> bool:
        """True when recording should stop."""
        self._levels.append(level)
        elapsed = len(self._levels) * BLOCK
        if elapsed <= self.calibrate:
            self._noise = sum(self._levels) / len(self._levels)
            return False
        if level > max(self.floor, self._noise * self.ratio):
            self.speaking, self._silent = True, 0.0
        else:
            self._silent += BLOCK
        return elapsed >= self.longest or (self.speaking and self._silent >= self.quiet)


def confident_text(segments: Iterable[Any]) -> str:
    """The transcript, or nothing when Whisper is guessing.

    Whisper can produce words from silence. A guessed "yes" would confirm an
    action, so one doubtful segment discards the whole utterance.
    """
    kept = []
    for s in segments:
        if s.no_speech_prob > 0.5 or s.avg_logprob < -0.8:
            return ""
        kept.append(s.text.strip())
    return " ".join(kept).strip()


class KokoroSpeaker:
    def __init__(self, voice: str = "af_heart", speed: float = 1.2) -> None:
        from kokoro import KPipeline

        self.voice, self.speed = voice, speed
        self._pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M", device="cuda")

    def audio(self, text: str) -> Iterator[Any]:
        for part in self._pipeline(text, voice=self.voice, speed=self.speed):
            if part.audio is not None:
                yield part.audio.cpu().numpy()

    def say(self, text: str) -> None:
        import sounddevice

        for samples in self.audio(text):
            sounddevice.play(samples, RATE_OUT)
            sounddevice.wait()


class WhisperListener:
    def __init__(self, model: str = "distil-large-v3") -> None:
        from faster_whisper import WhisperModel

        self._model = WhisperModel(model, device="cuda", compute_type="float16")

    def transcribe(self, samples: Any) -> str:
        segments, _ = self._model.transcribe(
            samples, language="en", beam_size=5, condition_on_previous_text=False
        )
        return confident_text(segments)

    def listen(self) -> str:
        import numpy
        import sounddevice

        end, blocks = Endpointer(), []
        size = int(RATE_IN * BLOCK)
        with sounddevice.InputStream(RATE_IN, size, channels=1, dtype="float32") as stream:
            while True:
                block = stream.read(size)[0][:, 0].copy()
                blocks.append(block)
                if end.feed(float(numpy.sqrt(numpy.mean(block**2)))):
                    break
        return self.transcribe(numpy.concatenate(blocks)) if end.speaking else ""


class SpeechVoice:
    """Speaks and listens, and prints both sides for anyone following on screen."""

    def __init__(self) -> None:
        try:
            import torch
        except ImportError as exc:
            raise SpeechError("Install the speech extra to use --voice speech.") from exc
        if not torch.cuda.is_available():
            raise SpeechError("--voice speech needs a CUDA GPU. Use --voice text here.")
        self._speaker, self._listener = KokoroSpeaker(), WhisperListener()

    def say(self, text: str) -> None:
        print(f"Agent: {text}", flush=True)
        self._speaker.say(text)

    def listen(self) -> str:
        heard = self._listener.listen()
        print(f"You: {heard}", flush=True)
        return heard


def make_voice(kind: str, lines: Iterator[str] | None = None) -> Voice:
    return SpeechVoice() if kind == "speech" else TextVoice(lines)
