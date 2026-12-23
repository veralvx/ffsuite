r"""LRC, a line a start, so that ffmpeg, Navidrome, Jellyfin and ``readers.lrc`` read each alike.

No line says its end: an empty line, stamped, ends the one before where the next starts later
(and the last), as each of them reads it. A time is of hundredths, the convention's, half up;
from an LRC as it was, to the millisecond.

LRC has no escape. Where a reader would read a text otherwise, a word joiner (U+2060, drawn as
nothing) breaks it: after a ``[`` or a ``<`` a time or a tag follows, or an ``&`` a character
reference does (Navidrome reads an HTML's), and before a ``[`` that begins it (ffmpeg reads it as a
stamp's: ``count_ts``).

By word, Enhanced LRC: a stamp before each word, the first too (Navidrome drops what stands before
one), and one where a word ends before the next, or before its line.
"""

import html
import re
from itertools import groupby
from typing import Final, NamedTuple

from subverter.markup import WJ, Markup, lrc_time
from subverter.readers.lrc import last_end
from subverter.transcript import Cue, Reading
from subverter.writers.parts import HEADED, Form, Holds, Part, flat, is_timed, noted
from subverter.writers.words import Timed, losses, timed, units

__all__ = ["FORM", "WORDS"]

# a time in brackets of either kind, anywhere (LrcParser's line stamps; the word stamps), its digits
# any script's (.NET's ``\d``: LrcParser refuses the file); a tag Navidrome reads anywhere
# (``lrcIdRegex``); what opens an HTML element or comment, or a number's reference
_READ: Final = re.compile(
    r"[\[<](?=\d+:\d[\d:.]*[\]>])|\[(?=(?:ar|ti|offset|lang):)|<(?=[A-Za-z/!?])|&(?=#[0-9xX])"
)
_NAMED: Final = re.compile(r"&([0-9A-Za-z]{1,32};?)")  # HTML's longest name is of 31
_LATE: Final = 100 * 60 * 1000  # from it, minutes of three digits: no stamp to Navidrome
_HUNDREDTH: Final = 10  # ms
_ROUND: Final = str.maketrans("[]", "()")  # a title's: the first "]" ends its tag


class _Line(NamedTuple):
    """What begins at a start: its texts, a line each, and the cues they are of."""

    start: int
    texts: list[str]
    parts: list[Part]
    until: int  # where it ends, or the next begins
    end: int | None  # an empty line's stamp; None where the next's says it, or no line can
    endless: list[Part]  # those whose end no line says


def _lines(parts: list[Part], *, own: bool) -> list[_Line]:
    """The lines, in time order, for a player that sorts none (Navidrome)."""

    def at(ms: int) -> int:  # to the hundredth, half up; an LRC's own as it was
        return ms if own else (ms + 5) // _HUNDREDTH * _HUNDREDTH

    timed = sorted((part for part in parts if own or part.text), key=lambda part: part.start)
    groups = [(start, list(run)) for start, run in groupby(timed, lambda part: at(part.start))]
    nexts = [*(start for start, _ in groups), None][1:]
    found: list[_Line] = []
    for (start, run), after in zip(groups, nexts, strict=True):
        said = [part.text for part in run]
        texts = "\n".join(said).split("\n") if own else [_plain(" ".join(said))]
        ends = [at(part.end) for part in run]
        until = max(ends) if after is None else min(max(ends), after)
        given = own and after is None and all(_given(part.cue) for part in run)
        closed = start < until != after and not given
        ended = zip(run, ends, strict=True)
        endless = [part for part, end in ended if not start < end == until]
        found.append(_Line(start, texts, run, until, until if closed else None, endless))
    return found


def _given(cue: Cue) -> bool:
    """Whether a cue's end is the one its reader gives an LRC's last, not the file's."""
    return cue.end == last_end(cue.start or 0, cue.text)


def _plain(text: str) -> str:
    """``text`` on one line, none of it a reader's."""
    text = _broken(text)
    return WJ + text if text.startswith("[") else text


def _broken(text: str) -> str:
    """``text`` on one line, past its first character none of it a reader's."""
    text = _READ.sub(rf"\g<0>{WJ}", text.replace("\n", " "))
    return _NAMED.sub(_parted, text)


