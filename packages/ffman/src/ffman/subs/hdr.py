"""An ASS script's colours for an HDR picture: its white at 203 nits, not the picture's peak.

libass draws sRGB's colours as the frame's own code values: on PQ, white would be 10,000 nits,
fifty times a page's. ITU-R BT.2408 puts graphics' white at 203 nits: 58% of PQ's signal, 75%
of HLG's (its table 1). Each colour is taken to light, sRGB's curve undone, and coded by the
picture's; its primaries kept as given, BT.709's in a BT.2020 frame: a little more vivid.
"""

import math
import re
from typing import Final

from subverter import script

from ffman.graph.light import HLG, HLG_WHITE, PQ, WHITE
from ffman.subs.colorize import linear

# an override's colour (\c, \1c to \4c; not an \alpha's), its & and H as given or none
# (libass's ``parse_color_tag``)
_TAGGED: Final = re.compile(r"(\\[ \t]*[1-4]?c[ \t(]*[&H]*[ \t]*)([+-]?(?:0[xX])?[0-9A-Fa-f]+)")
_LEAST, _MOST = -(1 << 31), (1 << 31) - 1  # an int32's
_TWELFTH: Final = 1 / 12  # where BT.2100's HLG curve turns
_BLOCK: Final = re.compile(r"(?<!\\)\{[^}]*\}")


def coded(text: str, transfer: str) -> str:
    """A script's ``text`` with each colour a style or an override names coded for ``transfer``."""

    def override(m: re.Match[str]) -> str:
        read = min(max(int(m[2], 16), _LEAST), _MOST)  # as mystrtoi32 bounds it
        return f"{m[1]}{_colour(read, transfer):06X}"

    def block(m: re.Match[str]) -> str:
        return _TAGGED.sub(override, m[0])

    written: list[str] = []
    formats = {section.lower(): script.names(names) for section, names in script.STYLES.items()}
    for line in script.lines(text):
        said = _BLOCK.sub(block, line.text)
        if line.word == "Format" and line.section in formats:
            formats[line.section] = script.names(line.text.partition(":")[2])
        elif line.word == "Style":
            said = _style(line.text, formats[line.section], transfer)
        written += (said, line.end)
    return "".join(written)


def _style(line: str, names: tuple[str, ...], transfer: str) -> str:
    """A ``Style:`` line, its colours by its Format's names: hexadecimal, or an SSA's decimal."""
    word, colon, rest = line.partition(":")
    values = rest.split(",")
    for at, name in enumerate(names[: len(values)]):
        if name.endswith("colour") and values[at].strip():
            blank, said = values[at][: -len(values[at].lstrip())], values[at].lstrip()
            value = script.number(said) & 0xFFFFFFFF
            values[at] = f"{blank}&H{value & 0xFF000000 | _colour(value, transfer):08X}"
    return word + colon + ",".join(values)


def _colour(value: int, transfer: str) -> int:
    """A colour, its blue, green and red the low bytes, coded; no alpha."""
    return sum(_coded(value >> shift & 0xFF, transfer) << shift for shift in (0, 8, 16))


def _coded(level: int, transfer: str) -> int:
    """An sRGB level, 0 to 255, as the transfer's."""
    light = linear(level / 255)
    signal = _pq(light * WHITE) if transfer == "smpte2084" else _hlg(light * HLG_WHITE)
    return round(signal * 255)


def _pq(light: float) -> float:
    """SMPTE ST 2084's inverse curve: light, of 10,000 nits, to signal."""
    m1, m2, c1, c2, c3 = PQ
    y = math.pow(light, m1)
    return math.pow((c1 + c2 * y) / (1 + c3 * y), m2)


def _hlg(light: float) -> float:
    """BT.2100's HLG curve: scene light to signal, a root up to a twelfth, a logarithm above."""
    if light <= _TWELFTH:
        return math.sqrt(3 * light)
    a, b, c = HLG
    return a * math.log(12 * light - b) + c
