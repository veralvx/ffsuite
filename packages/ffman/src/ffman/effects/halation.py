"""``--vfx halation``: a red-orange glow around highlights, as on film.

decisions.md: Effects review.
"""

from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.fmt import calc
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.source import deep, rgb

EFFECT: Final = Effect("halation", Stage.LENS, "a red-orange glow around highlights, as on film")


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """The highlights, blurred and tinted red-orange, screened back over the picture."""
    planar = rgb(frame.video)
    # screened in floats where deep: 16 bits squared overflow blend's int, and black turned grey
    # (blend_modes.c, n9.0.2; measured)
    exact = "gbrpf32le" if deep(frame.video) else planar
    whole, bright, glow, base = (labels.new(n) for n in ("ha", "hb", "hc", "hd"))
    split = graph.then(Filter("split")).end((whole, bright))
    highlights = Chain(
        (
            Filter("format", ("gray16le" if deep(frame.video) else "gray",)),
            Filter("lut", (("c0", "clip((val-maxval*179/255)*255/76,0,maxval)"),)),
            Filter("gblur", (("sigma", calc(frame.shorter / 40)), ("steps", "3"))),
            Filter("format", (planar,)),
            Filter("colorchannelmixer", (("gg", "0.35"), ("bb", "0.12"))),
            *([Filter("format", (exact,))] if exact != planar else []),
        ),
        (bright,),
        (glow,),
    )
    under = Chain((Filter("format", (exact,)),), (whole,), (base,))
    blend = Filter("blend", (("all_mode", "screen"), ("all_opacity", "0.6")))
    back = (Filter("format", (planar,)),) if exact != planar else ()
    return Open((base, glow), (blend, *back), (*split, highlights, under))
