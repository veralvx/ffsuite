"""The resize: into the target size by fit, cover or stretch (the bash ffman's resize_filter).

Non-square pixels are squared first: scale's force_original_aspect_ratio
ignores the SAR. ``fit`` pads with black, or -- with --bblur -- puts the
picture, covered and blurred, behind itself: in light (``light.py``) from
before the scale, for scaling averages too.
"""

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Final, Literal

from ffman.graph import Filter, Labels, Open
from ffman.graph.light import coded_in, from_light, gaussian, profiled, to_light, with_profile
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import deep, grey, halved, packed, padded, planar, rounded
from ffman.media.probe import Video
from ffman.values import decimal

SCALER: Final = "lanczos+accurate_rnd+full_chroma_int"  # bash's SWS: every rescale's flags
# the auto sigma: a 34.6th of the shorter side of the picture scaled to cover the
# frame -- the blur-fill recipe's boxblur min(h,w)/20, as a Gaussian (decisions.md)
AUTO_BLUR_DIVISOR: Final = 34.6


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
    if source.sar != 1:
        graph = graph.then(Filter("scale", ("iw*sar", "ih", ("flags", SCALER))), _SQUARE)
    match mode:
        case "stretch":
            return graph.then(_scaled(target), *held, _SQUARE), None
        case "cover":
            cover = _scaled(target, ("force_original_aspect_ratio", "increase"))
            return graph.then(cover, *held, Filter("crop", size), _SQUARE), None
        case "fit" if not blurred_fit(mode, bblur):
            fit = _scaled(target, ("force_original_aspect_ratio", "decrease"), *picture.even)
            pad = Filter("pad", (*size, "(ow-iw)/2", "(oh-ih)/2", ("color", "black")))
            if deep(picture.video) and not picture.moving:
                named = planar(picture.video) if odd else padded(picture.video)
                held = (Filter("format", (named,)),)
            return graph.then(fit, *held, pad, _SQUARE), None
        case _:  # fit, the borders the picture blurred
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
    # the source's format after the blur and after the overlay: overlay's format=auto
    # chose one with an alpha plane otherwise; a paletted one scale never outputs
    kept = padded(video) if not picture.moving and halved(video) else video.pix_fmt
    restore = (Filter("format", (kept,)),) if kept not in (None, "pal8") else ()
    back, front, blurred, fitted = (labels.new(n) for n in ("bg", "fg", "bgb", "fgs"))
    own = (labels.new("own"),) if profiled(video) else ()
    ends = (back, front, *own)
    chains = graph.then(Filter("split", (str(len(ends)),))).end(ends)
    behind = Open((back,)).then(
        *to_light(video, clear=picture.clear),
        _covering(source, target),
        Filter("crop", (str(target.width), str(target.height))),
        *((_BLACK,) if measure else gaussian(Fraction(sigma), Fraction(sigma))),
        *from_light(video, clear=picture.clear),
    )
    if own:
        size = Filter("scale", (str(target.width), str(target.height)))
        behind = with_profile(behind, Open(own).then(size), labels, coded_in(clear=picture.clear))
    behind = behind.then(*(() if picture.clear else (*packed(video), *grey(video))), *restore)
    fitted_scale = _scaled(target, ("force_original_aspect_ratio", "decrease"), *picture.even)
    ahead = Open((front,)).then(fitted_scale)
    overlay = Filter("overlay", ("(W-w)/2", "(H-h)/2", ("format", "auto")))
    joined = (*chains, *behind.end((blurred,)), *ahead.end((fitted,)))
    return Open((blurred, fitted), (overlay, *restore, _SQUARE), joined), note
