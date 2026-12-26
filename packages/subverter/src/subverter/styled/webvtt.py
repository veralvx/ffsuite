"""A WebVTT cue's text as the W3C's parser builds it, coloured by its classes and its file's rules.

Its tags nest, an end tag closing the one open alone ("WebVTT cue text parsing rules"). A class
or a tag draws what the file's ``STYLE`` blocks say of it (``css.Rules``), else, of the W3C's eight
classes, its colour.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from typing import Final, cast

from subverter.markup import REFERENCES, decoded
from subverter.styled.css import Rules
from subverter.styled.form import PLAIN, Look, Run, Styled
from subverter.transcript import Cue, Reading

__all__ = ["TIME", "TIMESTAMP", "TOKEN", "reader", "untimed"]

TOKEN: Final = re.compile(r"<([^>]*)>?|([^<]+)")  # a tag, to its ">" or the text's end; a text
# a cue's timestamp ("collect a WebVTT timestamp"), a tag wholly one: hours, if any, to the ms
TIMESTAMP: Final = re.compile(r"(?:([0-9]+):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})")
TIME: Final = "<time>"  # one's name, left
_BLANKS: Final = re.compile(r"[ \t\n\f]+")
_HUNDRED: Final = 100
# an align's column; start's and end's by their text's direction (``_is_rtl``)
_COLUMNS: Final = {
    "center": 2,
    "start": 1,
    "left": 1,
    "end": 3,
    "right": 3,
}
_SWAPPED: Final = {"start": "end", "end": "start"}
_LINE: Final = re.compile(r"(-?[0-9]{1,9}(?:\.[0-9]{1,9})?)(%?)(?:,(?:start|center|end))?")
_LINES: Final = frozenset(("0", "0%", "50%", "-1"))  # a place's own (``writers.webvtt``)
_ROWS: Final = 15  # a frame's lines, a font 5vh high (W3C, "Applying CSS properties")
_THIRD: Final = Fraction(100, 3)


def reader(reading: Reading) -> Callable[[Cue], Styled]:
    """How a WebVTT's cues are read: their tags, the file's rules, their settings."""
    rules = Rules(reading.header)
    plain = rules.drawn(PLAIN, [""])

    def read(cue: Cue) -> Styled:
        runs, left = _runs(cue.text, plain, rules)
        place, beside = _place(cue.settings, is_rtl=_is_rtl("".join(run.text for run in runs)))
        return Styled(_voiced(runs), place, tuple(dict.fromkeys(left + beside)))

    return read


def untimed(text: str) -> str:
    """A cue's text, as written, without its timestamps, nor the lines they leave empty.

    An empty line would end its cue, as would a ``-->`` its loss makes: its ``>`` a reference.
    """
    kept: list[str] = []
    texts: list[str] = []  # between two other tags
    for token in TOKEN.finditer(text):
        if token[2]:
            texts.append(token[2])
        elif not TIMESTAMP.fullmatch(token[1]):
            kept += [_joined(texts), token[0]]
            texts = []
    whole = "".join([*kept, _joined(texts)])
    return "\n".join(filter(None, whole.replace("-->", "--&gt;").split("\n")))


def _joined(texts: list[str]) -> str:
    """Texts as one, read as each is alone: ``&am``, then ``p;``, no reference."""
    whole, said = "".join(texts), "".join(map(decoded, texts))
    return whole if decoded(whole) == said else said.translate(REFERENCES)


def _runs(text: str, plain: Look, rules: Rules) -> tuple[list[Run], list[str]]:
    """A cue's text's runs, and its tags the form does not hold."""
    runs: list[Run] = []
    left: list[str] = []
    # the open ones, each its name and its look
    nodes: list[tuple[str | None, Look]] = [(None, plain)]
    for tag, said in cast("list[tuple[str, str]]", TOKEN.findall(text)):
        name, look = nodes[-1]
        if said:
            runs.append(Run(decoded(said), look))
            continue
        if tag.startswith("/"):  # its name, to its ">": "</b x>" and "</>" end nothing
            if tag[1:] == name:
                _ = nodes.pop()
            elif (tag, name) == ("/ruby", "rt"):
                del nodes[-2:]
            continue
        head, annotation = [*_BLANKS.split(tag, maxsplit=1), ""][:2]
        opened, *classes = head.split(".")
        node = _node(look, opened, annotation, within=name)
        if node is None:
            if opened[:1].isdigit():  # of no name: a word's time, or a text's "<3"
                left.append(TIME if TIMESTAMP.fullmatch(tag) else f"<{opened[0]}...>")
            continue
        left += [f"<{opened}>"] if opened in {"ruby", "lang"} else []
        selectors = ["*", opened]
        for name in filter(None, classes):
            both = [f".{name}", f"{opened}.{name}"]
            left += [] if any(one in rules for one in both) else [f".{name}"]
            selectors += both
        nodes.append((opened, rules.drawn(node, selectors)))
    return runs, left


def _node(look: Look, name: str, annotation: str, *, within: str | None) -> Look | None:
    """The look a tag opens within ``look``'s; None for no tag of the syntax's."""
    match name:
        case "b":
            return replace(look, bold=True)
        case "i":
            return replace(look, italic=True)
        case "u":
            return replace(look, underline=True)
        case "v":
            return replace(look, voice=" ".join(decoded(annotation).split()))
        case "c" | "ruby" | "lang":
            return look
        case _:
            return look if (name, within) == ("rt", "ruby") else None


def _voiced(runs: list[Run]) -> tuple[Run, ...]:
    """The runs, one of blanks alone its speaker's before it: ``<v Bob>Hi</v> <v Bob>there</v>``."""
    found: list[Run] = []
    for run in runs:
        if found and not run.text.strip():
            run = Run(run.text, replace(run.look, voice=found[-1].look.voice))  # noqa: PLW2901
        found.append(run)
    return tuple(found)


def _is_rtl(text: str) -> bool:
    """Whether a text's base direction is right to left: its first strong character's.

    Past the isolates, each to its own end or its line's (UAX #9, P2, BD9). The directions are the
    running Python's Unicode's: a letter new in 17.0 has none on 3.14 (16.0), and is passed over.
    """
    depth = 0
    for kind in map(unicodedata.bidirectional, text):
        if kind in {"LRI", "RLI", "FSI"}:
            depth += 1
        elif kind == "PDI":
            depth = max(depth - 1, 0)
        elif kind == "B":
            depth = 0
        elif not depth and kind in {"L", "R", "AL"}:
            return kind != "L"
    return False


def _place(settings: str, *, is_rtl: bool) -> tuple[int, list[str]]:
    """A cue's place by its ``line`` and ``align``; its other settings, named."""
    row, column = 0, 2  # the bottom, the centre
    left: list[str] = []
    for setting in settings.split():
        name, _, value = setting.partition(":")
        if name == "align":
            value = _SWAPPED.get(value, value) if is_rtl else value
            column = _COLUMNS.get(value, column)
        elif name == "line" and (found := _LINE.fullmatch(value)):
            at = Fraction(found[1])
            if found[2] and not 0 <= at <= _HUNDRED:  # "parse a percentage string" fails
                continue
            if not found[2]:  # a line's number, below 0 from the last
                at = at * _HUNDRED / _ROWS + (_HUNDRED if at < 0 else 0)
            row = 2 if at < _THIRD else 1 if at < 2 * _THIRD else 0
            left += [] if value in _LINES else ["line:"]  # its third alone
        else:
            left.append(f"{name}:")
    return row * 3 + column, left
