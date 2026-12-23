"""What every writer is given: a reading's cues, each by the form its format can hold; the notes."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum, auto
from fractions import Fraction
from itertools import accumulate, groupby
from typing import Final, NamedTuple

from subverter._errors import shown
from subverter.markup import Markup
from subverter.styled import MARKS, Run, Styled, styler
from subverter.styled.form import BOTTOM, COMMENT, PLAIN, Look, tidy
from subverter.transcript import Cue, Reading, Timing

__all__ = [
    "HEADED",
    "Form",
    "Holds",
    "Part",
    "Written",
    "decimal",
    "flat",
    "is_timed",
    "noted",
    "parts",
    "placed",
    "remarks",
    "stamp",
    "timings",
]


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

    ``text`` is as written where the format is its reading's own (``Form.owns``), else its
    characters.
    """

    cue: Cue
    at: int  # its place among the reading's cues
    start: int
    end: int
    styled: Styled
    text: str
    speaker: str
    said: tuple[tuple[int, int], ...]  # the speakers named in its text, from and to: no word's


@dataclass(frozen=True, slots=True)
class Form:
    """A format written: its name in notes, what it holds, the markup that is its own."""

    name: str
    holds: frozenset[Holds]
    write: Callable[[Reading, list[Part]], str]
    markup: Markup | None = None
    words: bool = False  # nothing without them
    by_word: bool = False  # its texts hold their words' times
    # the notes of what its writing alone loses
    losses: Callable[[Reading, list[Part]], list[str]] = lambda _reading, _parts: []

    def owns(self, reading: Reading) -> bool:
        """Whether ``reading``'s texts are in this format's markup: by word, their marks too."""
        return self.shares(reading) and (not self.by_word or reading.is_marked)

    def shares(self, reading: Reading) -> bool:
        """Whether ``reading``'s settings and header are this format's own, its texts or not."""
        return self.markup is reading.markup


_GAPS: Final = (" ", "\t", "\f", "\r", "\n")  # the blanks ``tidy`` takes off a text
_ZEROS: Final = re.compile(r"\.?0+\Z")  # a decimal's last
# a header's line of the title, which is held apart (``Reading.title``): an LRC's, an ASS's
HEADED: Final = re.compile(r"\[ti:|[ \t]*Title:", re.IGNORECASE)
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
    early: list[str] = []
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
        if end < start or end <= 0 > start:
            reversed_.append(said)
            continue
        if form.markup is Markup.SUBRIP and not (cue.text.strip(" \n") if own else said):
            empty.append(cue.text)
            continue
        if start < 0:
            early.append(said)
        if not own:
            _losses(read, said, form, lost)
            for name in _left(read, reading, form):
                markup.setdefault(name, []).append(said)
        runs, speaker, named = (read.runs, cue.speaker, ()) if own else _spoken(read, cue, form)
        text = _written(cue, reading.markup) if own else flat(runs)
        found.append(
            Part(cue, at, max(start, 0), end, read._replace(runs=runs), text, speaker, named)
        )
    notes = [
        *noted(untimed, "cues left out: no time read for their start or end"),
        *noted(reversed_, "cues left out: ending before they begin, or by 0"),
        *noted(early, "cues begun before 0 written from 0"),
        *noted(empty, "cues left out: of no text, which SubRip ends"),
        *(note for kind, what in _NOTED for note in noted(lost[kind], what, form.name)),
        *noted(markup.pop(COMMENT, ()), "texts' comments in braces left out"),
    ]
    if markup:
        names = ", ".join(sorted(markup))
        said = next(iter(markup.values()))[0]
        notes.append(f"markup left out, {form.name} holding none ({names}){_first(said)}")
    return found, (*notes, *_beside(reading, form, own=own))


def _written(cue: Cue, markup: Markup) -> str:
    """A cue's text as its own format has it: a table's or JSON's, its speaker apart."""
    return cue.text[len(cue.lead) :] if markup is Markup.PLAIN else cue.text


def _left(read: Styled, reading: Reading, form: Form) -> list[str]:
    """What of a text's markup is left out, but its words' marks: noted as their times.

    Nor its settings (``position:``), where ``form`` keeps them.
    """
    is_kept = form.shares(reading)
    return [
        name
        for name in read.left
        if not (reading.is_marked and name in MARKS) and not (is_kept and name.endswith(":"))
    ]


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


