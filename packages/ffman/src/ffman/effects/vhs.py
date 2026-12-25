"""``--vfx vhs``: an NTSC tape played back and digitised (decisions.md: VHS).

Its bandwidth, each figure of the picture's height as shown, whatever its shape; its noise, made
apart, so that none is cut off before it is softened; the head switching at its foot.
"""

import math
from fractions import Fraction
from itertools import groupby
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import STEPS, gaussian, with_profile
from ffman.graph.source import full_range, packed
from ffman.media.probe import Video
from ffman.values import round_half_up

EFFECT: Final = Effect("vhs", Stage.TAPE, "a VHS tape: its bandwidth, noise and head switching")

# a line's picture, us (SMPTE 170M-2004, table 2: 63.556 less 1.5 and 9.2), 4 wide to 3 high
_LINE: Final = Fraction("52.856")
_LINES: Final = 480  # a frame's, digitised (BT.601)
_WIDE: Final = _LINE * 3 / 4  # the microseconds as wide as the picture is high

# -3 dB, across in MHz, both chosen: luma's under the 3 a machine is said to resolve (Beeching,
# Domestic Videocassette Recorders, p. 32); colour's between the 0.5 recorded (SMPTE 32M-1998,
# p. 11) and a patent's 0.35 (US 5465158, S-VHS)
_LUMA: Final = Fraction(2)
_COLOUR: Final = Fraction("0.4")
# a demodulator's noise rises with frequency: past the tape's de-emphasis (SMPTE 32M: 1.3 us, 4)
# and the luma's band, as fine as an even one to 3.3 MHz (one second moment)
_HISS: Final = Fraction("3.3")
# and down, in cycles of the picture: its lines' own, and a comb's mean of two lines of a field
_ROWS: Final = Fraction(_LINES, 2)
_COMBED: Final = Fraction(_LINES, 8)

# below the picture's range, rms: SP's luma (43 dB, of makers' 40 to 45); the colour's, chosen
_LUMA_NOISE: Final = 1 / 10 ** (43 / 20)
_COLOUR_NOISE: Final = 1 / 10 ** (40 / 20)
_LIMITED: Final = (219, 224)  # its steps, of 8 bits: BT.601's, the light's and a colour's
_FULL: Final = (255, 255)
# the points of the circle a blur's response is averaged at: the integral to a part in 10^7 for a
# sigma to some 400 pixels; 3% of a grain's strength off at 1100 (pixels of 1:60 on a 4K frame)
_TURNS: Final = 4096
# noises of tables of their own, added: one's 5120 values hold some 80 grains of a 4K frame's
# colour, a sixth stronger or weaker by chance
_TABLES: Final = 4
# noise's, odd for no bias: -15 to 15, four less four in 8 bits
_STRENGTH: Final = 31
_CENTRE: Final = 0x8000  # a colour's none, in 16 bits

# the colour's lag, chosen: a 240th of a 4:3 line, 0.22 us; it is down the comb's half a line of a
# field, a line of the frame (worked from PAL's: US 4510530)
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
_DEEP: Final = "yuv444p16le"
_CLEAR: Final = "yuva444p16le"


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """The picture through the tape, then its noise."""
    # its own: swscale's limited, of a full one's 8 bits in 16, is a 256th dark (9.0.2; measured)
    ranged = Filter("scale", (("out_range", "pc" if _full(frame.video) else "tv"),))
    held = _CLEAR if frame.clear else _DEEP
    named, own, hiss, noise, picture = (labels.new(n) for n in ("vq", "va", "vb", "vc", "vd"))
    between = () if frame.clear else packed(frame.video)  # of no alpha
    deep = (*between, ranged, Filter("format", (held,)))
    split = graph.then(*deep, Filter("split", ("3",))).end((named, own, hiss))
    made = _noise(Open((hiss,), (), split), frame, labels).end((noise,))
    taped = _switched(_softened(Open((own,), (), made), frame, labels), frame, labels)
    added = Filter("blend", tuple((f"c{plane}_mode", "grainmerge") for plane in range(3)))
    played = Open((picture, noise), (added,), taped.end((picture,)))
    # vstack's frames say nothing of the source's: its colours' names, an image's profile
    return with_profile(played, Open((named,)), labels, held)


def _full(video: Video) -> bool:
    """Whether its codes are a full range's: a grey's, whatever is said, as swscale takes it."""
    return full_range(video) or video.pixels.startswith(("gray", "ya"))


def _softened(graph: Open, frame: Frame, labels: Labels) -> Open:
    """The tape's bandwidth, the colour late, across and down.

    A transparent picture's colours weigh by its alpha, blurred as each is: by one blurred less than
    the colour, it was grey for 20 pixels within an edge.
    """
    way = (
        ("h", min(_across(frame, _LAG), _FURTHEST)),
        ("v", round_half_up(Fraction(frame.height, _LINES))),
    )
    late = Filter("chromashift", tuple((f"c{c}{to}", str(by)) for to, by in way for c in "br"))
    grey, colour = _sigmas(frame, _LUMA, _ROWS), _sigmas(frame, _COLOUR, _COMBED)
    if not frame.clear:
        return graph.then(*_blur(grey, _GREY), *_blur(colour, _COLOURED), late)
    weighed, bare = (Filter(f"{un}premultiply", (("inplace", "1"),)) for un in ("", "un"))
    lit, tinted, light, tint = (labels.new(n) for n in ("vm", "vn", "vo", "vp"))
    chains = (
        *graph.then(weighed, Filter("split")).end((lit, tinted)),
        Chain((*_blur(grey, _GREY | _ALPHA), bare), (lit,), (light,)),
        # of no alpha: chromashift leaves one unwritten (vf_chromashift.c, n9.0.2)
        Chain(
            (*_blur(colour, _COLOURED | _ALPHA), bare, Filter("format", (_DEEP,)), late),
            (tinted,),
            (tint,),
        ),
    )
    return Open((light, tint), (_planes("0110", "0123"),), chains)


