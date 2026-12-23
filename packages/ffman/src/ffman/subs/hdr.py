"""An ASS script's colours for an HDR picture: its white at 203 nits, not the picture's peak.

libass draws sRGB's colours as the frame's own code values: on PQ, white would be 10,000 nits,
fifty times a page's. ITU-R BT.2408 puts graphics' white at 203 nits: 58% of PQ's signal, 75%
of HLG's (its table 1). Each colour is taken to light, sRGB's curve undone, and coded by the
picture's; its primaries kept as given, BT.709's in a BT.2020 frame: a little more vivid.
"""

import math
import re
from typing import Final

_WHITE: Final = 203 / 10_000  # nits, of PQ's peak (BT.2408)
_HLG_WHITE: Final = 0.2649616  # the light whose signal is 75% (BT.2100's curve below, undone)
# a style line's colours, each &HAABBGGRR, or an SSA's &HBBGGRR;
# an override's (\c, \1c to \4c): not an \alpha's
_STYLED: Final = re.compile(r"(&[Hh](?:[0-9A-Fa-f]{2})?)([0-9A-Fa-f]{6})\b")
_TAGGED: Final = re.compile(r"(\\[1-4]?c\s*&[Hh])([0-9A-Fa-f]{1,8})")
_PARTS: Final = re.compile(r"^Style:.*$|(?<!\\)\{[^}]*\}", re.MULTILINE)


def coded(script: str, transfer: str) -> str:
    """``script`` with each colour a style or an override names coded for ``transfer``."""

    def colour(m: re.Match[str]) -> str:
        blue, green, red = bytes.fromhex(m[2][-6:].zfill(6))
        return m[1] + "".join(f"{_coded(c, transfer):02X}" for c in (blue, green, red))

    def part(m: re.Match[str]) -> str:
        return (_STYLED if m[0].startswith("Style:") else _TAGGED).sub(colour, m[0])

    return _PARTS.sub(part, script)


def _coded(level: int, transfer: str) -> int:
    """An sRGB level, 0 to 255, as the transfer's."""
    v = level / 255
    light = v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4  # noqa: PLR2004 -- IEC 61966-2-1
    signal = _pq(light * _WHITE) if transfer == "smpte2084" else _hlg(light * _HLG_WHITE)
    return round(signal * 255)


def _pq(light: float) -> float:
    """SMPTE ST 2084's inverse curve: light, of 10,000 nits, to signal."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    y = math.pow(light, m1)
    return math.pow((c1 + c2 * y) / (1 + c3 * y), m2)


def _hlg(light: float) -> float:
    """BT.2100's HLG curve: scene light to signal, a root up to a twelfth, a logarithm above."""
    if light <= 1 / 12:
        return math.sqrt(3 * light)
    a = 0.17883277
    b = 1 - 4 * a
    return a * math.log(12 * light - b) + 0.5 - a * math.log(4 * a)