def _parted(name: re.Match[str]) -> str:
    return name[0] if html.unescape(name[0]) == name[0] else f"&{WJ}{name[1]}"


def _sung(reading: Reading, lines: list[_Line]) -> list[Timed]:
    """Each line's words: its first cue's alone, a joined one's beginning again at its start."""
    firsts = [line.parts[0]._replace(end=line.until) for line in lines]
    return timed(reading, firsts, _HUNDREDTH)


def _unsung(reading: Reading, lines: list[_Line]) -> list[str]:
    """The texts of the joined cues' words of a time (``_sung``)."""
    joined = {part.cue.segment for line in lines for part in line.parts[1:]}
    return [word.text for word in reading.words if word.segment in joined and is_timed(word)]


def _stamped(line: _Line, found: Timed) -> list[str]:
    """A line's texts, its words stamped; as they are, for one of no word's time."""
    text = ""
    said = units(found)
    nexts = [*(unit.start for unit in said[1:]), found.part.end]
    for unit, after in zip(said, nexts, strict=False):
        text += f"<{lrc_time(unit.start)}>{_broken(flat(unit.runs))}"
        text += f"<{lrc_time(unit.end)}>" if unit.end < after else ""
        text += _broken(flat(unit.gap))
    rest = [part.text for part in line.parts[1:]]
    return [" ".join([text, *map(_broken, rest)])] if text else line.texts


def _write(reading: Reading, parts: list[Part], *, by_word: bool = False) -> str:
    own = (WORDS if by_word else FORM).owns(reading)
    written = list(reading.header) if own else []
    if title := _untagged(reading):
        written.insert(0, f"[ti:{_plain(title.translate(_ROUND))}]")
    lines = _lines(parts, own=own)
    if by_word and not own:
        sung = zip(lines, _sung(reading, lines), strict=True)
        lines = [line._replace(texts=_stamped(line, words)) for line, words in sung]
    for line in lines:
        stamp = f"[{lrc_time(line.start)}]"
        written += [f"{stamp}{text}" for text in line.texts]
        if line.end is not None:
            written.append(f"[{lrc_time(line.end)}]")
    return "".join(f"{line}\n" for line in written)


def _untagged(reading: Reading) -> str:
    """The title, but one an LRC's own tags hold."""
    held = FORM.owns(reading) and any(map(HEADED.match, reading.header))
    return "" if held else " ".join(reading.title.split())


def _losses(reading: Reading, parts: list[Part], *, by_word: bool = False) -> list[str]:
    title = _untagged(reading)
    notes = noted(
        [title] if title != title.translate(_ROUND) else [],
        "titles' square brackets written round, one ending its tag",
    )
    own = (WORDS if by_word else FORM).owns(reading)
    lines = _lines(parts, own=own)
    words = _sung(reading, lines) if by_word and not own else []
    beside = [tag for tag in reading.header if own and tag.startswith("[bg:")]
    empty = [part.cue.text for part in parts if not own and not part.text]
    joined = [part.text for line in lines for part in line.parts[1:]]
    endless = [part.text for line in lines for part in line.endless]
    late = [line.parts[0].text for line in lines if (line.end or line.start) >= _LATE]
    return [
        *notes,
        *noted(beside, "background vocals written before the lines, not after their own"),
        *noted(empty, "cues of no text left out, an empty line ending the one before"),
        *noted(joined, "cues joined to another of their start"),
        *noted(endless, "cues' ends left out, LRC ending a line where the next begins"),
        *noted(late, "lines begun or ended past 99 minutes, a stamp Navidrome reads as text"),
        *noted(
            _unsung(reading, lines) if by_word and not own else [],
            "words' times left out: of a cue joined to another",
        ),
        *losses(words),
    ]


FORM: Final = Form("LRC", frozenset((Holds.TIMES, Holds.TITLE)), _write, Markup.LRC, losses=_losses)
WORDS: Final = Form(
    "LRC by word",
    FORM.holds | {Holds.WORDS},
    lambda reading, parts: _write(reading, parts, by_word=True),
    Markup.LRC,
    words=True,
    by_word=True,
    losses=lambda reading, parts: _losses(reading, parts, by_word=True),
)
