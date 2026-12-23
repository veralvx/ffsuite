"""The words a cue's text times itself: WebVTT's timestamps, ASS's karaoke, Enhanced LRC's stamps.

Each format's reader gives its cues' marks (``Marks``); a mark's time runs to the next's, the last's
to the cue's end, as ffmpeg (``webvttdec.c``), libass and Navidrome have it. A mark before blanks
alone, or before nothing, times no word: it ends the one before.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Final, cast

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
    is_marked = False
    for k, cue in enumerate(reading.cues):
        cue = replace(cue, segment=str(k))  # noqa: PLW2901 -- the cue, its words' sentence
        cues.append(cue)
        if cue.start is None or cue.end is None:
            continue
        found = _taken(marks(cue), cue.start, cue.end)
        is_marked |= len(found) > 1
        words += _words(cue, found)
    if not is_marked:
        return reading
    return replace(reading, has_words=True, cues=tuple(cues), words=tuple(words))


def _taken(marks: Marks, start: int, end: int) -> list[tuple[int, str]]:
    """The marks inside the cue and in order, as ffmpeg takes them: another's text is the last's."""
    last = start
    found: list[tuple[int, list[str]]] = [(start, [])]
    for at, text in marks:
        if at is not None and last <= at <= end:
            found.append((at, []))
            last = at
        found[-1][1].append(text)
    return [(at, "".join(texts)) for at, texts in found]


def _words(cue: Cue, marks: list[tuple[int, str]]) -> list[Timing]:
    """The marks' words: a mark's alone has its times; of several, the first its start alone."""
    words: list[Timing] = []
    ends = [*(at for at, _ in marks[1:]), cue.end]
    for (at, text), end in zip(marks, ends, strict=True):
        said = cast("list[str]", _WORD.findall(text))
        if len(said) == 1:
            words.append(Timing(cue.segment, at, end, said[0]))
        elif said and len(marks) > 1:
            words.append(Timing(cue.segment, at, None, said[0]))
            words += [Timing(cue.segment, None, None, word) for word in said[1:]]
    return words
