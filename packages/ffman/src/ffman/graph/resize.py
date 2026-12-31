"""The resize: into the target size by fit, cover or stretch (the bash ffman's resize_filter).

Non-square pixels are squared first: scale's force_original_aspect_ratio
ignores the SAR. ``fit`` pads with black, or -- with --bblur -- puts the
picture, covered and blurred, behind itself: in light (``light.py``) from
before the scale, for scaling averages too.
"""

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Final, Literal

from ffman.graph import Filter, Labels, Open
from ffman.graph.light import (
    STRAIGHT,
    UNWEIGHED,
    WEIGHED,
    coded_in,
    from_light,
    gaussian,
    profiled,
    to_light,
    with_profile,
)
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import (
    deep,
    depth,
    halved,
    halved_down,
    is_grey,
    is_rgb,
    joined,
    merged,
    named,
    padded,
    planar,
    rounded,
    tagged,
    transparent,
    unnamed,
    widened,
)
from ffman.media.probe import Video
from ffman.values import decimal

SCALER: Final = "lanczos+accurate_rnd+full_chroma_int"  # bash's SWS: every rescale's flags
# the auto sigma: a 34.6th of the shorter side of the picture scaled to cover the
# frame -- the blur-fill recipe's boxblur min(h,w)/20, as a Gaussian (decisions.md)
AUTO_BLUR_DIVISOR: Final = 34.6

_CLEAR_YUV: Final = re.compile(r"yuva4\d\dp")
_TEN: Final = 10  # bits: the most overlay holds, of a YUV alone (vf_overlay.c)
# a grey's codes as a luma's, whatever its range says: BT.601's matrix is swscale's grey's
_LEVEL: Final = (("range", "pc"), ("colorspace", "bt470bg"))
_LUMA: Final = (("matrix", "470bg"), ("range", "full"))
# halved colours to one for a pixel and back: exact (9.0.2; measured)
_REPEATED: Final = Filter("scale", (("flags", "neighbor"),))
_AVERAGED: Final = Filter("scale", (("flags", "area+accurate_rnd"),))
_ROUNDED: Final = Filter("zscale")  # a depth's codes by another's, white to white
_MIDDLE: Final = "(o{0}-i{0})/2"
_EVEN: Final = "trunc((o{0}-i{0})/4)*2"

ResizeMode = Literal["fit", "cover", "stretch"]
RESIZE_MODES: Final[tuple[ResizeMode, ...]] = ("fit", "cover", "stretch")
BBLUR_MAX: Final = 1024  # sigma, the spec's range (and gblur's)
type BBlur = Fraction | Literal["auto"]  # --bblur: a sigma (0 is off), or auto


# a frame made black, in floats: drawbox takes none, and ffmpeg's own conversion before it named no
# matrix, which zscale refuses
_BLACK: Final = Filter("colorchannelmixer", (("rr", "0"), ("gg", "0"), ("bb", "0")))


def blurred_fit(mode: ResizeMode, bblur: BBlur) -> bool:
    """Whether the resize fits the picture over a blurred copy of it: its bars blurred."""
    return mode == "fit" and bblur_on(bblur)


def bblur_on(bblur: BBlur) -> bool:
    """Whether bar blur is on: ``auto``, or a sigma above 0 (``0`` is off)."""
    return bblur == "auto" or bblur > 0


def bblur_sigma(bblur: BBlur, source: Displayed, target: Target) -> str:
    """The bar blur's sigma: its value, or auto's -- awk's doubles, printed %.1f (bash's text)."""
    if bblur != "auto":
        return decimal(bblur)
    zoom = target.width / source.width
    zoom = max(zoom, target.height / source.height)
    sigma = min(source.width, source.height) * zoom / AUTO_BLUR_DIVISOR
    return f"{min(max(sigma, 1), BBLUR_MAX):.1f}"


@dataclass(frozen=True, slots=True)
class Picture:
    """What the resize knows of the picture.

    As displayed, its target, its stream, and whether it moves (a video's sizes
    stay even).
    """

    source: Displayed
    target: Target
    video: Video
    moving: bool
    clear: bool = False  # its transparency is kept: the source has one, the output holds it

    @property
    def even(self) -> tuple[tuple[str, str], ...]:
        """A video's scale keeps its sizes even."""
        return (("force_divisible_by", "2"),) if self.moving else ()


_SQUARE: Final = Filter("setsar", ("1",))  # the pixels square after every resize


def _scaled(target: Target, *how: tuple[str, str]) -> Filter:
    return Filter("scale", (str(target.width), str(target.height), *how, ("flags", SCALER)))


