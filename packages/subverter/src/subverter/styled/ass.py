r"""An event's text as libass draws it (``ass_parse.c``, 0.17.5): its style's look, its tags'.

A SubRip's too: ffmpeg's subrip decoder writes it as ASS (``markup.overridden``), of one plain style
of size 16. The tags read: ``\b \i \u \s``, ``\c`` (``\1c``), ``\fn``, ``\fs``, ``\an`` and ``\a``,
``\r``, ``\q`` and ``\p``, whose drawing is no text; any other is named, its effect not held
-- karaoke's its words' times (``sung``).
"""

import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final, NamedTuple, cast

from subverter.colours import WHITE
from subverter.markup import overridden
from subverter.script import (
    BLANKS,
    DEFAULT,
    NUMBER,
    declared,
    lines,
    number,
    pieces,
    sought,
    style_name,
    whole,
)
from subverter.script import header as matched
from subverter.styled.form import BOTTOM, COMMENT, PLAIN, Look, Run, Styled, face, sized
from subverter.transcript import Cue, Reading

__all__ = ["reader", "ssa_place", "subrip", "sung", "unsung"]

# libass's names, in the order it tries them: the first a tag opens with
_NAMES: Final = (
    "xbord|ybord|xshad|yshad|fax|fay|iclip|blur|fscx|fscy|fsc|fsp|fs|bord|move|frx|fry|frz|fr|fn"
    "|alpha|an|a|pos|fade|fad|org|t|clip|c|1c|2c|3c|4c|1a|2a|3a|4a|r|be|b|i|kt|kf|K|ko|k|shad|s|u"
    "|pbo|p|q|fe"
)
_EFFECTS: Final = {"k": "k", "kf": "kf", "K": "kf", "ko": "ko"}
_SUNG: Final = re.compile(r"\\[ \t]*[kK][^\\()]*(?:\([^)]*\)?)?")  # a karaoke tag: no other's a k
_MOVELESS: Final = re.compile(r"\\[ \t]*t[ \t]*\([^\\()]*\)")  # a \t of no tag
# what a \t moves nothing of: libass applies it at once
_AT_ONCE: Final = frozenset(("b", "i", "u", "s", "fn", "an", "a", "r", "p", "q"))
_KARAOKE: Final = frozenset((*_EFFECTS, "kt"))
_SYLLABLE: Final = "100"  # a tag's cs of no number
_MOVE: Final = r"(?P<move>\\[ \t]*t[^\\(]*\([^\\)]*(?=\\))"  # a \t, to the first tag in it
# a tag: its name, or one of none's first character; its value to the next, or in parentheses --
# any tag within them their own
_TAG: Final = re.compile(rf"{_MOVE}|\\[ \t]*(?:({_NAMES})|[^\\(])([^\\(]*)(?:\(([^)]*)\)?)?")
_DECIMAL: Final = re.compile(
    r"[ \t]*([+-]?)([0-9]{0,9})(?:\.([0-9]{0,9}))?(?:(?<=[0-9.])[Ee]([+-]?[0-9]{1,3}))?"
)
_HEX: Final = re.compile(r"[&H]*[ \t]*(-?)(?:0[Xx])?([0-9A-Fa-f]+)")  # ``parse_color_tag``
_WRAP: Final = re.compile(rf"WrapStyle:{NUMBER}")
_BREAKS: Final = 2  # the wrap style that ends a line at \n: another draws a space
_WRAPS: Final = range(4)
_BOLD: Final = 600  # a weight's least that is bold (CSS's), libass taking one from 100
_LEAST_WEIGHT: Final = 100
_ESCAPES: Final = {"n": " ", "h": "\u00a0"}  # but \N, a break; \{ and \} themselves
_INT32: Final = 0x7FFFFFFF  # past it libass's number stops: \c&H80FF00FF&, white
_COLOUR: Final = 0xFFFFFF
_STEP: Final = 10  # \fs+1: a tenth larger
_SUBRIP_SIZE: Final = 16  # ffmpeg's own style's (``ASS_DEFAULT_FONT_SIZE``), a <font size>'s scale
_SWITCHES: Final = {"b": "bold", "i": "italic", "u": "underline", "s": "strike"}
# \a's places: 1 to 3 the bottom, 5 to 7 the top, 9 to 11 the middle; a 4 or an 8 a 5
_KEYPAD: Final = {place: place for place in range(1, 10)}
_TOP: Final = 4  # an SSA place's bits (``VALIGN_TOP``, ``VALIGN_CENTER``)
_MIDDLE: Final = 8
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
    named = Counter(sought(cue.event.style, raw) for cue in reading.cues if cue.event)
    common = raw[max(named, key=named.__getitem__, default="Default")]
    main = _size(common) or Fraction(DEFAULT["fontsize"])
    font = common["fontname"]
    styles = {name: _style(fields, font, main) for name, fields in raw.items()}
    sheet = _Sheet(styles, font, main, wrap)

    def read(cue: Cue) -> Styled:
        event = cue.event
        name = sought(event.style, raw) if event else "Default"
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


