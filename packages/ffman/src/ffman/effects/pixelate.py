"""``--vfx pixelate``: square blocks, each its mean light (decisions.md: A mosaic's light)."""

from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Filter, Labels, Open
from ffman.graph.light import in_light
from ffman.graph.source import halved, planar, rgb
from ffman.values import round_half_up

EFFECT: Final = Effect(
    "pixelate",
    Stage.PICTURE,
    "square blocks, each of its mean light",
    (
        Param(
            "size",
            between(Fraction(2), Fraction(1024), integer=True),
            "must be auto or a block size from 2 to 1024 px",
            "~64 blocks across the displayed shorter side",
        ),
    ),
)


_WIDEST: Final = 1024  # pixelize's largest block (vf_pixelize.c, n9.0.2)


def build(graph: Open, request: Request, frame: Frame, labels: Labels) -> Open:
    """Blocks of ``size`` px down the frame, square on screen, and with them the alpha it keeps."""
    down = int(asked(request, "size") or max(frame.shown_shorter // 64, 2))
    # a block past pixelize's widest is filled in equal parts, rounded up: none left at the edge
    across = min(round_half_up(down / frame.sar), frame.width) or 1
    parts = -(-across // _WIDEST)
    part = -(-across // parts)
    means = _means(part * parts, part, down, clear=frame.clear)
    lit = in_light(graph, frame.video, labels, (means,), clear=frame.clear)
    # at its own depth before the fill: dithered to it after, a block was of two codes
    held = Filter("format", (planar(frame.video) if frame.clear else rgb(frame.video),))
    fill = Filter("pixelize", (("w", str(part)), ("h", str(down)), ("mode", "max")))
    # where the source halves its colours, one of two blocks' taken by the conversion that follows,
    # not the two blended (measured: a tenth of the range off, a block's edge of 10 bits)
    crisp = (Filter("scale", (("flags", "neighbor"),)),) if halved(frame.video) else ()
    return lit.then(held, fill, *crisp)


def _means(across: int, part: int, down: int, *, clear: bool) -> Filter:
    """Each block's mean at the first pixel of its parts, and 0 elsewhere, which ``fill`` covers.

    ``pixelize`` averages no floats. ``geq``'s ``psum`` is a plane's sum from its corner, in
    doubles; past the picture it goes on as if mirrored, so a last, partial block is cut.
    """
    left, right = f"st(0,trunc(X/{across})*{across}-1)", f"st(1,min(ld(0)+{across},W-1))"
    above, below = "st(2,Y-1)", f"st(3,min(ld(2)+{down},H-1))"
    whole = "psum(ld(1),ld(3))-psum(ld(0),ld(3))-psum(ld(1),ld(2))+psum(ld(0),ld(2))"
    mean = f"{left};{right};{above};{below};({whole})/((ld(1)-ld(0))*(ld(3)-ld(2)))"
    each = f"if(mod(Y,{down}),0,if(mod(X,{part}),0,{mean}))"
    return Filter("geq", tuple((plane, each) for plane in ("rgba" if clear else "rgb")))
