r"""An event's text as libass draws it (``ass_parse.c``, 0.17.5): its style's look, its tags'.

A SubRip's too: ffmpeg's subrip decoder writes it as ASS (``markup.overridden``), of one plain style
of size 16. The tags read: ``\b \i \u \s``, ``\c`` (``\1c``), ``\fn``, ``\fs``, ``\an`` and ``\a``,
``\r``, ``\q`` and ``\p``, whose drawing is no text; any other is named, its effect not held.
"""

import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final, NamedTuple, cast

from subverter.colours import WHITE
from subverter.markup import overridden
from subverter.script import BLANKS, DEFAULT, NUMBER, lines, pieces, whole
from subverter.script import header as matched
from subverter.styled.form import BOTTOM, PLAIN, Look, Run, Styled
from subverter.transcript import Cue, Reading

__all__ = ["number", "reader", "ssa_place", "subrip"]

# libass's names, in the order it tries them: the first a tag opens with
_NAMES: Final = (
    "xbord|ybord|xshad|yshad|fax|fay|iclip|blur|fscx|fscy|fsc|fsp|fs|bord|move|frx|fry|frz|fr|fn"
    "|alpha|an|a|pos|fade|fad|org|t|clip|c|1c|2c|3c|4c|1a|2a|3a|4a|r|be|b|i|kt|kf|K|ko|k|shad|s|u"
    "|pbo|p|q|fe"
)
# a tag: its name, its value to the next, or in parentheses -- any tag within them their own
_TAG: Final = re.compile(rf"\\[ \t]*({_NAMES})([^\\(]*)(?:\(([^)]*)\)?)?")
_DECIMAL: Final = re.compile(r"[ \t]*([+-]?)([0-9]{0,9})(?:\.([0-9]{0,9}))?")
_HEX: Final = re.compile(r"[&H]*([0-9A-Fa-f]+)")  # ``parse_color_tag``
_STYLE_HEX: Final = re.compile(r"[ \t]*(?:&[Hh]|0[Xx])([0-9A-Fa-f]{1,8})")  # ``parse_int_header``
_WRAP: Final = re.compile(rf"WrapStyle:{NUMBER}", re.IGNORECASE)
_BREAKS: Final = 2  # the wrap style that ends a line at \n: another draws a space
_STAR: Final = "*"  # before a style's name: skipped
_WRAPS: Final = range(4)
_BOLD: Final = 600  # a weight's least that is bold (CSS's), libass taking one from 100
_LEAST_WEIGHT: Final = 100
_ESCAPES: Final = {"n": " ", "h": "\u00a0"}  # but \N, a break; \{ and \} themselves
_INT32: Final = 0x7FFFFFFF  # past it libass's number stops: \c&H80FF00FF&, white
_STEP: Final = 10  # \fs+1: a tenth larger
_SUBRIP_SIZE: Final = 16  # ffmpeg's own style's (``ASS_DEFAULT_FONT_SIZE``), a <font size>'s scale
_SWITCHES: Final = {"b": "bold", "i": "italic", "u": "underline", "s": "strike"}
# SSA's places, and \a's: 1 to 3 the bottom, 5 to 7 the top, 9 to 11 the middle; a 4 or an 8 a 5
_KEYPAD: Final = {place: place for place in range(1, 10)}
_LEGACY: Final = {1: 1, 2: 2, 3: 3, 4: 7, 5: 7, 6: 8, 7: 9, 8: 7, 9: 4, 10: 5, 11: 6}
_SSA_QUIRKS: Final = {4: 11, 8: 3}  # an SSA style's, by VSFilter (``process_style``)


@dataclass(frozen=True, slots=True)
class _Style:
    """A style as the form holds it."""

    look: Look = PLAIN
    place: int = BOTTOM


class _Sheet(NamedTuple):
    """A script's styles by their names; the font and size that are its own; its wrap style."""

    styles: Mapping[str, _Style]
    font: str
    size: Fraction
    wrap: int = 0


