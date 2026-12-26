"""The bookkeeping of the voice measurement. The speech models themselves run on a GPU."""

from __future__ import annotations

import pytest

from measure_voice import Voices, _spread, main, plain


class Tone:
    """One tenth of a second of sound per word, in two parts."""

    def audio(self, text):
        numpy = pytest.importorskip("numpy")
        words = len(text.split())
        yield numpy.zeros(2400 * words, dtype="float32")
        yield numpy.zeros(0, dtype="float32")


class Ears:
    def __init__(self, *heard: str) -> None:
        self.heard = list(heard)
        self.lengths: list[int] = []

    def transcribe(self, samples) -> str:
        self.lengths.append(len(samples))
        return self.heard.pop(0)


def test_words_become_seconds_and_misheard_words_are_kept() -> None:
    ears = Ears("Click send message.", "Click sand message.")
    voices = Voices(Tone(), ears)
    assert voices.seconds(["one two three", "", "four"]) == pytest.approx(0.4)
    assert voices.hear("click Send message") == "Click send message."
    assert voices.misheard == [], "capitals and full stops are not mistakes"
    voices.hear("click Send message")
    assert voices.misheard == [{"said": "click Send message", "heard": "Click sand message."}]
    assert ears.lengths == [4800, 4800], "0.3 seconds at the rate Whisper expects"
    assert voices.spoken_seconds == pytest.approx(0.6)
    assert len(voices.first_sound_ms) == 4 and len(voices.recognition_ms) == 2


def test_spread_and_plain() -> None:
    assert _spread([3.0, 1.0, 2.0]) == {"median": 2.0, "p95": 2.0, "count": 3}
    assert plain("Yes, please!") == "yes please"


def test_it_asks_for_a_gpu(capsys, monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["measure_voice.py", "--offline"])
    try:
        import torch

        if torch.cuda.is_available():
            pytest.skip("a GPU is present")
    except ImportError:
        pass
    assert main() == 2
