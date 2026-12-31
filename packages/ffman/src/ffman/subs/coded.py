"""An ASS script's colours coded as its picture's: each a style or an override names, by a rule.

libass draws a colour's red, green and blue as they are written, as sRGB's. A picture whose light
(``hdr.py``) or matrix (``matrix.py``) is another's takes the script with its colours rewritten.
"""

import re
from collections.abc import Callable
from typing import Final

from subverter import script

type Levels = tuple[int, int, int]  # red, green and blue, 0 to 255
type Coding = Callable[[Levels], Levels]

# an override's colour (\c, \1c to \4c; not a \clip, nor an \alpha's), its & and H as given or
# none; and whether anything is said where no number is: black (libass's ``parse_color_tag``)
_TAGGED: Final = re.compile(
    r"(\\[ \t]*(?:[1-4]c|c(?!lip))[ \t(]*([&H]*)[ \t]*)([+-]?(?:0[xX])?[0-9A-Fa-f]+)?(?=([^\\})]?))"
)
_LEAST, _MOST = -(1 << 31), (1 << 31) - 1  # an int32's
_BLOCK: Final = re.compile(r"(?<!\\)\{[^}]*\}")
_BLACK: Final = (0, 0, 0)
_MATRIX: Final = "YCbCr Matrix:"
# no matrix but the frame's own, whatever the script says (vf_subtitles.c, ``ass_get_color_space``)
_OWN_MATRIX: Final = f"[Script Info]\n{_MATRIX} None\n\n"


def coded(text: str, coding: Coding, *, own_matrix: bool = False) -> str:
    """A script's ``text`` with each colour that is drawn as ``coding`` has it.

    libass's own too, where the script leaves one unsaid. ``own_matrix``: the matrix it says it was
    made for is not told: ffmpeg would draw by that, and by its range, not the frame's.
    """
    whole = coding(_BLACK) != _BLACK  # a colour left unsaid is libass's black: said
    written: list[str] = []
    formats = {section.lower(): script.names(names) for section, names in script.STYLES.items()}
    name, own = _default(text, coding)
    styled = True  # an event's Format names its style, else it is drawn in libass's own
    for line in script.lines(text):
        said = _BLOCK.sub(lambda m: _overridden(m[0], coding, whole=whole), line.text)
        word, colon, rest = said.partition(":")
        if line.word == "Format" and line.section == "events":
            styled = "style" in script.names(rest)
            said = said if styled else f"{word}{colon} Style,{rest}"
        elif line.word == "Format":
            formats[line.section] = script.names(rest)
            if whole and (more := _untold(line.section, formats[line.section])):
                said = f"{said},{','.join(more)}"
        elif line.word == "Style":
            names = formats[line.section]
            more = _untold(line.section, names) if whole else ()
            said = _style(line.text, names, more, coding, whole=whole)
        elif line.fields is not None and not styled:
            said = f"{word}{colon} {name},{rest}"
        elif own_matrix and script.header(line.text).startswith(_MATRIX):
            continue
        written += (said, line.end)
    return (_OWN_MATRIX if own_matrix else "") + own + "".join(written)


def _overridden(block: str, coding: Coding, *, whole: bool) -> str:
    """An override block, its colours coded; ``whole``: one of no number too."""

    def override(m: re.Match[str]) -> str:
        if not m[3] and not (whole and (m[2] or m[4])):  # none said: the style's own again
            return m[0]
        read = min(max(int(m[3] or "0", 16), _LEAST), _MOST)  # as mystrtoi32 bounds it
        return f"{m[1] if m[3] else m[1].rstrip()}{_colour(read, coding):06X}"

    return _TAGGED.sub(override, block)


def _untold(section: str, told: tuple[str, ...]) -> tuple[str, ...]:
    """A styles section's colours its Format does not name."""
    own = next(names for name, names in script.STYLES.items() if name.lower() == section)
    return tuple(n for n in script.names(own) if n.endswith("colour") and n not in told)


def _default(text: str, coding: Coding) -> tuple[str, str]:
    """Libass's own style, said where an event is drawn in it: the sections of it, before the rest.

    By the name ``Default``, for an event read before any style it finds; and by one the script has
    not, for the events whose Format names no style.
    """
    styles: set[str] = set()
    kind, missed, bare = "V4+ Styles", False, False
    for line in script.lines(text):
        if line.word == "[" and line.section == "v4 styles":
            kind = "V4 Styles"
        elif line.word == "Style" and line.fields is not None:
            styles.add(script.style_name(script.declared(line.fields)["name"]))
        elif line.word == "Dialogue" and line.section == "events" and line.fields is not None:
            name = line.fields.get("style")
            bare |= name is None
            missed |= name is not None and script.sought(name, styles) not in styles
    own = "Default"
    while own in styles:
        own += "_"
    names = script.names(script.STYLES[kind])
    told = ""
    wanted = {own: bare} | ({"Default": True} if missed else {})
    for name in (one for one, drawn in wanted.items() if drawn):
        values = (name, *(script.DEFAULT.get(field, "0") for field in names[1:]))
        style = _style(f"Style: {','.join(values)}", names, (), coding, whole=True)
        told += f"[{kind}]\nFormat: {script.STYLES[kind]}\n{style}\n\n"
    return own, told


def _style(
    line: str, names: tuple[str, ...], more: tuple[str, ...], coding: Coding, *, whole: bool
) -> str:
    """A ``Style:`` line, its colours by its Format's names: hexadecimal, or an SSA's decimal.

    ``whole``: each field its Format names is said, as libass has one that is not; and ``more``.
    """
    word, colon, rest = line.partition(":")
    values = rest.split(",")
    if whole:  # those past its Format's libass passes over
        unsaid, names = script.declared({}), names + more
        values = values[: len(names) - len(more)]
        values += (unsaid.get(name, "0") for name in names[len(values) :])
    for at, name in enumerate(names[: len(values)]):
        if name.endswith("colour") and (whole or values[at].strip()):
            blank, said = values[at][: -len(values[at].lstrip())], values[at].lstrip()
            value = script.number(said) & 0xFFFFFFFF
            values[at] = f"{blank}&H{value & 0xFF000000 | _colour(value, coding):08X}"
    return word + colon + ",".join(values)


def _colour(value: int, coding: Coding) -> int:
    """A colour, its blue, green and red the low bytes, coded; no alpha."""
    red, green, blue = coding((value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF))
    return blue << 16 | green << 8 | red