def _spoken(
    read: Styled, cue: Cue, form: Form
) -> tuple[tuple[Run, ...], str, tuple[tuple[int, int], ...]]:
    """The runs, the speaker of them all where ``form`` holds one, and where the runs name any.

    Else each speaker is before their words: as the source's writer has it (``Cue.lead``), or as
    WhisperX has one, ``[Bob]: ``.
    """
    runs = read.runs
    voices = list(dict.fromkeys(run.look.voice for run in runs))
    if Holds.SPEAKERS in form.holds and len(voices) <= 1:
        return runs, voices[0] if voices else " ".join(cue.speaker.split()), ()
    found: list[Run] = []
    for voice, spoken in groupby(runs, lambda run: run.look.voice):
        if voice:
            gap = cue.text[len(cue.lead) :].startswith(_GAPS)  # whisper-cli's, in the text
            said = Run(read.lead or f"[{voice}]:", Look(voice=voice))
            found += [said] if read.lead and not gap else [said, Run(" ")]
        found += [Run(run.text, replace(run.look, voice="")) for run in spoken]
    found = list(tidy(found))
    ends = list(accumulate(len(run.text) for run in found))
    named = tuple(
        (end - len(run.text), end) for run, end in zip(found, ends, strict=True) if run.look.voice
    )
    return tidy(Run(run.text, replace(run.look, voice="")) for run in found), "", named


def _beside(reading: Reading, form: Form, *, own: bool) -> list[str]:
    """The notes of what stands outside the cues' texts."""
    placeless = [word.text for word in reading.words if placed(word) is None]
    notes = noted(
        placeless if Holds.WORDS in form.holds else (),
        "words' times left out: ending before they begin",
    )
    if Holds.TIMES not in form.holds and reading.cues:
        notes.append(f"times left out, {form.name} holding none")
    if Holds.IDENTIFIERS not in form.holds:
        identifiers = [cue.identifier for cue in reading.cues if cue.identifier]
        notes += noted(identifiers, "identifiers left out", form.name)
    if not form.shares(reading):
        header = [block for block in reading.header if block and not _titled(block, reading.title)]
        notes += noted(header, "header lines or blocks not copied, another format's")
    if Holds.COMMENTS not in form.holds:
        said = [comment.cue.text for comment in reading.comments]
        notes += noted(said, "comments left out", form.name)
    elif not own:
        said = [c.cue.text for c in reading.comments if c.cue.start is not None or c.cue.speaker]
        notes += noted(said, "comments' times and speakers left out", form.name)
    for kind, name, value in (
        (Holds.TITLE, "title", reading.title),
        (Holds.LANGUAGE, "language", reading.language),
        (Holds.MODEL, "model", reading.model),
    ):
        if value and kind not in form.holds:
            notes.append(f"{name} left out, {form.name} holding none: {shown(value)}")
    return notes


def _titled(line: str, title: str) -> bool:
    """Whether a header's line says ``title``, held apart; another, of two, it does not."""
    found = HEADED.match(line)
    if found is None or not title:
        return False
    said = line[found.end() :]
    said = said.partition("]")[0] if line.startswith("[") else said
    return said.split() == title.split()


def timings(reading: Reading) -> int:
    """How many of its words have a time."""
    return sum(map(is_timed, reading.words))


def is_timed(word: Timing) -> bool:
    """Whether a word has a time, a start or an end."""
    return word.start is not None or word.end is not None


def placed(word: Timing) -> tuple[int | None, int | None] | None:
    """A word's times, from 0; None for one ending before it begins."""
    start = None if word.start is None else max(word.start, 0)
    if start is not None and word.end is not None and word.end < start:
        return None
    return start, word.end


def noted(texts: Sequence[str], what: str, name: str = "") -> list[str]:
    """A note of ``texts``, if any: counted, the first quoted."""
    if not texts:
        return []
    why = f", {name} holding none" if name else ""
    return [f"{len(texts)} {what}{why}{_first(texts[0])}"]


def _first(text: str) -> str:
    """The first quoted; one of no text, nothing."""
    quoted = shown(text)
    return f": the first, {quoted}" if quoted.strip() else ""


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