def head(  # noqa: PLR0913 -- the resize, the picture, its labels, where from; to measure it
    mode: ResizeMode,
    bblur: BBlur,
    picture: Picture,
    labels: Labels,
    start: Open | None = None,
    *,
    measure: bool = False,
) -> tuple[Open, str | None]:
    """The resize from ``start`` (the picture stream), left open for what follows; its note.

    ``measure``: blurred bars filled black instead, all else the same -- the picture's place
    then measurable, where the render puts it by construction (the padded fit agrees on every
    case measured, but is another graph: only the render's own is sure, for any format).
    """
    source, target = picture.source, picture.target
    size = (str(target.width), str(target.height))
    graph = Open(("0:V:0",)) if start is None else start  # Open(()): unlabelled, for -vf
    odd = not picture.moving and rounded(picture.video, target.width, target.height)
    if odd:
        graph = graph.then(Filter("format", (planar(picture.video),)))
    # an image's halved colours would be halved again at the size it comes to, by the format of pad
    # or of the encoder; and a deep one be padded in 8 bits (9.0.2)
    spread = not (picture.moving or odd) and halved(picture.video)
    held = (Filter("format", (padded(picture.video),)),) if spread else ()
    squared = (Filter("scale", ("iw*sar", "ih", ("flags", SCALER))), _SQUARE)
    first = squared if source.sar != 1 else ()

    def resized(*steps: Filter) -> Open:
        return graph.then(*unnamed(picture.video, *first, *steps), _SQUARE)

    match mode:
        case "stretch":
            return resized(_scaled(target), *held), None
        case "cover":
            cover = _scaled(target, ("force_original_aspect_ratio", "increase"))
            return resized(cover, *held, Filter("crop", size)), None
        case "fit" if not blurred_fit(mode, bblur):
            fit = _scaled(target, ("force_original_aspect_ratio", "decrease"), *picture.even)
            pad = Filter("pad", (*size, "(ow-iw)/2", "(oh-ih)/2", ("color", "black")))
            if deep(picture.video) and not picture.moving:
                named = planar(picture.video) if odd else padded(picture.video)
                held = (Filter("format", (named,)),)
            return resized(fit, *held, pad), None
        case _:  # fit, the borders the picture blurred
            graph = graph.then(*(unnamed(picture.video, *first) if first else ()))
            return _blurred_bars(bblur, picture, graph, labels, measure=measure)


def _covering(source: Displayed, target: Target) -> Filter:
    """The picture's light scaled to cover the target.

    In floats, an HDR one's past 1.0 above 100 nits: zscale's, for swscale clips them to it.
    """
    zoom = max(Fraction(target.width, source.width), Fraction(target.height, source.height))
    size = ((k, str(math.ceil(v * zoom))) for k, v in (("w", source.width), ("h", source.height)))
    return Filter("zscale", (*size, ("filter", "lanczos")))


def _blurred_bars(
    bblur: BBlur, picture: Picture, graph: Open, labels: Labels, *, measure: bool
) -> tuple[Open, str | None]:
    source, target, video = picture.source, picture.target, picture.video
    sigma = bblur_sigma(bblur, source, target)
    note = None
    if bblur == "auto":
        into = f"{source.width}x{source.height} into {target.width}x{target.height}"
        note = f"--bblur auto: sigma {sigma} for {into} (set it with --bblur N)"
    # the source's format after the blur and after the picture is laid: overlay's format=auto
    # chose one with an alpha plane otherwise; a paletted one scale never outputs
    spread = not picture.moving and halved(video)
    odd = spread and rounded(video, target.width, target.height)  # RGB already (head)
    kept = padded(video) if spread else video.pix_fmt
    restore = (Filter("format", (kept,)),) if kept not in (None, "pal8") else ()
    back, front, blurred, fitted = (labels.new(n) for n in ("bg", "fg", "bgb", "fgs"))
    own = (labels.new("own"),) if profiled(video) else ()
    ends = (back, front, *own)
    chains = graph.then(Filter("split", (str(len(ends)),))).end(ends)
    behind = Open((back,)).then(
        *_lit_whole(picture),
        *to_light(video, clear=picture.clear),
        _covering(source, target),
        Filter("crop", (str(target.width), str(target.height))),
        *((_BLACK,) if measure else gaussian(Fraction(sigma), Fraction(sigma))),
        *from_light(video, clear=picture.clear),
    )
    if own:
        size = Filter("scale", (str(target.width), str(target.height)))
        behind = with_profile(behind, Open(own).then(size), labels, coded_in(clear=picture.clear))
    fit = _scaled(target, ("force_original_aspect_ratio", "decrease"), *picture.even)
    ahead = Open((front,)).then(*unnamed(video, fit))
    if _weighed(video):
        # a palette's in its 8 bits; scaled in it, for _widening's steps are whole codes'
        given = restore or (Filter("format", (planar(video),)),)
        laid = _laid(behind, ahead.then(*given), picture, labels)
        drawn = Open(laid.inputs, laid.filters, (*chains, *laid.chains))
        told = named(video) if is_grey(video) else ()
        return drawn.then(*given, *told, _SQUARE), note
    behind = behind.then(*restore)
    # else both are laid in its halved colours; an RGB's scale would clip its edges in the format's
    ahead = ahead.then(*(restore if spread and not odd else ()))
    overlay = Filter("overlay", ("(W-w)/2", "(H-h)/2", ("format", "auto")))
    both = (*chains, *behind.end((blurred,)), *ahead.end((fitted,)))
    return Open((blurred, fitted), (overlay, *restore, _SQUARE), both), note


