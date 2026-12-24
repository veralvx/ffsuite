"""``--vfx halation``: a red-orange glow around lights, as on film (decisions.md: Halation).

Light that passes the emulsion comes back from the film's base and exposes it again around where it
fell: the red-sensitive layer, the deepest, most, the green one less, the blue one hardly. Each
layer by its own colour, whatever the light: no threshold, and a blue light has no glow.
"""

from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import coded_in, from_light, gaussian, through, to_light

EFFECT: Final = Effect("halation", Stage.LENS, "a red-orange glow around highlights, as on film")
# what comes back of a layer's light: a film's of a weak antihalation layer (spektrafilm 3bb2c2d,
# params_builder.py), one of none 0.3 and 0.1. No film's is published
_RED: Final = Fraction("0.08")
_GREEN: Final = Fraction("0.02")
_GLOWING: Final = 0b0101  # gblur's planes: green, the first, and red, the third
_ALPHA: Final = 0b1000


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """Red and green with what comes back of them, in light, over it all: an even area is as it was.

    A transparent picture's alpha (``Frame.clear``) grows by the red's glow, the wider, and is
    nowhere less.
    """
    # a 0.125 mm base's, by its Fresnel reflections, is within 0.022 of a Gaussian of 0.385 mm at
    # an edge: 1/36 of Super 35's 16:9, 1/42 of Academy's
    sigmas = frame.round_on_screen(frame.shown_shorter / 40)
    video, clear = frame.video, frame.clear

    def drawn(coded: Open) -> Open:
        own, back, glow = (labels.new(n) for n in ("ha", "hb", "hc"))
        split = coded.then(*to_light(video, clear=clear), Filter("split")).end((own, back))
        blurred = gaussian(*sigmas, planes=_GLOWING | _ALPHA if clear else _GLOWING)
        chains = (*split, Chain(blurred, (back,), (glow,)))
        return Open((own, glow), (_exposed(clear=clear),), chains).then(
            *from_light(video, clear=clear)
        )

    return through(graph, drawn, video, labels, coded_in(clear=clear))


def _exposed(*, clear: bool) -> Filter:
    """The picture and its glow as one: the first input's share of each plane, green, blue, red."""
    shares = (("c0_opacity", _kept(_GREEN)), ("c1_opacity", "1"), ("c2_opacity", _kept(_RED)))
    alpha = (("c3_expr", f"A+(1-{_kept(_RED)})*max(B-A,0)"),) if clear else ()
    return Filter("blend", (*shares, *alpha))


def _kept(back: Fraction) -> str:
    """The share of a layer's exposure that is the light's own."""
    return f"{float(1 / (1 + back)):.9g}"