def _planes(streams: str, planes: str) -> Filter:
    """A transparent picture's four, each of which stream, and its which."""
    each = tuple(
        pair
        for n, (stream, plane) in enumerate(zip(streams, planes, strict=True))
        for pair in ((f"map{n}s", stream), (f"map{n}p", plane))
    )
    return Filter("mergeplanes", (*each, ("format", _CLEAR)))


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
    spread = (2 ** (1 / (2 * STEPS)) - 1) / (2 * math.sin(math.pi * seen) ** 2)
    return math.sqrt(STEPS * spread) * float(seen / cycles)


def _blur(sigmas: tuple[float, float], planes: int) -> tuple[Filter, ...]:
    return gaussian(*map(Fraction, sigmas), planes=planes)


def _noise(graph: Open, frame: Frame, labels: Labels) -> Open:
    """A grey of the tape's noise: an even one through its bandwidth, as strong as it plays.

    Less itself a quarter of the height away: noise draws each row from one short table, its start
    moved by 1023 at most, whose mean stood still in every row of every frame (vf_noise.c, n9.0.2).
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
    fine, coarse = _sigmas(frame, _HISS, _ROWS), _sigmas(frame, _COLOUR, _COMBED)
    luma, colour = _FULL if _full(frame.video) else _LIMITED
    hue = (colour * _COLOUR_NOISE, coarse)
    each = {"y": (luma * _LUMA_NOISE, fine), "u": hue, "v": hue}
    rms = math.sqrt(2 * _TABLES * (_STRENGTH**2 - 1) / 12)
    gains = tuple(
        (c, f"{_CENTRE}+(val-{_CENTRE})*{level / rms / _left(*sigmas):.9g}")
        for c, (level, sigmas) in each.items()
    )
    return Open(
        (first, moved),
        (
            Filter("blend", (("all_mode", "grainextract"),)),
            Filter("format", (_DEEP,)),
            *_blur(fine, _GREY),
            *_blur(coarse, _COLOURED),
            Filter("lutyuv", gains),
        ),
        (*even, Chain((Filter("scroll", (("vpos", "0.25"),)),), (second,), (moved,))),
    )


def _left(across: float, down: float) -> float:
    """What gblur leaves of a white noise's rms.

    A step's response is 1 / (1 + s (1 - cos w)), s its sigma's square over the steps (vf_gblur.c).
    """
    turns = [math.cos(2 * math.pi * k / _TURNS) for k in range(_TURNS)]
    powers = (
        math.fsum((1 + sigma**2 / STEPS * (1 - turn)) ** (-2 * STEPS) for turn in turns) / _TURNS
        for sigma in (across, down)
    )
    return math.sqrt(math.prod(powers))


def _switched(graph: Open, frame: Frame, labels: Labels) -> Open:
    """The rows past the head switching late, those of a line of each field together."""
    band = round_half_up(frame.height * _SWITCHED)
    if not band:  # under 35 rows
        return graph
    # a row is of the line its middle is in: each line's, together
    of = Fraction(_LINES, 2 * frame.height)
    lines = groupby(range(band), lambda row: math.floor((row + Fraction(1, 2)) * of))
    strips = [(_across(frame, _LATE * _SETTLED**k), list(rows)) for k, rows in lines]
    most = strips[0][0]
    whole, foot, top, late = (labels.new(n) for n in ("vh", "vi", "vj", "vr"))
    ins, outs = (tuple(labels.new(n) for _ in strips) for n in ("vk", "vl"))
    each = (
        Chain((_crop(f"iw-{most}", str(len(rows)), str(most - by), str(rows[0])),), (one,), (out,))
        for (by, rows), one, out in zip(strips, ins, outs, strict=True)
    )
    # each cut by the frame's own size: a stream's may change midway
    chains = (
        *graph.then(Filter("split")).end((whole, foot)),
        Chain((_crop("iw", f"ih-{band}", "0", "0"),), (whole,), (top,)),
        *_begun(
            Open((foot,), (_crop("iw", str(band), "0", f"ih-{band}"),)), most, frame, labels
        ).end((late,)),
        Chain((Filter("split", (str(len(strips)),)),), (late,), ins),
        *each,
    )
    return Open((top, *outs), (Filter("vstack", (("inputs", str(1 + len(strips))),)),), chains)


def _begun(graph: Open, by: int, frame: Frame, labels: Labels) -> Open:
    """Black for ``by`` columns before it: as clear as each row begins, a transparent picture's."""
    before = Filter("pad", (f"iw+{by}", "ih", str(by), "0", "black"))
    if not frame.clear:
        return graph.then(before)
    black, edge, smeared = (labels.new(n) for n in ("vs", "vt", "vu"))
    chains = (
        *graph.then(before, Filter("split")).end((black, edge)),
        Chain(
            (Filter("fillborders", (("left", str(by)), ("mode", "smear"))),), (edge,), (smeared,)
        ),
    )
    return Open((black, smeared), (_planes("0001", "0123"),), chains)


def _crop(width: str, height: str, x: str, y: str) -> Filter:
    return Filter("crop", (width, height, x, y))
