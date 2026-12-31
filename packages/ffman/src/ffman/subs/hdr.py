"""A script's colours for an HDR picture: its white at 203 nits, not the picture's peak.

libass draws sRGB's colours as the frame's own code values: on PQ, white would be 10,000 nits,
fifty times a page's. ITU-R BT.2408 puts graphics' white at 203 nits: 58% of PQ's signal, 75%
of HLG's (its table 1). Each colour is taken to light, sRGB's curve undone, and coded by the
picture's; its primaries kept as given, BT.709's in a BT.2020 frame: a little more vivid.
"""

import math
from typing import Final

from ffman.graph.light import HDR, HLG, HLG_WHITE, PQ, WHITE
from ffman.subs.coded import Coding, Levels
from ffman.subs.colorize import linear

_TWELFTH: Final = 1 / 12  # where BT.2100's HLG curve turns


def coding(transfer: str | None) -> Coding | None:
    """How a colour is coded for ``transfer``; None where it is as it is: not an HDR one."""
    if transfer is None or transfer not in HDR:
        return None
    curve = transfer

    def coded(colour: Levels) -> Levels:
        red, green, blue = (round(signal(light(c, curve), curve) * 255) for c in colour)
        return red, green, blue

    return coded


def light(level: float, transfer: str) -> float:
    """An sRGB level, 0 to 255, as the light the ``transfer``'s curve takes."""
    return linear(level / 255) * (WHITE if transfer == "smpte2084" else HLG_WHITE)


def signal(light: float, transfer: str) -> float:
    """``light`` by the ``transfer``'s curve."""
    return _pq(light) if transfer == "smpte2084" else _hlg(light)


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