def _weighed(video: Video) -> bool:
    """Whether ``overlay`` would lay it wrong: it is laid by ``_laid``.

    Over an alpha it reads one of 10 bits into a byte, and where its threads' rows meet weighs a
    4:2:0's colours by an alpha another thread has already laid; and it holds 8 bits, or a YUV's 10
    (vf_overlay.c, 9.0.2; measured). A 4:4:0, which no format holds with an alpha, is left to it.
    """
    held = depth(video) <= _TEN or video.pixels.startswith("yuv440")
    held = held and not (is_rgb(video) or is_grey(video))
    return transparent(video) or (deep(video) and not held)


def _laid(behind: Open, ahead: Open, picture: Picture, labels: Labels) -> Open:
    """``ahead`` in the middle of ``behind``, over it, in 16 bits.

    Porter and Duff's over, straight colours and their alpha at once: what is behind, weighed by its
    alpha, gives way by the alpha ahead to its colours, whole (Compositing 1, 9.1.4). What is ahead
    comes out as it was where it is opaque (``_widening``).
    """
    video, target = picture.video, picture.target
    under, over, mask, own, told = (labels.new(n) for n in ("ub", "uo", "um", "uc", "ua"))
    plain, held = ("rgb48le", "gbrap16le") if is_rgb(video) else ("yuv444p16le", "yuva444p16le")
    whole = Filter("format", (held,))
    bare = (Filter("format", (plain,)), whole)  # opaque
    # swscale's own luma of a deep RGB is a 256th too light (9.0.2; measured)
    luma = (Filter("zscale", _LUMA),) if is_grey(video) else ()
    wider, back = _widening(picture)
    shared = picture.moving and halved(video)
    down = shared and halved_down(video)
    # an even place where a chroma is for two, as pad and overlay round it in its own format
    places = (_EVEN if shared else _MIDDLE).format("w"), (_EVEN if down else _MIDDLE).format("h")
    framed = ahead.then(
        *wider,
        whole,
        Filter("pad", (str(target.width), str(target.height), *places, ("color", "black@0"))),
        Filter("split"),
    )
    # each called weighed: ffmpeg weighs a straight one itself, to have its inputs alike
    if picture.clear:
        behind = behind.then(*luma, whole, Filter("premultiply", (("inplace", "1"),)))
    else:
        behind = behind.then(*luma, *bare, WEIGHED)
    masked = joined((told,), ((0, 3),) * 4, held, video, ())
    if is_grey(video):
        masked = Open((told,), (merged(((0, 3),) * 4, held), *tagged(video, _LEVEL)))
    chains = (
        *behind.end((under,)),
        *framed.end((own, told)),
        *Open((own,)).then(*bare, WEIGHED).end((over,)),
        *masked.then(WEIGHED).end((mask,)),
    )
    laid = Open((under, over, mask), (Filter("maskedmerge"),), chains)
    return laid.then(UNWEIGHED[0] if picture.clear else STRAIGHT, *back)


def _widening(picture: Picture) -> tuple[tuple[Filter, ...], tuple[Filter, ...]]:
    """The steps from its format to ``_laid``'s 16 bits and back, each code whole.

    At once, swscale fills most formats' lower bits with zeros -- an alpha of 255 is 65280 of 65535,
    and what is behind shows through -- and loses a deep RGB's last codes, or rows (``PACKED``), and
    what an 8-bit one's round to (9.0.2; measured).
    """
    video = picture.video
    if is_grey(video):  # a luma of full range, whatever its own says
        level, planes = Filter("setparams", _LEVEL), Filter("format", ("yuva444p",))
        return ((level,), ()) if deep(video) else ((level, planes), (_ROUNDED, planes))
    if is_rgb(video) and deep(video):
        packed = Filter("format", ("rgba64le" if transparent(video) else "rgb48le",))
        return (packed,), (packed,)
    if is_rgb(video):
        planes = Filter("format", ("gbrap",))
        return (planes, _ROUNDED), (_ROUNDED, planes)
    if picture.moving and halved(video):  # repeated, then averaged: not drawn between neighbours
        own = Filter("format", (f"yuva{'420' if halved_down(video) else '422'}p16le",))
        return (own, _REPEATED), (_AVERAGED, own)
    return (), ()


def _lit_whole(picture: Picture) -> tuple[Filter, ...]:
    """What is behind widened before it is light, as what is ahead is (``_widening``).

    Else white, or opaque, is short of 65535 behind and whole ahead, and what comes of the two a
    code off. In the source's format, or the planar RGB a still of an odd side is made (``head``).
    """
    video, target = picture.video, picture.target
    odd = not picture.moving and rounded(video, target.width, target.height)
    if odd or is_rgb(video) or is_grey(video):
        if deep(video) or not transparent(video):
            return widened(video)
        return Filter("format", ("gbrap" if picture.clear else "gbrp",)), _ROUNDED
    own = _CLEAR_YUV.match(video.pixels)
    if own is None or not picture.clear:  # its colours are whole: its alpha alone is short
        return ()
    return Filter("format", (video.pixels,)), Filter("format", (f"{own[0]}16le",))
