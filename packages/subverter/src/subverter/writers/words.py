"""A cue's words where its text holds them: what the writers by word are given.

A word is found in its cue's text, so that by word a text says what it says by chunk. One whose time
a format cannot say (none; not after the word before's; at its cue's end or past it) is joined to
the word before, as is text no word holds. A word begun before its cue begins with it.
"""

from collections.abc import Iterable, Iterator
from dataclasses import replace
from itertools import pairwise
from typing import Final, NamedTuple

from subverter.styled import Run, styler
from subverter.transcript import Cue, Reading, Timing
from subverter.writers.parts import Part, flat, noted, placed

__all__ = ["Span", "Timed", "Unit", "by_sentence", "losses", "split", "timed", "units"]

_NEAR: Final = 100  # how far past the last word one is sought: a line of a page or so


class Span(NamedTuple):
    """A word of a time: its characters in its cue's text, its start and end."""

    at: int
    to: int
    start: int
    end: int


class Timed(NamedTuple):
    """A part, and its words of a time, each start past the last; the texts of those of none."""

    part: Part
    spans: list[Span]
    late: list[str]  # whose times are left out
    cut: list[str]  # whose ends are


class Unit(NamedTuple):
    """A word as a text's marks time one: to the next, but for the blanks after it (``gap``)."""

    runs: tuple[Run, ...]
    gap: tuple[Run, ...]
    start: int
    end: int
    after: int  # the next's start; its cue's end


def by_sentence(reading: Reading) -> dict[str, list[Timing]]:
    """The words by their sentences, each as its text's players show it."""
    found: dict[str, list[Timing]] = {}
    styled = styler(reading)
    for word in reading.words:
        text = flat(styled(Cue(None, None, word.text)).runs)
        if text:
            start, end = placed(word) or (None, None)
            found.setdefault(word.segment, []).append(
                replace(word, start=start, end=end, text=text)
            )
    return found


def timed(reading: Reading, parts: Iterable[Part], step: int = 1) -> list[Timed]:
    """Each part's words, their times and its own whole ``step``s of ms, half up."""
    words = by_sentence(reading)
    return [_timed(part, words.get(part.cue.segment, []), step) for part in parts]


def _timed(part: Part, words: list[Timing], step: int) -> Timed:
    def whole(ms: int) -> int:
        return (ms + step // 2) // step * step

    part = part._replace(start=whole(part.start), end=whole(part.end))
    found: list[tuple[int, int, int, Timing]] = []
    late: list[str] = []
    at, last = 0, -1
    text = _unnamed(part)
    for word in words:
        here = _sought(text, word.text, at)
        if here is not None:
            at = here + len(word.text)
        start = None if word.start is None else whole(word.start)
        if start is not None and start < part.start:
            is_over = word.end is not None and whole(word.end) <= part.start
            start = None if is_over else part.start
        if here is not None and start is not None and last < start < part.end:
            found.append((here, at, start, word))
            last = start
        elif found and here is not None and word.start is None and found[-1][3].end is None:
            found[-1] = (*found[-1][:3], replace(found[-1][3], end=word.end))  # of its unit
        elif word.start is not None or word.end is not None:
            late.append(word.text)
    spans: list[Span] = []
    cut: list[str] = []
    limits = pairwise([*(start for _, _, start, _ in found), part.end])
    for (here, to, _, word), (start, limit) in zip(found, limits, strict=True):
        end = limit if word.end is None else whole(word.end)
        if not start < end <= limit:
            cut.append(word.text)
            end = limit
        spans.append(Span(here, to, start, end))
    return Timed(part, spans, late, cut)


def _unnamed(part: Part) -> str:
    """A part's text, the speakers named in it no word's: as long, each character a NUL."""
    pieces: list[str] = []
    at = 0
    for here, to in part.said:
        pieces += [part.text[at:here], "\0" * (to - here)]
        at = to
    return "".join([*pieces, part.text[at:]])


def _sought(text: str, word: str, at: int) -> int | None:
    """Where ``word`` stands in ``text`` from ``at``: next, or near and a word of its own there."""
    until = at + _NEAR + len(word)
    here = text.find(word, at, until)
    while here >= 0:
        to = here + len(word)
        if not any(map(str.isalnum, text[at:here])) or not (
            text[here - 1].isalnum() or text[to : to + 1].isalnum()
        ):
            return here
        here = text.find(word, here + 1, until)
    return None


def units(found: Timed) -> list[Unit]:
    """A part's text in units, one a word of a time; none for a part of none.

    What no word holds is of the word before, but for what a word follows with no blank between:
    ``"`` in ``he said "yes``. Before the first, it is a unit of its own from the part's start,
    where that is before the first's.
    """
    part, spans = found.part, found.spans
    if not spans:
        return []
    text = part.text
    begins = [_begun(text, before.to, span.at) for before, span in pairwise(spans)]
    times = [(span.start, span.end) for span in spans]
    first = _begun(text, 0, spans[0].at)
    if text[:first].strip() and part.start < spans[0].start:
        begins = [first, *begins]
        times = [(part.start, spans[0].start), *times]
    # each unit's edges: where it begins, where the blanks after it do
    edges = [0]
    for at, to in pairwise([0, *begins, len(text)]):
        edges += [at + len(text[at:to].rstrip(" \n")), to]
    cuts = list(_cuts(part.styled.runs, edges))
    afters = [*(start for start, _ in times[1:]), part.end]
    return [
        Unit(runs, gap, start, end, after)
        for runs, gap, (start, end), after in zip(cuts[::2], cuts[1::2], times, afters, strict=True)
    ]


def _begun(text: str, after: int, at: int) -> int:
    """Where the unit of the word at ``at`` begins: past the last blank from ``after``.

    With none there, at the word -- but the text's first, at its start.
    """
    past = max(text.rfind(" ", after, at), text.rfind("\n", after, at)) + 1
    return past or (at if after else 0)


def _cuts(runs: tuple[Run, ...], edges: list[int]) -> Iterator[tuple[Run, ...]]:
    """The runs' characters from each of ``edges`` to the next, in one pass."""
    k = begun = 0  # a run, and where it begins
    for at, to in pairwise(edges):
        found: list[Run] = []
        while begun < to:
            run = runs[k]
            found.append(run._replace(text=run.text[max(at - begun, 0) : to - begun]))
            if begun + len(run.text) > to:
                break
            begun += len(run.text)
            k += 1
        yield tuple(found)


def split(reading: Reading, parts: list[Part]) -> list[Part]:
    """A part a word, for a format whose rows are words; one of no word's times, whole."""
    return [
        one
        for found in timed(reading, parts)
        for one in (
            [
                found.part._replace(start=unit.start, end=unit.end, text=flat(unit.runs))
                for unit in units(found)
            ]
            or [found.part]
        )
    ]


def losses(found: list[Timed]) -> list[str]:
    """The notes of the words' times a text does not hold."""
    whole = [one.part.text for one in found if one.part.text and not one.spans]
    late = [text for one in found for text in one.late]
    cut = [text for one in found for text in one.cut]
    return [
        *noted(whole, "cues written whole, holding no word of a time"),
        *noted(
            late,
            "words' times left out: not in order in their cue, at or past its end, or their text"
            + " not in its",
        ),
        *noted(
            cut,
            "words' ends left out: past the next's start or their cue's end, or not past their own",
        ),
    ]
