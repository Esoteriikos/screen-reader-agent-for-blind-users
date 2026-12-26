from __future__ import annotations

import importlib.util
from types import SimpleNamespace

import pytest

from sra.speech import BLOCK, RATE_IN, RATE_OUT, Endpointer, TextVoice, confident_text


def cuda() -> bool:
    if importlib.util.find_spec("torch") is None:
        return False
    import torch

    return torch.cuda.is_available()


def blocks_until_stop(end: Endpointer, levels: list[float]) -> int | None:
    return next((i for i, level in enumerate(levels, 1) if end.feed(level)), None)


def seconds(s: float) -> int:
    return round(s / BLOCK)


def test_recording_stops_after_the_pause_not_during_it() -> None:
    talk = [0.001] * seconds(0.3) + [0.1] * seconds(1) + [0.001] * seconds(0.4)
    levels = talk + [0.1] * seconds(1) + [0.001] * seconds(2)
    stop = blocks_until_stop(Endpointer(), levels)
    assert stop is not None
    assert stop == pytest.approx(len(talk) + seconds(1) + seconds(0.8), abs=1)


def test_silence_is_not_speech() -> None:
    end = Endpointer(longest=2)
    assert blocks_until_stop(end, [0.001] * seconds(3)) == seconds(2)
    assert not end.speaking


def test_steady_noise_is_not_speech() -> None:
    end = Endpointer(longest=2)
    blocks_until_stop(end, [0.05] * seconds(3))
    assert not end.speaking


def segment(text: str, no_speech: float = 0.01, logprob: float = -0.2) -> SimpleNamespace:
    return SimpleNamespace(text=text, no_speech_prob=no_speech, avg_logprob=logprob)


def test_doubtful_yes_is_discarded() -> None:
    assert confident_text([segment(" Yes.")]) == "Yes."
    assert confident_text([segment(" Yes.", no_speech=0.9)]) == ""
    assert confident_text([segment(" Yes.", logprob=-1.4)]) == ""


def test_text_voice_reads_its_lines_then_ends(capsys) -> None:
    voice = TextVoice(iter(["yes"]))
    voice.say("Hello")
    assert [voice.listen(), voice.listen()] == ["yes", None]
    assert capsys.readouterr().out == "Agent: Hello\nYou: yes\n"


@pytest.mark.gpu
@pytest.mark.skipif(not cuda(), reason="needs CUDA")
@pytest.mark.parametrize("words", ["Click send message.", "Yes.", "No, stop."])
def test_spoken_words_are_heard_again(words) -> None:
    import numpy

    from sra.speech import KokoroSpeaker, WhisperListener

    audio = numpy.concatenate(list(KokoroSpeaker().audio(words)))
    length = int(len(audio) * RATE_IN / RATE_OUT)
    samples = numpy.interp(
        numpy.linspace(0, len(audio) - 1, length), numpy.arange(len(audio)), audio
    ).astype("float32")
    heard = WhisperListener().transcribe(samples)
    assert heard.lower().strip(" .") == words.lower().strip(" .")
