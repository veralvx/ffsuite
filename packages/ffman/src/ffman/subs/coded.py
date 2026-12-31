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

# an override's colour (\c, \1c to \4c; not an \alpha's), its & and H as given or none
# (libass's ``parse_color_tag``)
_TAGGED: Final = re.compile(r"(\\[ \t]*[1-4]?c[ \t(]*[&H]*[ \t]*)([+-]?(?:0[xX])?[0-9A-Fa-f]+)")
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

    def override(m: re.Match[str]) -> str:
        read = min(max(int(m[2], 16), _LEAST), _MOST)  # as mystrtoi32 bounds it
        return f"{m[1]}{_colour(read, coding):06X}"

    def block(m: re.Match[str]) -> str:
        return _TAGGED.sub(override, m[0])

    written: list[str] = []
    whole = coding(_BLACK) != _BLACK  # a colour a style leaves out is libass's black: said
    formats = {section.lower(): script.names(names) for section, names in script.STYLES.items()}
    for line in script.lines(text):
        said = _BLOCK.sub(block, line.text)
        if line.word == "Format" and line.section in formats:
            formats[line.section] = script.names(line.text.partition(":")[2])
            if whole and (more := _untold(line.section, formats[line.section])):
                formats[line.section] += more
                said = f"{line.text},{','.join(more)}"
        elif line.word == "Style":
            said = _style(line.text, formats[line.section], coding, whole=whole)
        elif own_matrix and script.header(line.text).startswith(_MATRIX):
            continue
        written += (said, line.end)
    return (_OWN_MATRIX if own_matrix else "") + _default(text, coding) + "".join(written)


def _untold(section: str, told: tuple[str, ...]) -> tuple[str, ...]:
    """A styles section's colours its Format does not name."""
    own = next(names for name, names in script.STYLES.items() if name.lower() == section)
    return tuple(n for n in script.names(own) if n.endswith("colour") and n not in told)


def _default(text: str, coding: Coding) -> str:
    """Libass's own style, said, where an event is drawn in it: a section before the script's.

    An event's whose style is not found, in a script with no ``Default`` of its own.
    """
    styles: set[str] = set()
    kind = "V4+ Styles"
    for line in script.lines(text):
        if line.word == "[" and line.section == "v4 styles":
            kind = "V4 Styles"
        elif line.word == "Style" and line.fields is not None:
            styles.add(script.style_name(script.declared(line.fields)["name"]))
        elif (
            line.word == "Dialogue"
            and line.section == "events"
            and line.fields is not None
            and script.sought(line.fields.get("style", ""), styles) not in styles
        ):
            break
    else:
        return ""
    names = script.names(script.STYLES[kind])
    values = ("Default", *(script.DEFAULT.get(name, "0") for name in names[1:]))
    style = _style(f"Style: {','.join(values)}", names, coding, whole=True)
    return f"[{kind}]\nFormat: {script.STYLES[kind]}\n{style}\n\n"


def _style(line: str, names: tuple[str, ...], coding: Coding, *, whole: bool) -> str:
    """A ``Style:`` line, its colours by its Format's names: hexadecimal, or an SSA's decimal.

    ``whole``: each field its Format names is said, as libass has one that is not.
    """
    word, colon, rest = line.partition(":")
    values = rest.split(",")
    if whole:
        unsaid = script.declared({})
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
