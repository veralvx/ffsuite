"""``--vfx vhs``: an NTSC tape played back and digitised (decisions.md: VHS).

Its bandwidth, each figure of the picture's height as shown, whatever its shape; its noise, made
apart, so that none is cut off at black or at a full colour; the head switching at its foot.
"""

import math
from fractions import Fraction
from itertools import groupby
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import STEPS, gaussian, with_profile
from ffman.graph.source import packed
from ffman.values import round_half_up

EFFECT: Final = Effect("vhs", Stage.TAPE, "a VHS tape: its bandwidth, noise and head switching")

# a line's picture, us (SMPTE 170M-2004, table 2: 63.556 less 1.5 and 9.2), 4 wide to 3 high
_LINE: Final = Fraction("52.856")
_LINES: Final = 480  # a frame's, digitised (BT.601)
_WIDE: Final = _LINE * 3 / 4  # the microseconds as wide as the picture is high

# -3 dB, across in MHz: luma's 2 (Beeching, Domestic Videocassette Recorders, p. 32); colour's
# between the 0.5 recorded (SMPTE 32M-1998, p. 11) and the 0.35 played (US 5465158)
_LUMA: Final = Fraction(2)
_COLOUR: Final = Fraction("0.4")
# a demodulator's noise rises with frequency: past the tape's de-emphasis (SMPTE 32M: 1.3 us, 4)
# and the luma's band, as fine as an even one to 3.3 MHz (one second moment)
_HISS: Final = Fraction("3.3")
# and down, in cycles of the picture: its lines' own, and a comb's mean of two lines of a field
_ROWS: Final = Fraction(_LINES, 2)
_COMBED: Final = Fraction(_LINES, 8)

# below the picture's range, rms: SP's luma (43 dB, of makers' 40 to 45); the colour's, chosen
_LUMA_NOISE: Final = Fraction(219) / Fraction(10 ** (43 / 20))
_COLOUR_NOISE: Final = Fraction(224) / Fraction(10 ** (40 / 20))
# noises of tables of their own, added: one's 5120 values hold some 80 grains of a 4K frame's
# colour, a sixth stronger or weaker by chance
_TABLES: Final = 4
# noise's, odd for no bias: -15 to 15, four less four in 8 bits
_STRENGTH: Final = 31
_CENTRE: Final = 0x8000  # a colour's none, in 16 bits

# the colour's lag, chosen: a 240th of a 4:3 line, 0.22 us; it is down the comb's half a line of a
# field, a line of the frame (US 4510530)
_LAG: Final = _LINE / 240
# head switching 6.5 lines of a field before the sync (IEC 774-1, 5.5.2: 5 to 8), its last 3 blank
_SWITCHED: Final = Fraction(7, _LINES)
# the lines after it late, a third less each: a capture's 76, 50 and 34 samples of 13.5 MHz, its two
# fields' mean (AV Artifact Atlas: SLV-779HF)
_LATE: Final = Fraction(76) / Fraction("13.5")
_SETTLED: Final = Fraction(2, 3)

_FURTHEST: Final = 255  # chromashift's
_GREY: Final = 0b0001  # gblur's planes
_COLOURED: Final = 0b0110
_ALPHA: Final = 0b1000


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """The picture through the tape, then its noise.

    A transparent picture's colours weigh by its alpha (``Frame.clear``), which goes as the luma.
    """
    clear = frame.clear
    limited = Filter("scale", (("out_range", "tv"),))  # the noise's levels are its
    held = "yuva444p16le" if clear else "yuv444p16le"
    named, own, hiss, noise, picture = (labels.new(n) for n in ("vq", "va", "vb", "vc", "vd"))
    deep = (*packed(frame.video), limited, Filter("format", (held,)))
    split = graph.then(*deep, Filter("split", ("3",))).end((named, own, hiss))
    made = _noise(Open((hiss,), (), split), frame, labels).end((noise,))
    taped = Open((own,), (), made)
    if clear:
        taped = taped.then(Filter("premultiply", (("inplace", "1"),)))
    taped = taped.then(*_blurred(frame, _LUMA, _ALPHA if clear else 0))
    taped = _switched(_lagged(taped, frame, labels), frame, labels)
    if clear:
        taped = taped.then(Filter("unpremultiply", (("inplace", "1"),)))
    added = Filter("blend", tuple((f"c{plane}_mode", "grainmerge") for plane in range(3)))
    played = Open((picture, noise), (added,), taped.end((picture,)))
    # vstack's frames say nothing of the source's: its colours' names, an image's profile
    return with_profile(played, Open((named,)), labels, held)


def _lagged(graph: Open, frame: Frame, labels: Labels) -> Open:
    """The colour late, across and down."""
    way = (
        ("h", min(_across(frame, _LAG), _FURTHEST)),
        ("v", round_half_up(Fraction(frame.height, _LINES))),
    )
    late = Filter("chromashift", tuple((f"c{c}{to}", str(by)) for to, by in way for c in "br"))
    if not frame.clear:
        return graph.then(late)
    # chromashift leaves an alpha unwritten (vf_chromashift.c, n9.0.2): the picture's own
    own, colour, moved = (labels.new(n) for n in ("vm", "vn", "vo"))
    chains = (
        *graph.then(Filter("split")).end((own, colour)),
        Chain((Filter("format", ("yuv444p16le",)), late), (colour,), (moved,)),
    )
    planes = tuple((f"map{n}{of}", at) for n in (1, 2) for of, at in (("s", "1"), ("p", str(n))))
    kept = (("map3p", "3"), ("format", "yuva444p16le"))
    return Open((own, moved), (Filter("mergeplanes", (*planes, *kept)),), chains)


