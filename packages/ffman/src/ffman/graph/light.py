"""Light: a picture's transfer curve undone and redone around an average, and the blur itself.

Blurs and mosaics average light, so they run on it (Poynton's Gamma FAQ: simulating a lens needs
linear light; Filter Effects 1, section 10: ``feGaussianBlur`` in ``linearRGB``). The curve is the
stream's (H.273, table 3), undone and redone by zimg (zscale) in floats: in 16 bits of light the
darkest codes share few values, or none. Clear pixels weigh by their alpha, and the alpha is
averaged too (Filter Effects 1, section 9.1: premultiplied RGBA): the colours hidden under a clear
part never show.
"""

import math
from collections.abc import Callable
from fractions import Fraction
from typing import Final

from ffman.graph import Filter, Labels, Open
from ffman.graph.source import packed, widened
from ffman.media.probe import UNSAID, Video

_IMAGE_CODECS: Final = frozenset(
    {
        *("png", "apng", "mjpeg", "webp", "webp_anim", "gif", "bmp", "tiff", "jpeg2000"),
        *("jpegxl", "jpegxl_anim"),
    }
)
_SRGB: Final = "iec61966-2-1"
# BT.1886, a display's 2.4: zimg's for BT.709 (gamma.cpp: rec_1886_eotf), whose own curve is a
# camera's
_DISPLAY: Final = "bt709"
# the HDR transfers, as ffprobe and zscale both name them: PQ, SMPTE ST 2084; HLG, ARIB STD-B67
HDR: Final = frozenset({"smpte2084", "arib-std-b67"})
# graphics' white on them (BT.2408, table 1: 203 nits), of PQ's 10,000 nits and as HLG's light: 58%
# of the one's signal and 75% of the other's
WHITE: Final = 203 / 10_000
HLG_WHITE: Final = 0.2649616
# their curves' constants (BT.2100): PQ's m1, m2, c1, c2 and c3 (table 4); HLG's a, b and c (5)
PQ: Final = (2610 / 16384, 2523 / 4096 * 128, 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32)
_A: Final = 0.17883277
HLG: Final = (_A, 1 - 4 * _A, 0.5 - _A * math.log(4 * _A))
# the curves of their own, by the same two names: sRGB, H.273's displays of 2.2 and 2.8, no curve,
# two logarithms. Every other is a camera's (BT.601, BT.2020), shown at 2.4, or none zscale names
_OWN: Final = HDR | {_SRGB, "bt470m", "bt470bg", "linear", "log100", "log316"}
# zscale weighs straight colours by their alpha before its curve, and unweighs them after
# (vf_zscale.c, n9.0.2; measured: a grey's edge came out white): said to be weighed, they are left
WEIGHED: Final = Filter("setparams", (("alpha_mode", "premultiplied"),))
STRAIGHT: Final = Filter("setparams", (("alpha_mode", "straight"),))
# colours weighed by their alpha, their own again, for a zscale after
UNWEIGHED: Final = (Filter("unpremultiply", (("inplace", "1"),)), WEIGHED)

STEPS: Final = 6  # gblur's most, its nearest to a Gaussian (decisions.md: Blurs review)
_LEAST: Final = (
    0.01  # under it gblur's floats lose the light (0.001: a tenth; measured), nothing blurred
)
_WIDEST: Final = 1024  # gblur's largest sigma (vf_gblur.c, n9.0.2)
# The largest given to one filter of STEPS, with a margin (a PQ's peak overflows from 114): each
# step multiplies by about sigma^2 / 12, across and down, before one scale at the end (vf_gblur.c):
# (100^2 / 12)^12 of a PQ's light (100, 10,000 nits) is 1.1e37, a float's most 3.4e38.
_WHOLE: Final = 100
_VECTOR: Final = 16  # an AVX-512 register's floats: the columns gblur blurs at once
_HALVES: Final = 2  # filters of half the steps past it: the same kernel, scaled between


def outpaced(width: int, height: int, threads: int) -> bool:
    """Whether gblur's vector code (x86's AVX2, AVX-512) breaks at a size, blurred by ``threads``.

    16 columns or fewer are read as 16 where a thread has 16 rows, and one row a thread is misread:
    pixels past white, or memory past its own (x86/vf_gblur.asm, n9.0.2; measured). Its C is right.
    """
    return width <= _VECTOR or height <= threads


