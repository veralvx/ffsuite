"""What every writer is given: a reading's cues, each by the form its format can hold; the notes."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum, auto
from fractions import Fraction
from itertools import groupby
from typing import Final, NamedTuple

from subverter._errors import shown
from subverter.markup import Markup
from subverter.styled import Run, Styled, styler
from subverter.styled.form import BOTTOM, PLAIN, tidy
from subverter.transcript import Cue, Reading

__all__ = ["Form", "Holds", "Part", "Written", "decimal", "flat", "parts", "remarks", "stamp"]


class Written(NamedTuple):
    """A file's text, for UTF-8; what of its reading it does not hold."""

    text: str
    notes: tuple[str, ...]


class Holds(Enum):
    """What a format may hold beside a cue's text, each's loss noted by its name."""

    TIMES = auto()
    BREAKS = auto()
    LOOKS = auto()
    PLACES = auto()
    SPEAKERS = auto()  # else before the text: never lost
    WORDS = auto()
    IDENTIFIERS = auto()
    COMMENTS = auto()
    TITLE = auto()
    LANGUAGE = auto()
    MODEL = auto()


class Part(NamedTuple):
    """A cue to write: its times, whole ms from 0; its text, its speaker where one says it all.

    ``styled`` is its cue's text as written where ``own``: the format is its reading's.
    """

    cue: Cue
    at: int  # its place among the reading's cues
    start: int
    end: int
    styled: Styled
    speaker: str


@dataclass(frozen=True, slots=True)
class Form:
    """A format written: its name in notes, what it holds, the markup that is its own."""

    name: str
    holds: frozenset[Holds]
    write: Callable[[Reading, list[Part]], str]
    markup: Markup | None = None
    words: bool = False  # nothing without them

    def owns(self, reading: Reading) -> bool:
        """Whether ``reading``'s texts are in this format's markup."""
        return self.markup is reading.markup


_ZEROS: Final = re.compile(r"\.?0+\Z")  # a decimal's last
_NOTED: Final = (
    (Holds.BREAKS, "line breaks written as spaces"),
    (Holds.LOOKS, "texts' bold, colours, fonts or the like left out"),
    (Holds.PLACES, "cues' places left out"),
)


def parts(reading: Reading, form: Form) -> tuple[list[Part], tuple[str, ...]]:
    """``reading``'s cues for ``form``, and the notes of what it leaves out."""
    own = form.owns(reading)
    styled = styler(reading)
    found: list[Part] = []
    untimed: list[str] = []
    reversed_: list[str] = []
    empty: list[str] = []
    lost: dict[Holds, list[str]] = {kind: [] for kind, _ in _NOTED}
    markup: dict[str, list[str]] = {}
    for at, cue in enumerate(reading.cues):
        read = styled(cue)
        said = flat(read.runs)
        start, end = cue.start, cue.end
        if Holds.TIMES not in form.holds:
            start, end = 0, 0
        if start is None or end is None:
            untimed.append(said)
            continue
        if end < max(start, 0):
            reversed_.append(said)
            continue
        if form.markup is Markup.SUBRIP and not (cue.text.strip() if own else said):
            empty.append(cue.text)
            continue
        if not own:
            _losses(read, said, form, lost)
            for name in read.left:
                markup.setdefault(name, []).append(said)
        runs, speaker = (read.runs, cue.speaker) if own else _spoken(read.runs, cue, form)
        found.append(Part(cue, at, max(start, 0), end, read._replace(runs=runs), speaker))
    notes = [
        *_counted(untimed, "cues left out: no time read for their start or end"),
        *_counted(reversed_, "cues left out: ending before they begin, or before 0"),
        *_counted(empty, "cues left out: of no text, which SubRip ends"),
        *(note for kind, what in _NOTED for note in _counted(lost[kind], what, form.name)),
    ]
    if markup:
        names = ", ".join(sorted(markup))
        said = next(iter(markup.values()))[0]
        notes.append(
            f"markup left out, {form.name} holding none ({names}): the first, {shown(said)}"
        )
    return found, (*notes, *_beside(reading, form, own=own))


