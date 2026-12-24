"""``--vfx chromatic-aberration``: green and blue magnified past red, in light.

decisions.md: Effects review, Chromatic aberration's magnification.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil
from typing import Final, Self

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import coded_in, from_light, through, to_light
from ffman.values import round_half_up

EFFECT: Final = Effect(
    "chromatic-aberration",
    Stage.LENS,
    "lateral chromatic aberration: red and blue apart, growing to the edges",
    (
        Param(
            "px",
            between(Fraction(1), Fraction(255), integer=True),
            "must be auto or a shift from 1 to 255 px",
            "red and blue 1/135 of the displayed shorter side apart at the farther edges",
        ),
    ),
)
# a side's most, padded, or 1 px of a 4K frame takes 2.9 GB (measured): past it, to half a pixel
_PADDED: Final = 4096
# blue's least at an edge, px: under it a side is left, or 100 rows are padded to 3840 for a 20th
_SEEN: Final = Fraction(1, 16)
_PLANES: Final = "gbr"  # planar RGB's order


@dataclass(frozen=True, slots=True)
class Side:
    """A side padded so that whole pixels grown magnify it as asked, evenly from its centre."""

    own: int
    pad: int  # before it and after
    green: int  # grown, before it and after
    blue: int

    @classmethod
    def of(cls, own: int, scale: Fraction) -> Self:
        """``own`` pixels, green's magnification 1 + ``scale`` and blue's 1 + 2 ``scale``.

        Within ``scale / 2`` of a pixel at the edge, blue twice that: the pad is rounded.
        Past ``_PADDED``, within half a pixel; under ``_SEEN``, none.
        """
        if scale * own < _SEEN:
            return cls(own, 0, 0, 0)
        grown = ceil(scale * own / 2)
        pad = min(round_half_up(grown / scale - Fraction(own, 2)), max(_PADDED - own, 0) // 2)
        whole = own + 2 * pad
        return cls(own, pad, round_half_up(scale * whole / 2), round_half_up(scale * whole))


def build(graph: Open, request: Request, frame: Frame, labels: Labels) -> Open:
    """Green and blue scaled up from the centre, red kept: the shift grows to the edges.

    A transparent picture's alpha (``Frame.clear``) is each colour's, moved with it, and the
    widest of the three: no less would hold them all.
    """
    px = Fraction(asked(request, "px") or max(frame.shown_shorter / 135, 1))
    scale = px / frame.shown_longer
    across, down = Side.of(frame.width, scale), Side.of(frame.height, scale)
    video, clear = frame.video, frame.clear

    def drawn(coded: Open) -> Open:
        lit = coded.then(*to_light(video, clear=clear, padded=_padded(across, down)))
        return _apart(lit, across, down, labels, clear=clear).then(*from_light(video, clear=clear))

    return through(graph, drawn, video, labels, coded_in(clear=clear))


def _padded(across: Side, down: Side) -> tuple[Filter, ...]:
    """The picture's edges repeated around it."""
    if not across.pad and not down.pad:
        return ()
    size = (across.own + 2 * across.pad, down.own + 2 * down.pad, across.pad, down.pad)
    ends = (("left", across), ("right", across), ("top", down), ("bottom", down))
    smeared = (*((end, str(side.pad)) for end, side in ends), ("mode", "smear"))
    return (Filter("pad", tuple(map(str, size))), Filter("fillborders", smeared))


def _apart(lit: Open, across: Side, down: Side, labels: Labels, *, clear: bool) -> Open:
    """A padded picture's red with its green and blue grown, each cropped to the picture's size."""
    ins, outs = (tuple(labels.new(n) for n in names) for names in (_IN, _OUT))
    crop = Filter("crop", (str(across.own), str(down.own)))

    def grown(x: int, y: int) -> Filter:
        size = (across.own + 2 * (across.pad + x), down.own + 2 * (down.pad + y))
        # zimg's bicubic is Catmull-Rom's, which leaves an unmoved picture as it is
        return Filter("zscale", (*map(str, size), ("filter", "bicubic")))

    split = lit.then(Filter("split", ("3",))).end(ins)
    each = ((crop,), (grown(across.green, down.green), crop), (grown(across.blue, down.blue), crop))
    planes = tuple(
        Chain(filters, (here,), (out,)) for filters, here, out in zip(each, ins, outs, strict=True)
    )
    red, green, blue = outs
    both = labels.new("cgb")
    joined = Chain((_plane_of("g", clear=clear),), (green, blue), (both,))
    # red's picture first: the frames, and what they say of the pixels' shape, are the source's
    return Open((red, both), (_plane_of("r", clear=clear),), (*split, *planes, joined))


_IN: Final = ("cr", "cg", "cb")
_OUT: Final = ("cr2", "cg2", "cb2")


def _plane_of(first: str, *, clear: bool) -> Filter:
    """Two pictures as one: the plane ``first`` of the first, the others of the second."""
    kept = ((f"c{i}_opacity", str(int(plane == first))) for i, plane in enumerate(_PLANES))
    # a sharp edge's alpha overshoots 1: it would dim the colours there
    alpha = (("c3_expr", "min(max(A,B),1)"),) if clear else ()
    return Filter("blend", (*kept, *alpha))
