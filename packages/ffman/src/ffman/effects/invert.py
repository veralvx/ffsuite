"""``--vfx invert``: the colours inverted, in RGB (decisions.md: Effects review)."""

from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Filter, Labels, Open
from ffman.graph.source import rgb

EFFECT: Final = Effect("invert", Stage.PICTURE, "invert the colours, in RGB")


def build(graph: Open, _request: Request, frame: Frame, _: Labels) -> Open:
    """The colours inverted, in RGB: ``negate``, at the source's depth."""
    return graph.then(Filter("format", (rgb(frame.video),)), Filter("negate"))