def _losses(read: Styled, said: str, form: Form, lost: dict[Holds, list[str]]) -> None:
    """What of a text ``form`` does not hold, into ``lost``."""
    here = {
        Holds.BREAKS: "\n" in said,
        Holds.LOOKS: any(replace(run.look, voice="") != PLAIN for run in read.runs),
        Holds.PLACES: read.place != BOTTOM,
    }
    for kind, held in here.items():
        if held and kind not in form.holds:
            lost[kind].append(said)


def _spoken(runs: tuple[Run, ...], cue: Cue, form: Form) -> tuple[tuple[Run, ...], str]:
    """The runs, and the speaker of them all where ``form`` holds one.

    Else each speaker is before their words: as the source's writer has it (``Cue.lead``), or as
    WhisperX has one, ``[Bob]: ``.
    """
    voices = list(dict.fromkeys(run.look.voice for run in runs))
    if Holds.SPEAKERS in form.holds and len(voices) <= 1:
        return runs, voices[0] if voices else " ".join(cue.speaker.split())
    found: list[Run] = []
    for voice, spoken in groupby(runs, lambda run: run.look.voice):
        if voice:
            found.append(Run(cue.lead or f"[{voice}]: "))
        found += [Run(run.text, replace(run.look, voice="")) for run in spoken]
    return tidy(found), ""


def _beside(reading: Reading, form: Form, *, own: bool) -> list[str]:
    """The notes of what stands outside the cues' texts."""
    notes: list[str] = []
    if Holds.TIMES not in form.holds and reading.cues:
        notes.append(f"times left out, {form.name} holding none")
    if reading.has_words and Holds.WORDS not in form.holds:
        notes.append(f"{len(reading.words)} word timings left out, {form.name} holding none")
    if Holds.IDENTIFIERS not in form.holds:
        identifiers = [cue.identifier for cue in reading.cues if cue.identifier]
        notes += _counted(identifiers, "identifiers left out", form.name)
    if not own:
        header = [block for block in reading.header if block]
        notes += _counted(header, "header lines or blocks not copied, another format's")
    if Holds.COMMENTS not in form.holds:
        said = [comment.cue.text for comment in reading.comments]
        notes += _counted(said, "comments left out", form.name)
    for kind, name, value in (
        (Holds.TITLE, "title", reading.title),
        (Holds.LANGUAGE, "language", reading.language),
        (Holds.MODEL, "model", reading.model),
    ):
        if value and kind not in form.holds:
            notes.append(f"{name} left out, {form.name} holding none: {shown(value)}")
    return notes


def _counted(texts: Sequence[str], what: str, name: str = "") -> list[str]:
    """A note of ``texts``, if any: counted, the first quoted."""
    if not texts:
        return []
    why = f", {name} holding none" if name else ""
    return [f"{len(texts)} {what}{why}: the first, {shown(texts[0])}"]


def remarks(reading: Reading) -> list[tuple[int, str]]:
    """The comments' texts as another format's hold them, each with the cue it stands before."""
    styled = styler(reading)
    return [
        (c.before, flat(styled(c.cue).runs) if c.cue.event else c.cue.text)
        for c in reading.comments
    ]


def flat(runs: tuple[Run, ...]) -> str:
    """The runs' characters alone."""
    return "".join(run.text for run in runs)


def decimal(value: Fraction) -> str:
    """A number as a tag or a rule writes it: two decimals at most."""
    return _ZEROS.sub("", f"{value:.2f}")


def stamp(ms: int, mark: str) -> str:
    """A time as SubRip (``mark`` a comma) and WebVTT (a point) write it: ``hh:mm:ss,mmm``."""
    hours, minutes, seconds = ms // 3600000, ms % 3600000 // 60000, ms % 60000 // 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{mark}{ms % 1000:03d}"
