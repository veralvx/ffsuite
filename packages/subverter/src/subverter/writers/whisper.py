"""Whisper JSON: whisper-cli's (``-oj``, ``-ojf``: ``cli.cpp`` v1.8.4) and WhisperX's (3.8.5).

What a transcript does not say is left out, never made up: a model's sizes, a token's ``id`` and
``p``, a word's ``score``. A language not known is null.
"""

import json
from dataclasses import replace
from typing import Final

from subverter.readers.whisper import UNSPACED
from subverter.styled import styler
from subverter.transcript import Cue, Reading, Timing
from subverter.writers.parts import Form, Holds, Part, flat, stamp

__all__ = ["CLI", "CLI_FULL", "WHISPERX"]

type _Object = dict[str, object]


def _dumped(document: _Object) -> str:
    return json.dumps(document, ensure_ascii=False, indent="\t") + "\n"


def _words(reading: Reading) -> dict[str, list[Timing]]:
    """The words by their sentences, each as its text's players show it."""
    found: dict[str, list[Timing]] = {}
    styled = styler(reading)
    for word in reading.words:
        text = flat(styled(Cue(None, None, word.text)).runs)
        if text:
            found.setdefault(word.segment, []).append(replace(word, text=text))
    return found


def _cli(reading: Reading, parts: list[Part], *, full: bool) -> str:
    words = _words(reading)
    # a script written without spaces: its reader takes each token for a word
    space = "" if reading.language in UNSPACED else " "
    entries: list[_Object] = []
    for part in parts:
        entry = {**_times(part.start, part.end), "text": flat(part.styled.runs)}
        if full:
            entry["tokens"] = [
                {
                    "text": f"{space}{word.text}",
                    **(
                        {}
                        if word.start is None or word.end is None
                        else _times(word.start, word.end)
                    ),
                    "t_dtw": -1,  # not timed by DTW
                }
                for word in words.get(part.cue.segment, ())
            ]
        if part.speaker:
            entry["speaker"] = part.speaker
        entries.append(entry)
    model: _Object = {"model": {"type": reading.model}} if reading.model else {}
    result = {"language": reading.language or None}
    return _dumped({**model, "result": result, "transcription": entries})


def _times(start: int, end: int) -> _Object:
    return {
        "timestamps": {"from": stamp(start, ","), "to": stamp(end, ",")},
        "offsets": {"from": start, "to": end},
    }


def _whisperx(reading: Reading, parts: list[Part]) -> str:
    words = _words(reading)
    segments: list[_Object] = []
    for part in parts:
        segment: _Object = {
            "start": part.start / 1000,
            "end": part.end / 1000,
            "text": flat(part.styled.runs),
        }
        if reading.has_words:
            segment["words"] = [_word(word) for word in words.get(part.cue.segment, ())]
        if part.speaker:
            segment["speaker"] = part.speaker
        segments.append(segment)
    document: _Object = {"segments": segments, "language": reading.language or None}
    return _dumped(document)


def _word(word: Timing) -> _Object:
    """A word; one WhisperX could not align has no time (``alignment.py``)."""
    times = {"start": word.start, "end": word.end}
    return {"word": word.text, **{k: ms / 1000 for k, ms in times.items() if ms is not None}}


_HELD: Final = frozenset((Holds.TIMES, Holds.BREAKS, Holds.SPEAKERS, Holds.LANGUAGE))
CLI: Final = Form(
    "whisper-cli JSON",
    _HELD | {Holds.MODEL},
    lambda reading, parts: _cli(reading, parts, full=False),
)
CLI_FULL: Final = Form(
    "whisper-cli -ojf JSON",
    _HELD | {Holds.MODEL, Holds.WORDS},
    lambda reading, parts: _cli(reading, parts, full=True),
    words=True,
)
WHISPERX: Final = Form("WhisperX JSON", _HELD | {Holds.WORDS}, _whisperx)
