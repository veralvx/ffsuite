"""The form a text is read into, whatever its markup: its runs, their looks, its place."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from typing import Final, NamedTuple

__all__ = ["BOTTOM", "COMMENT", "PLAIN", "Look", "Run", "Styled", "face", "sized", "tidy"]

BOTTOM: Final = 2  # a cue's place where none is given: bottom centre, every player's
COMMENT: Final = "{...}"  # a text in an override block, as what is left out names it
_BLANKS: Final = str.maketrans({"\t": " ", "\f": " "})  # drawn as a space (libass)
_ENDS: Final = re.compile(r"\r\n?")
# what a line is laid out without (libass; W3C's ``white-space: pre-line``): the spaces at its
# ends, from a run's first (linear); and a line of none, which ends a SubRip's or a WebVTT's cue
_EDGES: Final = re.compile(r"(?<![ \n])[ \n]*\n[ \n]*|\A[ \n]+|(?<! ) +\Z")

# a size's bounds, past what a frame shows, and its finest part: tags nest, each a fraction of the
# last, so an exact one grows without end
_LEAST: Final = Fraction(1, 1000)
_MOST: Final = Fraction(1000)
_FINEST: Final = 10**6
# a font's name: none of what ends one in a tag or a rule; to 80 bytes, a <font>'s other attributes
# beside it in the 127 ffmpeg reads (Windows' names are 31 characters at most, ``LF_FACESIZE``)
_UNNAMED: Final = re.compile(r"""["\\{}()<>;,\n]""")
_NAME_MAX: Final = 80


@dataclass(frozen=True, slots=True)
class Look:
    """How a run is drawn: what differs from a subtitle's plain text."""

    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    colour: str = ""  # #rrggbb; none, white
    font: str = ""  # none, the file's own
    size: Fraction = Fraction(1)  # of the file's own
    voice: str = ""  # who says it: drawn by none


PLAIN: Final = Look()


class Run(NamedTuple):
    r"""Characters of one look, a line break ``\n``."""

    text: str
    look: Look = PLAIN


class Styled(NamedTuple):
    """A cue's text: its runs, its place (1 to 9, a keypad's), the markup the form does not hold.

    ``lead``: the cue's, off the runs, its speaker as they name it.
    """

    runs: tuple[Run, ...]
    place: int = BOTTOM
    left: tuple[str, ...] = ()
    lead: str = ""


def sized(size: Fraction) -> Fraction:
    """``size`` in its bounds, as near as a part in a million."""
    return min(max(size, _LEAST), _MOST).limit_denominator(_FINEST)


def face(name: str) -> str:
    """A font's name as every target can hold it; none for one too long."""
    name = _UNNAMED.sub("", name).strip(" \t")
    return name if len(name.encode()) <= _NAME_MAX else ""


def tidy(runs: Iterable[Run]) -> tuple[Run, ...]:
    """``runs`` as every target can hold them: runs of one look joined, none empty.

    A tab a space, a CR a line break; each line without the spaces at its ends, none empty.
    """
    joined = [
        Run("".join(run.text for run in alike).translate(_BLANKS), look)
        for look, alike in groupby(runs, lambda run: run.look)
    ]
    whole = _ENDS.sub(lambda end: "\n" * len(end[0]), "".join(run.text for run in joined))
    kept = [True] * len(whole)
    for edge in _EDGES.finditer(whole):
        kept[edge.start() : edge.end()] = [False] * len(edge[0])
        inside = edge.start() > 0 and edge.end() < len(whole)
        if inside:  # one break left of them
            kept[whole.index("\n", edge.start())] = True
    found: list[Run] = []
    at = 0
    for text, look in joined:
        end = at + len(text)
        if left := "".join(whole[k] for k in range(at, end) if kept[k]):
            found.append(Run(left, look))
        at = end
    return tuple(found)