def sung(text: str) -> Iterator[tuple[int | None, str]]:
    r"""An event's text by its karaoke: where each syllable starts, ms from the event's; its text.

    A piece whose time is None goes on with the syllable before it. A syllable's end is given too,
    of an empty text, where the next starts later, and the last's.

    Counted as ``ass_process_karaoke_effects`` does (``_Karaoke``), but a syllable is one to its
    end: libass lights what follows a change of style or a line break in it at its end.
    """
    last = _Karaoke()
    shown = ""  # the kind of the syllable a text was last of
    begin = end = 0  # its times
    for kind, piece in pieces(text):
        if kind == "{":
            last.block(piece)
        elif not last.drawing:
            if not last.effect:
                last.after = 0
            elif last.length or last.effect != shown:
                if not shown or last.begin != begin:
                    if shown and end < last.begin:
                        yield end, ""
                    yield last.begin, ""
                shown, begin, end = last.effect, last.begin, last.after
            yield None, "\n" if kind and piece in {"N", "n"} else f"\\{piece}" if kind else piece
    if shown:
        yield end, ""


@dataclass(slots=True)
class _Karaoke:
    r"""An event's karaoke tags as libass counts them: each from where the one before ends.

    ``\kt`` is from its own time, of none where text of no syllable follows; a tag of no length, its
    kind the last's, begins no syllable.
    """

    begin: int = 0  # the last tag's times
    after: int = 0
    length: int = 0
    effect: str = ""  # its kind
    drawing: bool = False

    def block(self, block: str) -> None:
        for name, value in _set(block):
            if name == "p":
                self.drawing = whole(value) > 0
            elif name == "kt":
                self.begin = self.after = _ms(value)
                self.length = 0
            else:
                self.begin, self.length = self.after, _ms(value or _SYLLABLE)
                self.after += self.length
                self.effect = _EFFECTS[name]


def _set(block: str) -> Iterator[tuple[str, str]]:
    r"""A block's karaoke tags and ``\p``, each its value: a ``\t``'s too, for libass reads both."""
    for name, value, _ in _tags(block):
        if name == "p" or name in _KARAOKE:
            yield name, value


def _tags(block: str) -> Iterator[tuple[str, str, bool]]:
    r"""A block's tags, each its value, whether in a ``\t``, to the first ``)`` after it."""
    moved = False
    for tag in _TAG.finditer(block):
        if tag["move"]:
            yield "t", "", moved
            moved = True
            continue
        _, name, bare, inside = cast("tuple[None, str | None, str, str | None]", tag.groups())
        if name:  # its first argument, a parenthesis' before its own: its end's blanks off
            first = (inside or "").partition(",")[0].strip(BLANKS)
            value = first or (bare.partition(")")[0] if moved else bare).rstrip(BLANKS)
            yield name, value, moved
        moved = moved and ")" not in tag[0]


def _ms(value: str) -> int:
    """A karaoke tag's centiseconds in ms, truncated (``dtoi32``)."""
    sign, size = _decimal(value)
    return int(-size * 10 if sign == "-" else size * 10)


def unsung(text: str) -> str:
    """An event's text, as written, without its karaoke tags; no block left empty by it."""
    found: list[str] = []
    for kind, piece in pieces(text):
        if kind != "{":
            found.append(kind + piece)
            continue
        block, count = _SUNG.subn("", piece)
        if count:
            block = _MOVELESS.sub("", block)
        found.append("" if count and not block else f"{{{block}}}")
    return "".join(found)


def _header(header: tuple[str, ...]) -> tuple[dict[str, dict[str, str]], int]:
    """A script's styles, libass's own first; its wrap style."""
    styles = {"Default": dict(DEFAULT)}
    wrap = 0
    for line in lines("\n".join(header)):
        if line.fields is not None:
            fields = declared(line.fields)
            place = number(fields["alignment"])
            place = ssa_place(place) if line.section == "v4 styles" else _numpad(place)
            styles[style_name(fields["name"])] = fields | {"alignment": str(place)}
        elif line.section == "script info" and (found := _WRAP.match(matched(line.text))):
            wrap = int(found[1])
    return styles, wrap


