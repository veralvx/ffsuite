"""``--vfx blur``: the picture blurred in light, round on screen (decisions.md: Blurs review)."""

from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Labels, Open
from ffman.graph.light import gaussian, in_light

EFFECT: Final = Effect(
    "blur",
    Stage.PICTURE,
    "blur the picture, in light (a near-Gaussian)",
    (
        Param(
            "sigma",
            between(Fraction(0), Fraction(1024), integer=False, low_open=True),
            "must be auto or a sigma above 0, up to 1024",
            "1% of the displayed shorter side",
        ),
    ),
)


def build(graph: Open, request: Request, frame: Frame, labels: Labels) -> Open:
    """The picture blurred, and with it the alpha it keeps (``Frame.clear``)."""
    down = Fraction(asked(request, "sigma") or frame.shown_shorter / 100)
    # round on screen, but for a line blurred by its width and more, all but flat: no filter past it
    across = min(down / frame.sar, Fraction(max(frame.width, down)))
    return in_light(graph, frame.video, labels, gaussian(across, down), clear=frame.clear)
