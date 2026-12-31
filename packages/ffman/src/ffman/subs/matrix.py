"""A script's colours as the codes of a matrix ``ass`` cannot draw in: its luma, its two chromas.

ffmpeg's draws by weights of red, green and blue alone, of a matrix it knows (drawutils.c, csp.c,
n9.0.2): it refuses the others, and draws BT.2020's constant luminance as if it were not. So the
picture's planes are drawn on as they are, called green, blue and red (``graph/script.py``), and
each of the script's colours is what its luma and chromas would be: ITU-T H.273's equations
(V4, 07/2024, 8.1 to 8.3), whose numbers are given here.
"""

import math
from collections.abc import Callable
from typing import Final

from ffman.graph.light import HDR
from ffman.graph.source import depth, full_range, undrawn
from ffman.media.probe import UNSAID, Video
from ffman.subs import hdr
from ffman.subs.coded import Coding, Levels

type _Three = tuple[float, float, float]  # red, green and blue's; or a luma and two chromas

# table 2: the chromaticities of green, blue, red and white, by ffmpeg's names
_D65, _C = (0.3127, 0.3290), (0.310, 0.316)
_BT709: Final = ((0.300, 0.600), (0.150, 0.060), (0.640, 0.330), _D65)
_ST170: Final = ((0.310, 0.595), (0.155, 0.070), (0.630, 0.340), _D65)
_PRIMARIES: Final = {
    "bt709": _BT709,
    "bt470m": ((0.21, 0.71), (0.14, 0.08), (0.67, 0.33), _C),
    "bt470bg": ((0.29, 0.60), (0.15, 0.06), (0.64, 0.33), _D65),
    "smpte170m": _ST170,
    "smpte240m": _ST170,
    "film": ((0.243, 0.692), (0.145, 0.049), (0.681, 0.319), _C),
    "bt2020": ((0.170, 0.797), (0.131, 0.046), (0.708, 0.292), _D65),
    "smpte428": ((0.0, 1.0), (0.0, 0.0), (1.0, 0.0), (1 / 3, 1 / 3)),
    "smpte431": ((0.265, 0.690), (0.150, 0.060), (0.680, 0.320), (0.314, 0.351)),
    "smpte432": ((0.265, 0.690), (0.150, 0.060), (0.680, 0.320), _D65),
    "ebu3213": ((0.295, 0.605), (0.155, 0.077), (0.630, 0.340), _D65),
}
_BT2020: Final = (0.2627, 0.0593)  # table 4, value 10: KR and KB
_KNEE, _GAIN = 0.018053968510807, 1.099296826809442  # BT.2020's curve, and BT.709's (table 3)
# equations 14 to 19 and 79 to 87, of 4096: light to the cones', and their signals to the three
_LMS: Final = {
    "ictcp": ((1688, 2146, 262), (683, 2951, 462), (99, 309, 3688)),
    "ipt-c2": ((1747, 2169, 180), (673, 3029, 394), (50, 207, 3839)),
}
_ICTCP: Final = ((2048, 2048, 0), (6610, -13613, 7003), (17933, -17390, -543))
_ICTCP_HLG: Final = ((2048, 2048, 0), (3625, -7465, 3840), (9500, -9212, -288))
_IPT: Final = ((1638, 1638, 820), (18248, -19870, 1622), (3300, 1463, -4763))
_LOSSLESS: Final = {"ycgco-re": 2, "ycgco-ro": 1}  # a component's bits over red's own (24, 25)


def coding(video: Video) -> Coding | None:
    """How a colour is coded for ``video``'s matrix; None where ``ass`` draws in it."""
    matrix = undrawn(video)
    if matrix is None:
        return None

    def coded(colour: Levels) -> Levels:
        most = (1 << depth(video)) - 1
        luma, blue, red = (
            round(min(max(code, 0), most) / most * 255) for code in _codes(colour, matrix, video)
        )
        return red, luma, blue  # planes of red, green and blue

    return coded


