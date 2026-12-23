r"""An ASS or SSA script's lines as libass reads them (``ass.c``, 0.17.5).

A line by its section, its word and its fields' names (``lines``); an event's times
(``centiseconds``, ``stamp``); its text's escapes, blocks and characters (``pieces``), its tags
(``tags``) and what of it is drawn (``shown``).
"""

import re
from collections.abc import Container, Iterator
from typing import Final, NamedTuple, cast

__all__ = [
    "BLANKS",
    "DEFAULT",
    "EVENT",
    "EVENT_NAMES",
    "NUMBER",
    "STYLES",
    "UNTYPED",
    "WRAP_STYLE",
    "Line",
    "Tag",
    "centiseconds",
    "declared",
    "header",
    "lines",
    "names",
    "number",
    "pieces",
    "reads",
    "shown",
    "sought",
    "stamp",
    "ssa_colour",
    "style_name",
    "switched",
    "tags",
    "typed",
    "whole",
]

BLANKS: Final = " \t"  # what libass skips about a name or a value, no other space
_BOM: Final = "\ufeff"
_LINE: Final = re.compile(r"([^\r\n]*)(\r\n|\r|\n|\Z)")
# libass's sections, by any case and prefix (``process_line``); any other leaves the last one
_SECTION: Final = re.compile(r"\[(script info|v4\+? styles|events|fonts)\]", re.IGNORECASE)
EVENT: Final = "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
EVENT_NAMES: Final = tuple(EVENT.lower().split(", "))  # an SSA's first is Marked: read as no layer
STYLES: Final = {  # each type's fields (``ass_style_format``, ``ssa_style_format``)
    "V4+ Styles": (
        "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
    ),
    "V4 Styles": (
        "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, "
        "Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, "
        "AlphaLevel, Encoding"
    ),
}
# libass's own Default, an event's of no style known (``set_default_style``)
DEFAULT: Final = {
    "fontname": "Arial",
    "fontsize": "18",
    "primarycolour": "&H00FFFFFF",
    "secondarycolour": "&H0000FFFF",
    "backcolour": "&H80000000",
    "scalex": "100",
    "scaley": "100",
    "borderstyle": "1",
    "outline": "2",
    "shadow": "3",
    "alignment": "2",
    "marginl": "20",
    "marginr": "20",
    "marginv": "20",
    "alphalevel": "0",
    "encoding": "1",
}
# a style's fields its line does not say (``process_style``); any other, 0. An alignment of 0 is
# drawn bottom left (measured)
_UNSAID: Final = dict.fromkeys(DEFAULT, "0") | {
    "name": "Default",
    "fontname": "Arial",
    "scalex": "100",
    "scaley": "100",
    "alignment": "1",
}
_SCRIPT_TYPE: Final = re.compile(r"ScriptType:.*4\.00\+?[ \t]*")  # ``parse_script_type``
UNTYPED: Final = "no [V4+ Styles] or [V4 Styles] section, nor ScriptType v4.00+ or v4.00"
NUMBER: Final = r"[ \t]*([+-]?[0-9]{1,9})"  # ``%d``: nine digits, an int's
WRAP_STYLE: Final = re.compile(rf"WrapStyle:{NUMBER}")
_LEAST_WEIGHT: Final = 100  # libass's least of ``\b`` but 0 and 1
_BOLD: Final = 600  # a weight's least that is bold (CSS's)
# ``parse_int_header``: ``&H`` or ``0x`` and hexadecimal, or decimal, modulo 2 ** 32 (its digits
# to Python's own most)
_INTEGER: Final = re.compile(
    r"(?:&h|0x)[ \t]*([+-]?)(?:0x)?([0-9a-f]+)|[ \t]*([+-]?)([0-9]{1,4300})", re.IGNORECASE
)
_HALF: Final = 1 << 31  # an int's, of 32 bits
_TIME: Final = re.compile(rf"{NUMBER}:{NUMBER}:{NUMBER}\.{NUMBER}")  # ``string2timecode``
_CUT_TIME: Final = re.compile(r"[ \t]*[0-9]{1,9}(?::[0-9]{1,9}){2}")  # a comma took its fraction
_FRACTION: Final = re.compile(r"[0-9]{1,3}")
_PIECE: Final = re.compile(r"\\([Nnh{}])|\{([^}]*)\}|([^\\{]+|.)", re.DOTALL)
_UNCLOSED: Final = re.compile(r"\\([Nnh{}])|(?!)()|([^\\]+|.)", re.DOTALL)  # no "}": no block
# libass's names, in the order it tries them: the first a tag opens with
_NAMES: Final = (
    "xbord|ybord|xshad|yshad|fax|fay|iclip|blur|fscx|fscy|fsc|fsp|fs|bord|move|frx|fry|frz|fr|fn"
    "|alpha|an|a|pos|fade|fad|org|t|clip|c|1c|2c|3c|4c|1a|2a|3a|4a|r|be|b|i|kt|kf|K|ko|k|shad|s|u"
    "|pbo|p|q|fe"
)
_MOVE: Final = r"(?P<move>\\[ \t]*t[^\\(]*\([^\\)]*(?=\\))"  # a \t, to the first tag in it
# a tag: its name, or one of none's first character; its value to the next, or in parentheses --
# any tag within them their own
_TAG: Final = re.compile(rf"{_MOVE}|\\[ \t]*(?:({_NAMES})|[^\\(])([^\\(]*)(?:\(([^)]*)\)?)?")
_WRAPS: Final = range(4)
_BREAKS: Final = 2  # the wrap style that ends a line at \n: another draws a space
_ESCAPES: Final = {"n": " ", "h": "\u00a0"}  # but \N, a break; \{ and \} themselves
# the lines libass reads in [Script Info] (``process_info_line``)
_INFO: Final = (
    "PlayResX:",
    "PlayResY:",
    "LayoutResX:",
    "LayoutResY:",
    "Timer:",
    "WrapStyle:",
    "ScaledBorderAndShadow:",
    "Kerning:",
    "YCbCr Matrix:",
    "Language:",
    "ScriptType:",
)