def gaussian(across: Fraction, down: Fraction, *, planes: int | None = None) -> tuple[Filter, ...]:
    """A Gaussian blur of two sigmas: one gblur, or for a large one several in a row.

    Variances add, so each of n is given sigma / sqrt(n). ``planes``: gblur's bits, the planes
    blurred; else all.
    """
    widest = max(across, down)
    if widest <= _WHOLE:
        return (_gblur(float(across), float(down), STEPS, planes),)
    times = max(_HALVES, math.ceil((widest / _WIDEST) ** 2))
    root = math.sqrt(times)
    return (_gblur(float(across) / root, float(down) / root, STEPS // _HALVES, planes),) * times


def _gblur(across: float, down: float, steps: int, planes: int | None) -> Filter:
    """One gblur, its sigmas to the nine digits that tell any two C floats apart (its options')."""
    sigmas = ((k, f"{max(v, _LEAST):.9g}") for k, v in (("sigma", across), ("sigmaV", down)))
    only = () if planes is None else (("planes", str(planes)),)
    return Filter("gblur", (*sigmas, ("steps", str(steps)), *only))


def profiled(video: Video) -> bool:
    """Whether it may hold an ICC profile: an image."""
    return video.heif or video.codec in _IMAGE_CODECS


def in_light(
    graph: Open, video: Video, labels: Labels, averaged: tuple[Filter, ...], *, clear: bool
) -> Open:
    """``graph`` through ``averaged`` as light, an image's ICC profile kept (``with_profile``)."""
    lit = (*to_light(video, clear=clear), *averaged, *from_light(video, clear=clear))
    return through(graph, lambda own: own.then(*lit), video, labels, coded_in(clear=clear))


def through(
    graph: Open, draw: Callable[[Open], Open], video: Video, labels: Labels, held: str
) -> Open:
    """``graph`` as ``draw`` leaves it, in ``held``, an image's ICC profile it drops given back."""
    if not profiled(video):
        return draw(graph)
    own, bare = labels.new("bo"), labels.new("bs")
    split = graph.then(Filter("split")).end((own, bare))
    return with_profile(draw(Open((bare,), (), split)), Open((own,)), labels, held)


def coded_in(*, clear: bool) -> str:
    """The planar RGB a picture goes to light from, and comes back in."""
    return "gbrap16le" if clear else "gbrp16le"


def with_profile(drawn: Open, own: Open, labels: Labels, held: str) -> Open:
    """``drawn``, in the format ``held``, with the ICC profile of ``own``, a picture of its size.

    zscale drops one with the curve, and mergeplanes, vstack, lut and lutrgb; blend's frames are
    its first input's, their pixels here the second's.
    """
    icc, soft = labels.new("icc"), labels.new("sft")
    kept = own.then(Filter("format", (held,))).end((icc,))
    given = Filter("blend", (("all_mode", "normal"), ("all_opacity", "0")))
    return Open((icc, soft), (given,), (*drawn.end((soft,)), *kept))


def curve(video: Video) -> str:
    """The transfer to undo, as zscale names it: the stream's, or an untagged image's sRGB."""
    tag = video.color_transfer
    if (tag is None or tag in UNSAID) and profiled(video):
        return _SRGB
    return tag if tag in _OWN else _DISPLAY


def white(video: Video) -> float:
    """White's light, as ``to_light`` leaves it: 1, or graphics' on an HDR picture."""
    return WHITE * most(video) if curve(video) in HDR else 1


def most(video: Video) -> int:
    """What no light of ``to_light``'s is past: 1, or an HDR's 100, PQ's 10,000 nits (HLG's 10)."""
    return 100 if curve(video) in HDR else 1


def to_light(video: Video, *, clear: bool, padded: tuple[Filter, ...] = ()) -> tuple[Filter, ...]:
    """The picture as light: linear RGB in floats.

    ``clear``: with its alpha, by which it is weighed; else its colours alone. ``padded``: what
    widens it first, which takes no floats.
    """
    coded = Filter("format", (coded_in(clear=clear),))
    undone = Filter("zscale", (("transferin", curve(video)), ("transfer", "linear")))
    if clear:
        weighed = Filter("premultiply", (("inplace", "1"),))
        return (
            *widened(video, clear=True),
            coded,
            *padded,
            WEIGHED,
            undone,
            Filter("format", ("gbrapf32le",)),
            STRAIGHT,
            weighed,
        )
    return (
        *packed(video),
        *widened(video, clear=False),
        coded,
        *padded,
        undone,
        Filter("format", ("gbrpf32le",)),
    )


def from_light(video: Video, *, clear: bool) -> tuple[Filter, ...]:
    """``to_light`` undone, in RGB of 16 bits, its transfer named as the source names it."""
    coded = Filter("format", (coded_in(clear=clear),))
    redone = Filter("zscale", (("transferin", "linear"), ("transfer", curve(video))))
    tag = video.color_transfer
    said = "unknown" if tag is None or tag in UNSAID else tag
    named = () if said == curve(video) else (Filter("setparams", (("color_trc", said),)),)
    if clear:
        return (*UNWEIGHED, redone, coded, STRAIGHT, *named)
    return (redone, coded, *named)