def _codes(colour: Levels, matrix: str, video: Video) -> _Three:
    """The colour's luma and chromas as the picture's codes (equations 23 to 38 and 58 to 61)."""
    bits, full = depth(video), full_range(video)
    centre = 1 << (bits - 1)
    if matrix in _LOSSLESS:
        own = bits - _LOSSLESS[matrix]
        most, black = ((1 << own) - 1, 0.0) if full else (219 * 2.0 ** (own - 8), 2.0 ** (own - 4))
        red, green, blue = _each(_lit(colour, video)[1], lambda signal: most * signal + black)
        between = (red + blue) / 2
        return (between + green) / 2, green - between + centre, red - blue + centre
    luma, of_blue, of_red = _signals(colour, matrix, video)
    if full:
        most = (1 << bits) - 1
        return most * luma, most * of_blue + centre, most * of_red + centre
    step = 1 << (bits - 8)
    return step * (219 * luma + 16), step * 224 * of_blue + centre, step * 224 * of_red + centre


def _lit(colour: Levels, video: Video) -> tuple[_Three, _Three]:
    """The colour's red, green and blue as the picture's light, and as its signals.

    An HDR one's as ``hdr`` codes them; another's its levels, whose light is BT.2020's curve's.
    """
    transfer = _transfer(video)
    if transfer in HDR:
        light = _each(colour, lambda level: hdr.light(level, transfer))
        return light, _each(light, _curve(video))
    signals = _each(colour, lambda level: level / 255)
    return _each(signals, _bt2020_light), signals


def _signals(colour: Levels, matrix: str, video: Video) -> _Three:
    """The colour's E'Y, E'PB and E'PR."""
    light, signals = _lit(colour, video)
    red, green, blue = signals
    if matrix == "smpte2085":  # 76 to 78
        return green, (0.986566 * blue - green) / 2, (red - 0.991902 * green) / 2
    signal = _curve(video)
    if matrix in _LMS:
        cones = _each(_product(_LMS[matrix], light), signal)
        if matrix == "ipt-c2":
            return _product(_IPT, cones)
        return _product(_ICTCP_HLG if video.color_transfer == "arib-std-b67" else _ICTCP, cones)
    of_red, of_blue = _BT2020 if matrix == "bt2020c" else _weights(video.color_primaries)
    weights = (of_red, 1 - of_red - of_blue, of_blue)
    if matrix == "chroma-derived-nc":  # 45 to 47
        luma = math.sumprod(weights, signals)
        return luma, (blue - luma) / (2 - 2 * of_blue), (red - luma) / (2 - 2 * of_red)
    luma = signal(math.sumprod(weights, light))  # 66 to 75

    def chroma(own: float, weight: float) -> float:
        most = signal(1 - weight) if own <= luma else 1 - signal(weight)
        return (own - luma) / (2 * most)

    return luma, chroma(blue, of_blue), chroma(red, of_red)


def _curve(video: Video) -> Callable[[float], float]:
    """What takes the picture's light to its signal: an HDR one's curve; any other's, BT.2020's."""
    transfer = _transfer(video)
    if transfer in HDR:
        return lambda light: hdr.signal(light, transfer)
    return _bt2020


def _transfer(video: Video) -> str:
    """The picture's transfer; unsaid, PQ on the matrices designed for it (table 4's 14 and 15)."""
    said = video.color_transfer
    if said is None or said in UNSAID:
        return "smpte2084" if video.color_space in _LMS else ""
    return said


def _bt2020(light: float) -> float:
    return 4.5 * light if light < _KNEE else _GAIN * light**0.45 - (_GAIN - 1)


def _bt2020_light(signal: float) -> float:
    light = signal / 4.5
    if light < _KNEE:
        return light
    return math.pow((signal + _GAIN - 1) / _GAIN, 1 / 0.45)


def _weights(primaries: str | None) -> tuple[float, float]:
    """KR and KB of the primaries (39 to 44): each one's share of white's Y. BT.709's, unsaid.

    By the triangles of their chromaticities: the equations' determinants, z being 1 - x - y.
    """
    corners = None if primaries is None else _PRIMARIES.get(primaries)
    green, blue, red, white = corners or _BT709
    whole = white[1] * _area(red, green, blue)
    return (
        red[1] * _area(white, green, blue) / whole,
        blue[1] * _area(red, green, white) / whole,
    )


def _area(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    """Twice a triangle's, by the way it turns."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])


def _each(three: tuple[float, float, float], do: Callable[[float], float]) -> _Three:
    a, b, c = three
    return do(a), do(b), do(c)


def _product(rows: tuple[tuple[int, int, int], ...], three: _Three) -> _Three:
    """The three by a matrix of 4096ths."""
    a, b, c = (math.sumprod(row, three) / 4096 for row in rows)
    return a, b, c
