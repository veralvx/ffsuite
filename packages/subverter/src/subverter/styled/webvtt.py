"""A WebVTT cue's text as the W3C's parser builds it, coloured by its classes and its file's rules.

Its tags nest, an end tag closing the one open alone ("WebVTT cue text parsing rules"). A class
draws what the file's ``STYLE`` blocks say of it (``::cue(.name)``; ``::cue`` alone, every text),
else, of the W3C's eight, its colour ("Default text colors"). Of a rule: ``color``, ``font-family``,
``font-size`` in ``%`` or ``em``, ``font-weight``, ``font-style``, ``text-decoration``.
"""

import re
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from typing import Final, cast

from subverter.colours import WHITE, rgb
from subverter.markup import decoded
from subverter.styled.form import PLAIN, Look, Run, Styled
from subverter.transcript import Cue, Reading

__all__ = ["reader"]

_TOKEN: Final = re.compile(r"<([^>]*)>?|([^<]+)")  # a tag, to its ">" or the text's end; a text
_BLANKS: Final = re.compile(r"[ \t\n\f]+")
_COMMENT: Final = re.compile(r"/\*.*?(?:\*/|\Z)", re.DOTALL)
_SELECTOR: Final = re.compile(r"::cue(?:\(\s*c?\.([^\s.:#\[\]()>+~,]+)\s*\))?")
# a font-family's first, quoted or not
_FAMILY: Final = re.compile(r"""["]([^"]+)|'([^']+)|([^\s,"'][^,]*)""")
_PERCENT: Final = re.compile(r"([0-9]{1,9}(?:\.[0-9]{1,9})?)(%|em)")
_HUNDRED: Final = 100
_BOLD: Final = frozenset(("bold", "bolder", "600", "700", "800", "900"))
_COLOURS: Final = ("white", "lime", "cyan", "red", "yellow", "magenta", "blue", "black")
_COLUMNS: Final = {"start": 1, "left": 1, "end": 3, "right": 3}  # an align's (left-to-right text)
_LINE: Final = re.compile(r"(-?[0-9]{1,9}(?:\.[0-9]{1,9})?)(%?)(?:,(?:start|center|end))?")
_ROWS: Final = 15  # a frame's lines, a font 5vh high (W3C, "Applying CSS properties")
_THIRD: Final = Fraction(100, 3)

type _Declared = dict[str, bool | str | Fraction]  # a rule's: the fields of ``Look`` it sets


def reader(reading: Reading) -> Callable[[Cue], Styled]:
    """How a WebVTT's cues are read: their tags, the file's rules, their settings."""
    rules = _rules(reading.header)
    plain = _drawn(PLAIN, rules.get("", {}))

    def read(cue: Cue) -> Styled:
        runs, left = _runs(cue.text, plain, rules)
        place, beside = _place(cue.settings)
        return Styled(tuple(runs), place, tuple(dict.fromkeys(left + beside)))

    return read


def _rules(header: tuple[str, ...]) -> dict[str, _Declared]:
    """What each class is drawn as, by name: the W3C's colours, then the file's rules in turn."""
    rules: dict[str, _Declared] = {name: {"colour": rgb(name)} for name in _COLOURS}
    for block in header:
        if not block.startswith("STYLE"):
            continue
        sheet = _COMMENT.sub("", block.partition("\n")[2])
        for rule in sheet.split("}")[:-1]:  # each to its "}", its selectors after the last "{"
            before, _, body = rule.rpartition("{")
            declared = _declared(body)
            for selector in before.rpartition("{")[2].split(","):
                if found := _SELECTOR.fullmatch(selector.strip()):
                    name = cast("str | None", found[1]) or ""
                    rules[name] = rules.get(name, {}) | declared
    return rules


def _declared(body: str) -> _Declared:
    """A rule's declarations the form holds; one not read, none."""
    found: _Declared = {}
    for declaration in body.split(";"):
        name, _, value = declaration.partition(":")
        value = value.strip()
        lower = value.lower()
        match name.strip().lower():
            case "color" if colour := rgb(value):
                found["colour"] = colour
            case "font-family" if family := _FAMILY.match(value):
                found["font"] = next(name for name in family.groups() if name).strip()
            case "font-size" if size := _PERCENT.fullmatch(lower):
                found["size"] = Fraction(size[1]) / (_HUNDRED if size[2] == "%" else 1)
            case "font-weight":
                found["bold"] = lower in _BOLD
            case "font-style":
                found["italic"] = lower in {"italic", "oblique"}
            case "text-decoration" | "text-decoration-line":
                found["underline"] = "underline" in lower
                found["strike"] = "line-through" in lower
            case _:
                pass
    return found


def _drawn(look: Look, declared: _Declared) -> Look:
    """``look`` with a rule's own: a size of its parent's; a decoration beside its parent's."""
    colour = declared.get("colour", look.colour)
    return Look(
        bold=bool(declared.get("bold", look.bold)),
        italic=bool(declared.get("italic", look.italic)),
        underline=look.underline or bool(declared.get("underline")),
        strike=look.strike or bool(declared.get("strike")),
        colour="" if colour == WHITE else str(colour),
        font=str(declared.get("font", look.font)),
        size=look.size * Fraction(declared.get("size", 1)),
        voice=look.voice,
    )


def _runs(text: str, plain: Look, rules: dict[str, _Declared]) -> tuple[list[Run], list[str]]:
    """A cue's text's runs, and its tags the form does not hold."""
    runs: list[Run] = []
    left: list[str] = []
    nodes: list[tuple[str | None, Look]] = [
        (None, plain)
    ]  # the open ones, each its name and its look
    for tag, said in cast("list[tuple[str, str]]", _TOKEN.findall(text)):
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
            left += ["<time>"] if opened[:1].isdigit() else []  # a word's
            continue
        left += [f"<{opened}>"] if opened in {"ruby", "lang"} else []
        for ruled in filter(None, classes):
            node = _drawn(node, rules.get(ruled, {}))
            left += [] if ruled in rules else [f".{ruled}"]
        nodes.append((opened, node))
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


def _place(settings: str) -> tuple[int, list[str]]:
    """A cue's place by its ``line`` and ``align``; its other settings, named."""
    row, column = 0, 2  # the bottom, the centre
    left: list[str] = []
    for setting in settings.split():
        name, _, value = setting.partition(":")
        if name == "align":
            column = _COLUMNS.get(value, 2)
        elif name == "line" and (found := _LINE.fullmatch(value)):
            at = Fraction(found[1])
            if not found[2]:  # a line's number, below 0 from the last
                at = at * _HUNDRED / _ROWS + (_HUNDRED if at < 0 else 0)
            row = 2 if at < _THIRD else 1 if at < 2 * _THIRD else 0
        else:
            left.append(f"{name}:")
    return row * 3 + column, left
