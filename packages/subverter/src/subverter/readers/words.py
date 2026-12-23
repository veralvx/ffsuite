"""The words a cue's text times itself: WebVTT's timestamps, ASS's karaoke, Enhanced LRC's stamps.

Each format's reader gives its cues' marks (``Marks``); a mark's time runs to the next's, the last's
to the cue's end, as ffmpeg (``webvttdec.c``) and Navidrome have it. A mark before blanks
alone, or before nothing, times no word: it ends the one before.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Final, cast

from subverter._errors import shown
from subverter.transcript import Cue, Reading, Timing

__all__ = ["Marks", "worded"]

# a cue's text in pieces, its markup its own: a mark's time, whole ms, and what follows it; None, no
# mark, or one of no time: the last's text goes on
type Marks = Iterable[tuple[int | None, str]]

_WORD: Final = re.compile(r"[^ \t\n\f\r]+")


def worded(reading: Reading, marks: Callable[[Cue], Marks]) -> Reading:
    """``reading``, its words read from its cues' marks; as it was where no cue has one.

    A cue of no mark beside marked ones: its word, if it is one, has the cue's times; of several,
    none is timed, and none is a word of it.
    """
    cues: list[Cue] = []
    words: list[Timing] = []
    lost: list[str] = []
    is_marked = False
    for k, cue in enumerate(reading.cues):
        cue = replace(cue, segment=str(k))  # noqa: PLW2901 -- the cue, its words' sentence
        cues.append(cue)
        start, end = cast("tuple[int, int]", (cue.start, cue.end))  # these formats' cues have both
        found, dropped = _taken(marks(cue), start, end)
        lost += [cue.text] * dropped
        is_marked |= len(found) > 1
        words += _words(cue.segment, found, end)
    notes = reading.notes
    if lost:
        what = "words' times ignored, outside their cue or earlier than the one before"
        notes += (f"{len(lost)} {what}: the first, in {shown(lost[0])}",)
    if not is_marked:
        return replace(reading, notes=notes)
    return replace(
        reading, has_words=True, is_marked=True, cues=tuple(cues), words=tuple(words), notes=notes
    )


def _taken(marks: Marks, start: int, end: int) -> tuple[list[tuple[int, str]], int]:
    """The marks inside the cue and in order, as ffmpeg takes them, and how many others time a word.

    Such a one's text is the last's.
    """
    last = start
    found: list[tuple[int, list[str]]] = [(start, [])]
    dropped = 0
    is_out = False
    for at, text in marks:
        if at is not None:
            is_out = not last <= at <= end
            if not is_out:
                found.append((at, []))
                last = at
        if is_out and _WORD.search(text):
            dropped += 1
            is_out = False
        found[-1][1].append(text)
    return [(at, "".join(texts)) for at, texts in found], dropped


def _words(segment: str, marks: list[tuple[int, str]], last: int) -> list[Timing]:
    """The marks' words: of a mark's several, the first has its start alone, the last its end."""
    words: list[Timing] = []
    ends = [*(at for at, _ in marks[1:]), last]
    for (at, text), end in zip(marks, ends, strict=True):
        said = cast("list[str]", _WORD.findall(text))
        if len(said) == 1:
            words.append(Timing(segment, at, end, said[0]))
        elif said and len(marks) > 1:
            words.append(Timing(segment, at, None, said[0]))
            words += [Timing(segment, None, None, word) for word in said[1:-1]]
            words.append(Timing(segment, None, end, said[-1]))
    return words
