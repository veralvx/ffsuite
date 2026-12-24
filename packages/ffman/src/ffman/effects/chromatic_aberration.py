"""``--vfx chromatic-aberration``: red and blue apart, growing to the edges.

decisions.md: Effects review.
"""

from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.source import opaque, rgb, tagged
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
            "red and blue 1/135 of the shorter side apart at the edges",
        ),
    ),
)


def build(graph: Open, request: Request, frame: Frame, labels: Labels) -> Open:
    """Green and blue scaled up from the centre, red kept: the shift grows to the edges."""
    w, h = frame.width, frame.height
    px = asked(request, "px") or str(max((frame.shorter + 67) // 135, 1))
    green, blue, red = (labels.new(n) for n in ("cg", "cb", "cr"))
    green2, blue2, red2 = (labels.new(n) for n in ("cg2", "cb2", "cr2"))
    planar = rgb(frame.video)
    split = graph.then(*opaque(frame.video), Filter("extractplanes", ("r+g+b",))).end(
        (red, green, blue)  # its outputs in this order, whatever the flags' (vf_extractplanes.c)
    )
    shown = "1" if frame.squared else f"{frame.sar.numerator}/{frame.sar.denominator}"
    sar = Filter("setsar", (shown,))

    def grown(plane: str, by: int, out: str) -> Chain:
        """Scaled up ``by`` shifts, evenly to each side: else its centre is half a pixel off."""
        half = Fraction(by * int(px), 2 * w)  # of a side
        size = tuple(str(side + 2 * round_half_up(side * half)) for side in (w, h))
        scaled = Filter("scale", (*size, ("flags", "bicubic")))
        return Chain((scaled, Filter("crop", (str(w), str(h))), sar), (plane,), (out,))

    planes = (grown(green, 1, green2), grown(blue, 2, blue2), Chain((sar,), (red,), (red2,)))
    maps = tuple((f"map{i}{part}", str(v)) for i in range(3) for part, v in (("s", i), ("p", 0)))
    merge = Filter("mergeplanes", (*maps, ("format", planar)))
    return Open((green2, blue2, red2), (merge, *tagged(frame.video)), (*split, *planes))
