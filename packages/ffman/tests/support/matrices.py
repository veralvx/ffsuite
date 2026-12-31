"""What a page's colour is in a matrix's codes: ITU-T H.273's equations (V4, 07/2024), in numpy.

Worked by their numbers, apart from ffman's own (subs/matrix.py).
"""

from typing import TYPE_CHECKING, Final, cast

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable

    from numpy.typing import NDArray

    from ffman.media.probe import Video

type Codes = NDArray[np.float64]

# those the ass filter has not, or has wrong, by ffmpeg's names
UNDRAWN: Final = (
    *("bt2020c", "smpte2085", "chroma-derived-nc", "chroma-derived-c"),
    *("ictcp", "ipt-c2", "ycgco-re", "ycgco-ro"),
)
PQ, HLG, SDR = "smpte2084", "arib-std-b67", "bt2020-10"
# table 2: red, green, blue and white
PRIMARIES: Final = {
    "bt709": ((0.64, 0.33), (0.3, 0.6), (0.15, 0.06), (0.3127, 0.329)),
    "bt470m": ((0.67, 0.33), (0.21, 0.71), (0.14, 0.08), (0.31, 0.316)),
    "bt470bg": ((0.64, 0.33), (0.29, 0.6), (0.15, 0.06), (0.3127, 0.329)),
    "smpte170m": ((0.63, 0.34), (0.31, 0.595), (0.155, 0.07), (0.3127, 0.329)),
    "smpte240m": ((0.63, 0.34), (0.31, 0.595), (0.155, 0.07), (0.3127, 0.329)),
    "film": ((0.681, 0.319), (0.243, 0.692), (0.145, 0.049), (0.31, 0.316)),
    "bt2020": ((0.708, 0.292), (0.17, 0.797), (0.131, 0.046), (0.3127, 0.329)),
    "smpte428": ((1.0, 0.0), (0.0, 1.0), (0.0, 0.0), (1 / 3, 1 / 3)),
    "smpte431": ((0.68, 0.32), (0.265, 0.69), (0.15, 0.06), (0.314, 0.351)),
    "smpte432": ((0.68, 0.32), (0.265, 0.69), (0.15, 0.06), (0.3127, 0.329)),
    "ebu3213": ((0.63, 0.34), (0.295, 0.605), (0.155, 0.077), (0.3127, 0.329)),
}


def _pq(light: Codes) -> Codes:
    low = light**0.1593017578125
    return ((0.8359375 + 18.8515625 * low) / (1 + 18.6875 * low)) ** 78.84375


def _hlg(light: Codes) -> Codes:
    above = 0.17883277 * np.log(np.maximum(12 * light - 0.28466892, 1e-9)) + 0.55991073
    return np.where(light <= 1 / 12, np.sqrt(3 * light), above)


def _sdr(light: Codes) -> Codes:
    above = 1.099296826809442 * light**0.45 - 0.099296826809442
    return np.where(light < 0.018053968510807, 4.5 * light, above)


CURVES: Final[dict[str, Callable[[Codes], Codes]]] = {PQ: _pq, HLG: _hlg, SDR: _sdr}
WHITES: Final = {PQ: 0.0203, HLG: 0.2649616}  # 203 nits (BT.2408)


def levelled(three: Codes) -> list[float]:
    """Three of them, as Python's."""
    return cast("list[float]", three.tolist())


def furthest(codes: Codes, wanted: Codes | float) -> float:
    """The most any is off what is wanted."""
    return float(cast("np.float64", np.abs(codes - wanted).max()))


def _shares(primaries: str) -> Codes:
    """What each primary adds to white's Y: their XYZ solved for it."""
    *corners, (x, y) = PRIMARIES[primaries]
    tall = np.array([[a, b, 1 - a - b] for a, b in corners]).T
    white = np.array([x / y, 1, (1 - x - y) / y])
    share: Codes = np.linalg.solve(tall, white)
    return cast("Codes", share * tall[1])


def wanted(colour: tuple[int, int, int], told: Video, bits: int) -> Codes:
    """The luma and the chromas of ``colour``, unrounded, as codes."""
    matrix, transfer = told.color_space or "", told.color_transfer or ""
    full, curve = told.color_range == "pc", CURVES[transfer]
    levels = np.array(colour) / 255
    if transfer in WHITES:
        page = np.where(levels <= 0.04045, levels / 12.92, ((levels + 0.055) / 1.055) ** 2.4)
        light = page * WHITES[transfer]
        coded = curve(light)
    else:
        coded = levels
        above = ((levels + 0.099296826809442) / 1.099296826809442) ** (1 / 0.45)
        light = np.where(levels < 0.081242858298635, levels / 4.5, above)
    middle = 1 << (bits - 1)
    if matrix.startswith("ycgco"):
        own = bits - (2 if matrix == "ycgco-re" else 1)
        step = 2.0 ** (own - 8)
        scale, foot = ((1 << own) - 1, 0.0) if full else (219 * step, 16 * step)
        red, green, blue = (level * scale + foot for level in levelled(coded))
        half = blue + (red - blue) / 2
        return np.array([half + (green - half) / 2, green - half + middle, red - blue + middle])
    if matrix == "smpte2085":
        red, y, blue = levelled(coded)
        three = np.array([y, (0.986566 * blue - y) / 2, (red - 0.991902 * y) / 2])
    elif matrix in {"ictcp", "ipt-c2"}:
        cones = [[1688, 2146, 262], [683, 2951, 462], [99, 309, 3688]]
        rows = [[2048, 2048, 0], [6610, -13613, 7003], [17933, -17390, -543]]
        if transfer == HLG:
            rows = [[2048, 2048, 0], [3625, -7465, 3840], [9500, -9212, -288]]
        if matrix == "ipt-c2":
            cones = [[1747, 2169, 180], [673, 3029, 394], [50, 207, 3839]]
            rows = [[1638, 1638, 820], [18248, -19870, 1622], [3300, 1463, -4763]]
        three = np.array(rows) @ curve(np.array(cones) @ light / 4096) / 4096
    else:
        shares = _shares(told.color_primaries or "bt709")
        if matrix == "bt2020c":
            shares = np.array([0.2627, 0.678, 0.0593])
        # its luma: the signals' by their shares, or the signal of the lights' own
        weighed = np.sum(shares * (coded if matrix.endswith("-nc") else light), keepdims=True)
        y = weighed if matrix.endswith("-nc") else curve(weighed)
        gained = coded - y
        most = np.where(gained <= 0, curve(1 - shares), 1 - curve(shares))
        most = 1 - shares if matrix.endswith("-nc") else most
        three = np.concatenate([y, gained[[2, 0]] / 2 / most[[2, 0]]])
    if full:
        return three * ((1 << bits) - 1) + np.array([0, middle, middle])
    return (np.array([219, 224, 224]) * three + np.array([16, 128, 128])) * 2.0 ** (bits - 8)
