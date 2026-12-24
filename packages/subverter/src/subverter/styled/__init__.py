"""A reading's texts in one form every writer takes: runs of characters, each with its look.

Each markup is read once (``subrip`` and ``ass`` by ``styled.ass``, ``webvtt`` by
``styled.webvtt``), as its players draw it; what the form does not hold is named (``Styled.left``).
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Final

from subverter.markup import WJ, Markup, unstamped
from subverter.styled import ass, webvtt
from subverter.styled.form import Look, Run, Styled, tidy
from subverter.transcript import Cue, Reading

__all__ = ["MARKS", "Look", "Run", "Styled", "styler", "unmarked"]


_STAMP: Final = "<mm:ss.xx>"
MARKS: Final = frozenset((webvtt.TIME, r"\k", r"\kt", _STAMP))  # what times words, left


def styler(reading: Reading) -> Callable[[Cue], Styled]:
    """How a cue of ``reading`` is read: by its markup, and what its header says of it.

    Its speaker, on one line, is its runs' voice, its lead off its text; its spaces ``tidy``'s. A
    lead of its text's own (a highlighted sentence's, no field's) is read as its text is, and stays
    there where it names none or nothing is after it.
    """
    read = _reader(reading)

    def styled(cue: Cue) -> Styled:
        found = read(replace(cue, text=cue.text[len(cue.lead) :]))
        runs, speaker = found.runs, cue.speaker
        if cue.lead and reading.markup is not Markup.PLAIN:
            speaker = "".join(run.text for run in read(replace(cue, text=speaker)).runs)
            if not (tidy(runs) and speaker.split()):
                found = read(cue)
                return found._replace(runs=tidy(found.runs))
        lead = ""
        if voice := " ".join(speaker.split()):
            runs = tuple(Run(r.text, replace(r.look, voice=voice)) for r in runs)
            before, _, after = cue.lead.rpartition(cue.speaker)  # its form's own words before it
            lead = before + voice + after if cue.lead else ""
        return found._replace(runs=tidy(runs), lead=lead)

    return styled


def _lrc(cue: Cue) -> Styled:
    """An LRC's text, its word stamps off and named."""
    text = unstamped(cue.text)
    return Styled((Run(text),), left=() if text == cue.text else (_STAMP,))


def unmarked(text: str, markup: Markup) -> str:
    """``text``, as written, without the marks that time its words (``readers.words``)."""
    match markup:
        case Markup.ASS:
            return ass.unsung(text)
        case Markup.WEBVTT:
            return webvtt.untimed(text)
        case Markup.LRC:
            return "\n".join(map(_unstamped, text.split("\n")))
        case _:  # a SubRip's cues time them, a table's rows, a JSON's own fields
            return text


def _unstamped(line: str) -> str:
    """An LRC line's text without its word stamps, no line's stamp or tag bared by it."""
    found = unstamped(line)
    is_bare = found != line and found.lstrip().startswith("[")
    # one closed before the first stamp was the text's own
    return WJ + found if is_bare and "]" not in line.partition("<")[0] else found


def _reader(reading: Reading) -> Callable[[Cue], Styled]:
    match reading.markup:
        case Markup.ASS:
            return ass.reader(reading)
        case Markup.SUBRIP:
            return ass.subrip
        case Markup.WEBVTT:
            return webvtt.reader(reading)
        case Markup.LRC:
            return _lrc
        case _:  # Markup.PLAIN: a case of its own left a branch no member takes
            return lambda cue: Styled((Run(cue.text),))
