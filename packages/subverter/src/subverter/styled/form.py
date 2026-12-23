"""The form a text is read into, whatever its markup: its runs, their looks, its place."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from typing import Final, NamedTuple

__all__ = ["BOTTOM", "PLAIN", "Look", "Run", "Styled", "tidy"]

BOTTOM: Final = 2  # a cue's place where none is given: bottom centre, every player's
_BLANKS: Final = str.maketrans({"\t": " ", "\f": " "})  # drawn as a space (libass)
_ENDS: Final = re.compile(r"\r\n?")
# what a line is laid out without (libass; W3C's ``white-space: pre-line``): the spaces at its
# ends, from a run's first (linear); and a line of none, which ends a SubRip's or a WebVTT's cue
_EDGES: Final = re.compile(r"(?<![ \n])[ \n]*\n[ \n]*|\A[ \n]+|(?<! ) +\Z")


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
    """A cue's text: its runs, its place (1 to 9, a keypad's), the markup the form does not hold."""

    runs: tuple[Run, ...]
    place: int = BOTTOM
    left: tuple[str, ...] = ()


def tidy(runs: Iterable[Run]) -> tuple[Run, ...]:
    """``runs`` as every target can hold them: runs of one look joined, none empty.

    A tab a space, a CR a line break; each line without the spaces at its ends, none empty.
    """
    joined: list[Run] = []
    for run in runs:
        text = run.text.translate(_BLANKS)
        if joined and joined[-1].look == run.look:
            joined[-1] = Run(joined[-1].text + text, run.look)
        else:
            joined.append(Run(text, run.look))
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