_SUBRIP: Final = _Sheet({"": _Style()}, "", Fraction(_SUBRIP_SIZE))


def subrip(cue: Cue) -> Styled:
    """A SubRip's text; its coordinates, whose frame it does not give, named."""
    found = _read(overridden(cue.text), "", _SUBRIP)
    return found._replace(left=(*found.left, *(["X1:"] if cue.settings else [])))


def reader(reading: Reading) -> Callable[[Cue], Styled]:
    """How an ASS's cues are read: its styles', each against the one most of its cues have.

    That style's font and size are the file's own, no look: a script says both for every event,
    where another format says neither. A colour, a weight and a place are every style's own.
    """
    raw, wrap = _header(reading.header)
    named = Counter(_lookup(cue.event.style, raw) for cue in reading.cues if cue.event)
    common = raw[max(named, key=named.__getitem__, default="Default")]
    main = _size(common) or Fraction(DEFAULT["fontsize"])
    font = common["fontname"]
    styles = {name: _style(fields, font, main) for name, fields in raw.items()}
    sheet = _Sheet(styles, font, main, wrap)

    def read(cue: Cue) -> Styled:
        event = cue.event
        name = _lookup(event.style, raw) if event else "Default"
        found = _read(cue.text, name, sheet)
        if event is None:
            return found
        beside = {
            "layer": whole(event.layer),
            "margins": any(map(whole, event.margins)),
            "effect": event.effect,
        }
        return found._replace(left=(*found.left, *(key for key, value in beside.items() if value)))

    return read


def _header(header: tuple[str, ...]) -> tuple[dict[str, dict[str, str]], int]:
    """A script's styles, each field libass's own where none is given; its wrap style."""
    styles = {"Default": dict(DEFAULT)}
    wrap = 0
    for line in lines("\n".join(header)):
        if line.fields is not None:
            fields = DEFAULT | line.fields
            if line.section == "v4 styles":
                fields["alignment"] = str(ssa_place(whole(fields["alignment"])))
            styles[_named(fields.get("name", ""))] = fields
        elif line.section == "script info" and (found := _WRAP.match(matched(line.text))):
            wrap = int(found[1])
    return styles, wrap


def ssa_place(place: int) -> int:
    """An SSA style's place as a keypad's; bottom centre for none."""
    return _LEGACY.get(_SSA_QUIRKS.get(place, place), BOTTOM)


def number(value: str) -> int:
    """A style's colour (``parse_int_header``): ``&H`` or ``0x`` and hexadecimal, or decimal."""
    found = _STYLE_HEX.match(value)
    return int(found[1], 16) if found else whole(value)


def _named(name: str) -> str:
    """A style's name as libass keeps and seeks it: ``Default`` in any case, or none."""
    name = name.lstrip(_STAR)
    return "Default" if name.lower() in {"", "default"} else name


def _lookup(name: str, styles: Mapping[str, object]) -> str:
    """The style libass finds by ``name`` (``ass_lookup_style``)."""
    name = _named(name)
    return name if name in styles else "Default"


def _size(fields: dict[str, str]) -> Fraction:
    return _decimal(fields["fontsize"])[1]


def _style(fields: dict[str, str], font: str, main: Fraction) -> _Style:
    size = _size(fields) or main
    place = whole(fields["alignment"])
    bold, italic, underline, strike = (
        key in fields and whole(fields[key]) != 0
        for key in ("bold", "italic", "underline", "strikeout")
    )
    look = Look(
        bold,
        italic,
        underline,
        strike,
        colour=_colour(number(fields["primarycolour"])),
        font=_font(fields["fontname"], font),
        size=size / main,
    )
    return _Style(look, _KEYPAD.get(place, BOTTOM))


def _font(name: str, own: str) -> str:
    return "" if name == own else name.removeprefix("@")  # @: its vertical form


