"""Voices: how the agent speaks and listens.

``TextVoice`` is the default and the only one tests use. The audio voices are
optional: text-to-speech through Piper or the operating system's voice, and
speech-to-text through faster-whisper's tiny model on the CPU. Install with
``pip install screen-reader-agent[speech]``.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Protocol


class Voice(Protocol):
    def say(self, text: str) -> None: ...
    def listen(self) -> str | None: ...


@dataclass
class TextVoice:
    """Prints what the agent says; reads what the user says from a source of lines."""

    source: Iterator[str] | None = None
    out: Callable[[str], None] = field(default=lambda s: print(s, flush=True))
    echo_input: bool = True

    def say(self, text: str) -> None:
        self.out(f"Agent: {text}")

    def listen(self) -> str | None:
        if self.source is not None:
            try:
                line = next(self.source)
            except StopIteration:
                return None
            if self.echo_input:
                self.out(f"You: {line}")
            return line
        try:
            return input("You: ")
        except EOFError:
            return None


class SystemSpeaker:
    """Text-to-speech with whatever the operating system offers, or pyttsx3 if installed."""

    def __init__(self) -> None:
        self._engine = None
        try:
            import pyttsx3  # type: ignore[import-not-found]

            self._engine = pyttsx3.init()
        except Exception:  # noqa: BLE001 - fall back to a shell voice
            self._engine = None

    def say(self, text: str) -> None:
        if self._engine is not None:
            self._engine.say(text)
            self._engine.runAndWait()
            return
        system = platform.system()
        if system == "Windows":
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak("
                + _ps_quote(text)
                + ")"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", script], check=False)
        elif system == "Darwin" and shutil.which("say"):
            subprocess.run(["say", text], check=False)
        elif shutil.which("espeak-ng") or shutil.which("espeak"):
            subprocess.run([shutil.which("espeak-ng") or "espeak", text], check=False)
        else:
            print(f"Agent: {text}", flush=True)


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


class PiperSpeaker:
    """Text-to-speech with Piper. Needs the ``piper`` binary and a voice model on disk."""

    def __init__(self, model: str | None = None, binary: str | None = None) -> None:
        self.binary = binary or shutil.which("piper") or os.environ.get("PIPER_BIN", "piper")
        self.model = model or os.environ.get("PIPER_MODEL", "")
        if not self.model:
            raise RuntimeError("Set PIPER_MODEL to a .onnx voice file to use Piper.")

    def say(self, text: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "out.wav")
            subprocess.run(
                [self.binary, "--model", self.model, "--output_file", wav],
                input=text.encode(),
                check=True,
            )
            _play_wav(wav)


def _play_wav(path: str) -> None:
    if platform.system() == "Windows":
        import winsound

        winsound.PlaySound(path, winsound.SND_FILENAME)
        return
    try:
        import sounddevice as sd  # type: ignore[import-not-found]
        import soundfile as sf  # type: ignore[import-not-found]

        data, rate = sf.read(path)
        sd.play(data, rate)
        sd.wait()
    except Exception:  # noqa: BLE001
        for player in ("aplay", "afplay", "paplay"):
            if shutil.which(player):
                subprocess.run([player, path], check=False)
                return


class WhisperListener:
    """Speech-to-text: record from the microphone, transcribe with faster-whisper tiny on CPU."""

    def __init__(self, model_size: str = "tiny", seconds: float = 6.0, rate: int = 16000) -> None:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        self._model = WhisperModel(model_size, device="cpu", compute_type="int8")
        self.seconds = seconds
        self.rate = rate

    def listen(self) -> str | None:
        import numpy as np  # type: ignore[import-not-found]
        import sounddevice as sd  # type: ignore[import-not-found]

        print("(listening)", file=sys.stderr, flush=True)
        audio = sd.rec(
            int(self.seconds * self.rate), samplerate=self.rate, channels=1, dtype="float32"
        )
        sd.wait()
        segments, _ = self._model.transcribe(np.squeeze(audio), language="en", beam_size=1)
        text = " ".join(s.text.strip() for s in segments).strip()
        return text or None


@dataclass
class AudioVoice:
    """Speak out loud and listen through the microphone. Falls back to typing if there is no mic."""

    speaker: SystemSpeaker | PiperSpeaker
    listener: WhisperListener | None
    echo: bool = True

    def say(self, text: str) -> None:
        if self.echo:
            print(f"Agent: {text}", flush=True)
        self.speaker.say(text)

    def listen(self) -> str | None:
        if self.listener is None:
            try:
                return input("You: ")
            except EOFError:
                return None
        heard = self.listener.listen()
        if heard and self.echo:
            print(f"You: {heard}", flush=True)
        return heard


def make_voice(kind: str, lines: Iterator[str] | None = None) -> Voice:
    if kind == "text":
        return TextVoice(source=lines)
    if kind == "audio":
        speaker: SystemSpeaker | PiperSpeaker
        try:
            speaker = PiperSpeaker()
        except RuntimeError:
            speaker = SystemSpeaker()
        listener: WhisperListener | None
        try:
            listener = WhisperListener()
        except Exception as exc:  # noqa: BLE001 - audio is optional
            print(f"(speech-to-text unavailable, type instead: {exc})", file=sys.stderr)
            listener = None
        return AudioVoice(speaker, listener)
    raise ValueError(f"unknown voice {kind!r}; use text or audio")
