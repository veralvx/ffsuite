"""A WebVTT's ``STYLE`` blocks: what their ``::cue`` rules draw a tag as, by CSS's cascade.

Read of a rule: ``color``, ``font-family``, ``font-size`` in ``%`` or ``em``, ``font-weight``,
``font-style``, ``text-decoration``; its selectors ``::cue`` alone, or of a tag's name or ``*``, a
class, or both (``::cue(b.name)``). Any other, one of an attribute or of two classes, is not.
"""

import re
from collections.abc import Iterable, Iterator
from fractions import Fraction
from typing import Final, NamedTuple, cast

from subverter.colours import WHITE, rgb
from subverter.styled.form import Look, face, sized

__all__ = ["Rules"]

_COMMENT: Final = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_LIST: Final = re.compile(r"\([^()]*\)")
_COMMA: Final = "\0"  # one within parentheses: no file's text holds a NUL (``readers.utf8``)
_SELECTOR: Final = re.compile(r"::cue(?:\(([^()]+)\))?", re.IGNORECASE)
_SIMPLE: Final = re.compile(r"(?=[^ ])(?:\*(?!\Z)|([a-z]+|\*))?(?:\.([^\s.:#\[\]>+~]+))?")
# a font-family's first, quoted or not
_FAMILY: Final = re.compile(r"""["]([^"]+)|'([^']+)|([^\s,"'][^,]*)""")
_PERCENT: Final = re.compile(r"([0-9]{1,9}(?:\.[0-9]{1,9})?)(%|em)")
_HUNDRED: Final = 100
_WEIGHT: Final = re.compile(r"normal|lighter|bold|bolder|([1-9][0-9]{0,2}|1000)")
_NORMAL: Final = 400
_BOLD: Final = 600  # a weight's least drawn bold (CSS Fonts 4, "Relative Weights")
# the W3C's classes ("Default text colors"): "presentational hints", below any rule
_COLOURS: Final = ("white", "lime", "cyan", "red", "yellow", "magenta", "blue", "black")

type _Value = bool | str | Fraction


class _Said(NamedTuple):
    """A field of ``Look`` a declaration sets."""

    field: str
    value: _Value
    important: bool = False


class _Ranked(NamedTuple):
    """A field's value, and its rank: important, then the later rule's.

    No selector outranks another: each is one pseudo-element's, whatever is in its parentheses, as
    Chromium 141 has it (the W3C's text says nothing of it).
    """

    rank: tuple[int, ...]
    value: _Value


class Rules:
    """A file's rules by their selectors: ``""`` (``::cue``), ``*``, ``b``, ``.x``, ``b.x``."""

    def __init__(self, header: tuple[str, ...]) -> None:
        """Those of ``header``'s ``STYLE`` blocks (``Reading.header``)."""
        self._rules: dict[str, dict[str, _Ranked]] = {
            f".{name}": {"colour": _Ranked((), rgb(name))} for name in _COLOURS
        }
        blocks = [block for block in header[1:] if block.startswith("STYLE")]
        sheets = [_COMMENT.sub("", block.partition("\n")[2]) for block in blocks]
        # a rule to its "}", or its sheet's end; its selectors past the last "{" before its own
        rules = [rule.rpartition("{") for sheet in sheets for rule in sheet.split("}")]
        for order, (before, _, body) in enumerate(rules):
            said = list(_declared(body))
            for selector in _selectors(before.rpartition("{")[2]):
                kept = self._rules.setdefault(selector, {})
                for field, value, important in said:
                    _raise(kept, field, _Ranked((important, order), value))

    def __contains__(self, selector: str) -> bool:
        """Whether a rule is ``selector``'s."""
        return selector in self._rules

    def drawn(self, look: Look, selectors: Iterable[str]) -> Look:
        """A text of ``look`` within what ``selectors`` match.

        A size is of its parent's; a decoration beside its parent's.
        """
        found: dict[str, _Ranked] = {}
        for selector in selectors:
            for field, ranked in self._rules.get(selector, {}).items():
                _raise(found, field, ranked)
        said = {field: ranked.value for field, ranked in found.items()}
        colour = said.get("colour", look.colour)
        return Look(
            bold=bool(said.get("bold", look.bold)),
            italic=bool(said.get("italic", look.italic)),
            underline=look.underline or bool(said.get("underline")),
            strike=look.strike or bool(said.get("strike")),
            colour="" if colour == WHITE else str(colour),
            font=str(said.get("font", look.font)),
            size=sized(look.size * Fraction(said.get("size", 1))),
            voice=look.voice,
        )


def _raise(kept: dict[str, _Ranked], field: str, ranked: _Ranked) -> None:
    """``ranked`` for ``field``, unless what is kept is of a higher rank."""
    kept[field] = max(ranked, kept.get(field, ranked), key=lambda held: held.rank)


def _selectors(text: str) -> Iterator[str]:
    """A rule's selectors, those read, as ``Rules`` names them."""
    text = _LIST.sub(lambda found: found[0].replace(",", _COMMA), text)
    for selector in text.split(","):
        found = _SELECTOR.fullmatch(selector.strip())
        if found is None:
            continue
        if found[1] is None:
            yield ""
            continue
        for within in found[1].split(_COMMA):
            if simple := _SIMPLE.fullmatch(within.strip()):
                tag, name = cast("tuple[str, str]", simple.groups(""))
                yield f"{tag}.{name}" if name else tag


def _declared(body: str) -> Iterator[_Said]:
    """A rule's declarations the form holds; one not read, none (CSS: "invalid", ignored)."""
    for declaration in body.split(";"):
        name, _, rest = declaration.partition(":")
        value, mark, word = rest.partition("!")
        if word.strip().lower() == ("important" if mark else ""):
            for field, held in _fields(name.strip().lower(), value.strip()):
                yield _Said(field, held, mark != "")


def _fields(name: str, value: str) -> Iterator[tuple[str, _Value]]:
    """What a property sets of a look."""
    lower = value.lower()
    match name:
        case "color" if colour := rgb(value):
            yield "colour", colour
        case "font-family" if family := _FAMILY.match(value):
            yield "font", face(next(name for name in family.groups() if name))
        case "font-size" if size := _PERCENT.fullmatch(lower):
            yield "size", Fraction(size[1]) / (_HUNDRED if size[2] == "%" else 1)
        case "font-weight" if weight := _WEIGHT.fullmatch(lower):
            yield "bold", lower.startswith("bold") or int(weight[1] or _NORMAL) >= _BOLD
        case "font-style" if lower in {"normal", "italic", "oblique"}:
            yield "italic", lower != "normal"
        case "text-decoration" | "text-decoration-line":
            yield "underline", "underline" in lower
            yield "strike", "line-through" in lower
        case _:
            pass