def _colour(value: int) -> str:
    """``&HAABBGGRR`` as ``#rrggbb``, its alpha read past; white as none."""
    red, green, blue = (value >> shift & 0xFF for shift in (0, 8, 16))
    found = f"#{red:02x}{green:02x}{blue:02x}"
    return "" if found == WHITE else found


def _decimal(value: str) -> tuple[str, Fraction]:
    """A number as C's ``strtod`` begins one: its sign, and its size."""
    sign, whole, fraction = cast("re.Match[str]", _DECIMAL.match(value)).groups()  # any text's
    return sign, Fraction(f"{whole or 0}.{fraction or 0}")


def _read(text: str, own: str, sheet: _Sheet) -> Styled:
    """An event's text, its style ``own``."""
    state = _State(sheet.styles[own], sheet)
    runs: list[Run] = []
    for kind, piece in pieces(text):
        if kind == "{":
            state.block(piece)
        elif not state.drawing:
            breaks = kind and (piece == "N" or (piece == "n" and state.wrap == _BREAKS))
            shown = "\n" if breaks else _ESCAPES.get(piece, piece) if kind else piece
            runs.append(Run(shown, state.look))
    return Styled(tuple(runs), state.place, tuple(dict.fromkeys(state.left)))


class _State:
    """What an event's tags have set, read left to right."""

    def __init__(self, own: _Style, sheet: _Sheet) -> None:
        self._sheet: _Sheet = sheet
        self._own: _Style = own
        self._style: _Style = own  # the one \r returned to last
        self._placed: bool = False
        self.wrap: int = sheet.wrap
        self.look: Look = own.look
        self.place: int = own.place
        self.drawing: bool = False
        self.left: list[str] = []

    def block(self, tags: str) -> None:
        """A block's tags."""
        for name, bare, inside in cast("list[tuple[str, str, str]]", _TAG.findall(tags)):
            self._tag(name, (inside or bare).strip(BLANKS))

    def _tag(self, name: str, value: str) -> None:
        number = whole(value)
        style = self._style
        match name:
            case "b" | "i" | "u" | "s":
                self._switch(name, value, number)
            case "c" | "1c":
                self.look = replace(self.look, colour=self._colour(value))
            case "fn":
                font = style.look.font if value in {"", "0"} else _font(value, self._sheet.font)
                self.look = replace(self.look, font=font)
            case "fs":
                self.look = replace(self.look, size=self._size(value))
            case "an" | "a":
                places = _KEYPAD if name == "an" else _LEGACY
                self.place = self.place if self._placed else places.get(number, style.place)
                self._placed = True  # the first alone
            case "r":
                self._style = self._sheet.styles.get(value, self._own)
                self.look = self._style.look
            case "p":
                self.drawing = number > 0
                self.left += ["\\p"] if self.drawing else []
            case "q":
                self.wrap = number if value and number in _WRAPS else self._sheet.wrap
            case _:
                self.left.append(f"\\{name}")

    def _switch(self, name: str, value: str, number: int) -> None:
        field = _SWITCHES[name]
        if value and number in {0, 1}:
            on = number == 1
        elif name == "b" and number >= _LEAST_WEIGHT:
            on = number >= _BOLD
        else:  # none libass takes: the style's own
            on = cast("bool", getattr(self._style.look, field))
        self.look = replace(self.look, **{field: on})

    def _colour(self, value: str) -> str:
        found = _HEX.match(value)
        if not value:
            return self._style.look.colour
        return _colour(min(int(found[1], 16), _INT32) if found else 0)

    def _size(self, value: str) -> Fraction:
        r"""``\fs``'s size, or with a sign its tenths more or less; the style's for none."""
        sign, size = _decimal(value)
        if sign:
            size = self.look.size * (1 + (-size if sign == "-" else size) / _STEP)
        else:
            size /= self._sheet.size
        return size if size > 0 else self._style.look.size