def ssa_place(place: int) -> int:
    """An SSA style's place as a keypad's: its column two bits, its row the next two."""
    place = _SSA_QUIRKS.get(place, place)
    return ((place & 3) or 1) + {_TOP: 6, _MIDDLE: 3}.get(place & (_TOP | _MIDDLE), 0)


def _numpad(place: int) -> int:
    """An ASS style's place (``numpad2align``): past 9, the top's."""
    row, column = divmod(max(abs(place), 1) - 1, 3)
    return min(row, 2) * 3 + column + 1


def _size(fields: dict[str, str]) -> Fraction:
    return _decimal(fields["fontsize"])[1]


def _style(fields: dict[str, str], font: str, main: Fraction) -> _Style:
    size = _size(fields) or main
    bold, italic, underline, strike = (
        key in fields and number(fields[key]) != 0
        for key in ("bold", "italic", "underline", "strikeout")
    )
    look = Look(
        bold,
        italic,
        underline,
        strike,
        colour=_colour(number(fields["primarycolour"])),
        font=_font(fields["fontname"], font),
        size=sized(size / main),
    )
    return _Style(look, int(fields["alignment"]))


def _font(name: str, own: str) -> str:
    return "" if name == own else face(name.removeprefix("@"))  # @: its vertical form


def _colour(value: int) -> str:
    """``&HAABBGGRR`` as ``#rrggbb``, its alpha read past; white as none."""
    red, green, blue = (value >> shift & 0xFF for shift in (0, 8, 16))
    found = f"#{red:02x}{green:02x}{blue:02x}"
    return "" if found == WHITE else found


def _decimal(value: str) -> tuple[str, Fraction]:
    """A number as C's ``strtod`` begins one: its sign, and its size."""
    sign, whole, fraction, power = cast("re.Match[str]", _DECIMAL.match(value)).groups()  # any's
    return sign, Fraction(f"{whole or 0}.{fraction or 0}e{power or 0}")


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
        """A block's tags; what is before them, a comment, named ``COMMENT``."""
        if tags.partition("\\")[0].strip(BLANKS):
            self.left.append(COMMENT)
        for name, value, moved in _tags(tags):
            if not moved or name in _AT_ONCE:
                self._tag(name, value)

    def _tag(self, name: str, value: str) -> None:
        count = whole(value)
        style = self._style
        match name:
            case "b" | "i" | "u" | "s":
                self._switch(name, value, count)
            case "c" | "1c":
                self.look = replace(self.look, colour=self._colour(value))
            case "fn":
                value = value.lstrip(BLANKS)
                own = value in {"", "0"}
                font = style.look.font if own else _font(value, self._sheet.font)
                self.look = replace(self.look, font=font)
                self.left += [] if own or font or value == self._sheet.font else ["\\fn"]
            case "fs":
                self.look = replace(self.look, size=self._size(value))
            case "an" | "a":
                places = _KEYPAD if name == "an" else _LEGACY
                self.place = self.place if self._placed else places.get(count, style.place)
                self._placed = True  # the first alone
            case "r":
                self._style = self._sheet.styles.get(value, self._own)
                self.look = self._style.look
            case "p":
                self.drawing = count > 0
                self.left += ["\\p"] if self.drawing else []
            case "q":
                self.wrap = count if value and count in _WRAPS else self._sheet.wrap
            case _:
                self.left.append(f"\\{name}")

    def _switch(self, name: str, value: str, count: int) -> None:
        field = _SWITCHES[name]
        if value and count in {0, 1}:
            on = count == 1
        elif name == "b" and count >= _LEAST_WEIGHT:
            on = count >= _BOLD
        else:  # none libass takes: the style's own
            on = cast("bool", getattr(self._style.look, field))
        self.look = replace(self.look, **{field: on})

    def _colour(self, value: str) -> str:
        if not value:
            return self._style.look.colour
        found = _HEX.match(value)
        size = min(int(found[2], 16), _INT32) if found else 0
        return _colour((-size if found and found[1] else size) & _COLOUR)

    def _size(self, value: str) -> Fraction:
        r"""``\fs``'s size, or with a sign its tenths more or less; the style's for none."""
        sign, size = _decimal(value)
        if sign and value.startswith(sign):
            size = self.look.size * (1 + (-size if sign == "-" else size) / _STEP)
        else:
            size = (-size if sign == "-" else size) / self._sheet.size
        return sized(size) if size > 0 else self._style.look.size