class Line(NamedTuple):
    """A line, by libass: the section it is read in, its word, its fields by their names."""

    text: str
    end: str
    section: str  # lower-cased
    word: str = ""  # before its ":", where its section reads one
    fields: dict[str, str] | None = None  # None: none read
    alike: bool = True  # in the standard order: ffmpeg reads the same fields
    comma: bool = False


def lines(text: str, *, muxed: bool = False) -> Iterator[Line]:
    """Each line as libass reads it, a comma before a time's fraction made its point.

    ``muxed``: a Matroska track's, copied out by ffmpeg: its events in the standard order,
    whatever its header's Format says (``assenc.c``).
    """
    section = ""
    formats = {"events": EVENT_NAMES, "v4+ styles": names(STYLES["V4+ Styles"])}
    formats["v4 styles"] = names(STYLES["V4 Styles"])
    alike = True
    for found in _LINE.finditer(text):
        line, end = found[1], found[2]
        read = header(line)
        if opened := _SECTION.match(read):
            section = opened[1].lower()
            yield Line(line, end, section, "[")
            continue
        word, colon, rest = read.partition(":")
        known = {"events": ("Format", "Dialogue", "Comment")}.get(section, ("Format", "Style"))
        if not colon or section not in formats or word not in known:
            stray = "Dialogue" if read.startswith("Dialogue:") else ""
            yield Line(line, end, section, stray)
            continue
        if word == "Format":
            if not (muxed and section == "events"):
                formats[section] = names(rest)
            if section == "events":
                alike = formats[section][1:] == EVENT_NAMES[1:]
            yield Line(line, end, section, word, alike=alike)
            continue
        if section != "events":
            yield Line(line, end, section, word, _style_values(formats[section], rest))
            continue
        values = _event_values(formats[section], rest.lstrip(BLANKS))
        if values is None:
            yield Line(line, end, section, word)
            continue
        if values.comma:
            line = f"{word}: {','.join(values.raw)}"
        yield Line(line, end, section, word, values.fields, alike, values.comma)