def _across(frame: Frame, time: Fraction) -> int:
    """The columns the tape plays in ``time`` us, of those there are."""
    return min(round_half_up(time / _WIDE * frame.height / frame.sar), frame.width)


def _sigmas(frame: Frame, band: Fraction, down: Fraction) -> tuple[float, float]:
    """Those of -3 dB at ``band`` MHz across, and at ``down`` cycles of the height.

    But for a line blurred by its width and more, all but flat (``Frame.round_on_screen``).
    """
    across = _sigma(band * _WIDE * frame.sar / frame.height)
    return min(across, float(frame.width)), _sigma(down / frame.height)


def _sigma(cycles: Fraction) -> float:
    """The one of -3 dB at ``cycles`` a pixel, by ``_left``; past a half, as a Gaussian's."""
    seen = min(cycles, Fraction(1, 2))
    spread = (2 ** (1 / (2 * STEPS)) - 1) / (1 - math.cos(2 * math.pi * seen))
    return math.sqrt(STEPS * spread) * float(seen / cycles)


def _blurred(frame: Frame, luma: Fraction, alpha: int = 0) -> tuple[Filter, ...]:
    """The tape's bandwidth: the luma's, the alpha's with it, and the colour's."""
    grey, colour = _sigmas(frame, luma, _ROWS), _sigmas(frame, _COLOUR, _COMBED)
    return (
        *gaussian(*map(Fraction, grey), planes=_GREY | alpha),
        *gaussian(*map(Fraction, colour), planes=_COLOURED),
    )


def _noise(graph: Open, frame: Frame, labels: Labels) -> Open:
    """A grey of the tape's noise: an even one through its bandwidth, as strong as it plays.

    Less itself half the height away: noise draws each row from one short table, its start moved by
    1023 at most, whose mean stood still in every row of every frame (vf_noise.c, n9.0.2).
    """
    first, second, moved = (labels.new(n) for n in ("ve", "vf", "vg"))
    even = graph.then(
        Filter("format", ("yuv444p",)),
        Filter("lutyuv", tuple((c, "128") for c in "yuv")),
        *(
            Filter("noise", (("alls", str(_STRENGTH)), ("allf", "t+u"), ("all_seed", str(seed))))
            for seed in range(1, _TABLES + 1)
        ),
        Filter("split"),
    ).end((first, second))
    colour = (_COLOUR_NOISE, _sigmas(frame, _COLOUR, _COMBED))
    each = {"y": (_LUMA_NOISE, _sigmas(frame, _HISS, _ROWS)), "u": colour, "v": colour}
    rms = math.sqrt(2 * _TABLES * (_STRENGTH**2 - 1) / 12)
    gains = tuple(
        (c, f"{_CENTRE}+(val-{_CENTRE})*{float(level) / rms / _left(*sigmas):.9g}")
        for c, (level, sigmas) in each.items()
    )
    return Open(
        (first, moved),
        (
            Filter("blend", (("all_mode", "grainextract"),)),
            Filter("format", ("yuv444p16le",)),
            *_blurred(frame, _HISS),
            Filter("lutyuv", gains),
        ),
        (*even, Chain((Filter("scroll", (("vpos", "0.5"),)),), (second,), (moved,))),
    )


def _left(across: float, down: float) -> float:
    """What gblur leaves of a white noise's rms.

    A step's response is 1 / (1 + s (1 - cos w)), s its sigma's square over the steps (vf_gblur.c).
    """
    n = 4096
    turns = [math.cos(2 * math.pi * k / n) for k in range(n)]
    powers = (
        math.fsum((1 + sigma**2 / STEPS * (1 - turn)) ** (-2 * STEPS) for turn in turns) / n
        for sigma in (across, down)
    )
    return math.sqrt(math.prod(powers))


def _switched(graph: Open, frame: Frame, labels: Labels) -> Open:
    """The rows past the head switching late, those of a line of each field together."""
    w, h = frame.width, frame.height
    band = round_half_up(h * _SWITCHED)
    if not band:  # under 35 rows
        return graph
    # a row is of the line its middle is in: each line's, together
    lines = groupby(range(band), lambda row: math.floor((row + Fraction(1, 2)) * _LINES / (2 * h)))
    strips = [(k, list(rows)) for k, rows in lines]
    late = [_across(frame, _LATE * _SETTLED**k) for k, _ in strips]
    whole, foot, top = (labels.new(n) for n in ("vh", "vi", "vj"))
    ins, outs = (tuple(labels.new(n) for _ in strips) for n in ("vk", "vl"))
    before = "black@0" if frame.clear else "black"
    padded = (
        _crop(w, band, 0, h - band),
        Filter("pad", (f"iw+{late[0]}", "ih", str(late[0]), "0", before)),
        Filter("split", (str(len(strips)),)),
    )
    each = (
        Chain((_crop(w, len(rows), late[0] - by, rows[0]),), (one,), (out,))
        for (_, rows), by, one, out in zip(strips, late, ins, outs, strict=True)
    )
    chains = (
        *graph.then(Filter("split")).end((whole, foot)),
        Chain((_crop(w, h - band, 0, 0),), (whole,), (top,)),
        Chain(padded, (foot,), ins),
        *each,
    )
    return Open((top, *outs), (Filter("vstack", (("inputs", str(1 + len(strips))),)),), chains)


def _crop(width: int, height: int, x: int, y: int) -> Filter:
    return Filter("crop", tuple(map(str, (width, height, x, y))))
