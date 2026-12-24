"""``--vfx blur``: the picture blurred in light, round on screen (decisions.md: Blurs review)."""

from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Filter, Labels, Open
from ffman.graph.light import from_light, gaussian, profiled, to_light, with_profile
from ffman.graph.source import PACKED, rgb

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
    """The picture blurred, opaque: weighed by its alpha where that is kept (``Frame.clear``)."""
    # packed between: swscale loses rows from one planar form to the other (``PACKED``)
    bare = (PACKED, Filter("format", (rgb(frame.video),))) if frame.clear else ()
    return blurred(graph, request, frame, labels).then(*bare)


def blurred(graph: Open, request: Request, frame: Frame, labels: Labels) -> Open:
    """The picture blurred, and with it the alpha it keeps (``Frame.clear``)."""
    down = Fraction(asked(request, "sigma") or min(frame.width * frame.sar, frame.height) / 100)
    # round on screen, but for a line blurred by its width and more, all but flat: no filter past it
    across = min(down / frame.sar, Fraction(max(frame.width, down)))
    there = to_light(frame.video, clear=frame.clear)
    back = from_light(frame.video, clear=frame.clear)
    soft = (*there, *gaussian(across, down), *back)
    if not profiled(frame.video):
        return graph.then(*soft)
    own, bare = labels.new("bo"), labels.new("bs")
    split = graph.then(Filter("split")).end((own, bare))
    return with_profile(Open((bare,), soft, split), Open((own,)), labels, clear=frame.clear)