def reads(section: str, line: str) -> bool:
    """Whether libass, in ``section``, takes anything of a ``line`` that opens none."""
    said = header(line)
    if section == "fonts":  # a font's name, else its data
        return said != ""
    return said.startswith(_INFO if section == "script info" else ("Format:", "Style:"))


def typed(text: str) -> bool:
    """Whether libass takes ``text`` for a script: a styles section, or a type it knows."""
    return any(
        line.section.endswith("styles")
        or (line.section == "script info" and _SCRIPT_TYPE.fullmatch(header(line.text)) is not None)
        for line in lines(text)
    )


def names(line: str) -> tuple[str, ...]:
    """A Format line's names, lower-cased; ``Actor`` is ``Name``."""
    found = (name.strip(BLANKS).lower() for name in line.split(","))
    return tuple("name" if name == "actor" else name for name in found)


class _Values(NamedTuple):
    """A line's values: by their fields' names, and in their own order."""

    fields: dict[str, str]
    raw: list[str]
    comma: bool = False  # a time's comma, made its point


def _event_values(names: tuple[str, ...], rest: str) -> _Values | None:
    """An event's values by the Format's ``names``, up to its text, the rest of the line.

    None where the line ends before its text, or the Format names none: no event
    (``process_event_tail``).
    """
    fields: dict[str, str] = {}
    raw: list[str] = []
    comma = False
    at, end = 0, len(rest.rstrip(BLANKS))
    for name in names:
        if name == "text":
            fields[name] = rest[at:].rstrip(BLANKS)
            return _Values(fields, [*raw, rest[at:]], comma)
        if at >= end:
            return None
        value, at = _value(rest, at)
        if name in ("start", "end") and _CUT_TIME.fullmatch(value):
            fraction, after = _value(rest, at)
            if _FRACTION.fullmatch(fraction):
                value, at, comma = f"{value}.{fraction}", after, True
        fields[name] = value.lstrip(BLANKS)
        raw.append(value)
    return None


def _value(text: str, at: int) -> tuple[str, int]:
    """The value at ``at``, to its comma or the end; where the next begins."""
    end = text.find(",", at)
    end = len(text) if end < 0 else end
    return text[at:end], end + 1


def _style_values(names: tuple[str, ...], rest: str) -> dict[str, str]:
    """A style's values by the Format's ``names``: those the line holds (``process_style``)."""
    values = (value.lstrip(BLANKS) for value in rest.split(","))
    return {name: value for name, value in zip(names, values, strict=False) if value}


def declared(fields: dict[str, str]) -> dict[str, str]:
    """A ``Style:`` line's fields, each it does not say as libass has it: none of ``DEFAULT``'s."""
    return _UNSAID | fields


def style_name(name: str) -> str:
    """A style's name as libass keeps it; one of none, ``Default``."""
    return name.lstrip("*") or "Default"


def sought(name: str, styles: Container[str]) -> str:
    """The style of ``styles`` libass finds by an event's ``name`` (``ass_lookup_style``)."""
    name = name.lstrip("*")
    return name if name in styles and name.lower() != "default" else "Default"


def ssa_colour(fields: dict[str, str], name: str) -> int:
    """An SSA style's colour as an ASS's, its alpha the ``AlphaLevel``'s (``process_style``)."""
    alpha = min(max(number(fields["alphalevel"]), 0), 0xFF)
    return alpha << 24 | number(fields[name]) & 0xFFFFFF


def number(value: str) -> int:
    """A style's number (``_INTEGER``), of 32 bits and a sign; 0 for none."""
    found = _INTEGER.match(value)
    if found is None:
        return 0
    size = int(found[2], 16) if found[2] else int(found[4])
    size = -size if "-" in (found[1], found[3]) else size
    return (size + _HALF) % (2 * _HALF) - _HALF


def centiseconds(value: str) -> int:
    """A time in centiseconds, 0 for one libass cannot read ("Bad timestamp")."""
    found = _TIME.match(value)
    if found is None:
        return 0
    hours, minutes, seconds, rest = map(int, found.groups())
    return max(((hours * 60 + minutes) * 60 + seconds) * 100 + rest, 0)


def stamp(cs: int) -> str:
    """A time of ``cs`` centiseconds as a script writes it: ``h:mm:ss.cc``."""
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def header(line: str) -> str:
    """A line as libass matches it: a BOM and spaces first skipped."""
    return line.lstrip(_BOM).lstrip(BLANKS)


def whole(value: str) -> int:
    """A tag's number as libass reads one: its digits first, else 0."""
    found = re.match(NUMBER, value)
    return int(found[1]) if found is not None else 0


def switched(name: str, value: str) -> bool | None:
    r"""Whether a ``\b``, ``\i``, ``\u`` or ``\s`` of ``value`` is on; None: as its style has it.

    A ``\b``'s weight, from 100, a switch: on where it is bold.
    """
    count = whole(value)
    if value and count in {0, 1}:
        return count == 1
    return count >= _BOLD if name == "b" and count >= _LEAST_WEIGHT else None


def pieces(text: str) -> Iterator[tuple[str, str]]:
    r"""An event's text as libass reads it: ``("\\", "N")``, ``("{", block)`` or ``("", text)``.

    A ``{`` opens a block only before a ``}``.
    """
    cut = text.rfind("}") + 1
    for part, pattern in ((text[:cut], _PIECE), (text[cut:], _UNCLOSED)):
        for found in pattern.finditer(part):
            escape, block, plain = found.groups()
            yield ("\\", escape) if escape else ("{", block) if plain is None else ("", plain)


class Tag(NamedTuple):
    r"""An override tag, its value, whether in a ``\t``; its block's characters from and to."""

    name: str
    value: str
    moved: bool
    start: int
    end: int  # the next tag's


def tags(block: str) -> Iterator[Tag]:
    r"""A block's tags, each its value; one in a ``\t``, to the first ``)`` after it, ``moved``."""
    moved = False
    for tag in _TAG.finditer(block):
        if tag["move"]:
            yield Tag("t", "", moved, *tag.span())
            moved = True
            continue
        _, name, bare, inside = cast("tuple[None, str | None, str, str | None]", tag.groups())
        if name:  # its first argument, a parenthesis' before its own: its end's blanks off
            first = (inside or "").partition(",")[0].strip(BLANKS)
            value = first or (bare.partition(")")[0] if moved else bare).rstrip(BLANKS)
            after = block.find("\\", tag.end())
            yield Tag(name, value, moved, tag.start(), len(block) if after < 0 else after)
        moved = moved and ")" not in tag[0]


def shown(text: str, wrap: int = 0) -> Iterator[tuple[str, str]]:
    r"""What of an event's text is drawn: ``("{", block)``, or ``("", characters)``.

    Its escapes read, ``\n`` a break in the ``wrap`` style 2 alone, the script's or a ``\q``'s; a
    drawing (``\p``) no text.
    """
    own, is_drawing = wrap, False
    for kind, piece in pieces(text):
        if kind == "{":
            for tag in tags(piece):
                count = whole(tag.value)
                if tag.name == "p":
                    is_drawing = count > 0
                elif tag.name == "q":
                    wrap = count if tag.value and count in _WRAPS else own
            yield kind, piece
        elif not is_drawing:
            breaks = kind and (piece == "N" or (piece == "n" and wrap == _BREAKS))
            yield "", "\n" if breaks else _ESCAPES.get(piece, piece) if kind else piece
