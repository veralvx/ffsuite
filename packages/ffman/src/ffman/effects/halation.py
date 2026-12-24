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


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """Red and green with what comes back of them, in light, over it all: an even area is as it was.

    A transparent picture's alpha (``Frame.clear``) is nowhere less, and past its shape what the
    glow's light needs: a black shape has none.
    """
    # a 0.125 mm base's, by its Fresnel reflections, is within 0.022 of a Gaussian of 0.385 mm at
    # an edge: 1/36 of Super 35's 16:9, 1/42 of Academy's
    sigmas = frame.round_on_screen(frame.shown_shorter / 40)
    video, clear = frame.video, frame.clear

    def drawn(coded: Open) -> Open:
        own, back, glow = (labels.new(n) for n in ("ha", "hb", "hc"))
        split = coded.then(*to_light(video, clear=clear), Filter("split")).end((own, back))
        blurred = Open((back,), gaussian(*sigmas, planes=_GLOWING), split)
        chains = (_covering(blurred, labels) if clear else blurred).end((glow,))
        return Open((own, glow), (_exposed(clear=clear),), chains).then(
            *from_light(video, clear=clear)
        )

    return through(graph, drawn, video, labels, coded_in(clear=clear))


def _covering(glow: Open, labels: Labels) -> Open:
    """A blurred light, its alpha the most of it that either colour gives back, by red's share."""
    ins, outs = (tuple(labels.new(n) for n in names) for names in (("hd", "he"), ("hf", "hg")))
    green = _back(_GREEN) / _back(_RED)
    alphas = ((("ar", "1"), ("aa", "0")), (("ag", f"{float(green):.9g}"), ("aa", "0")))
    each = tuple(
        Chain((Filter("colorchannelmixer", alpha),), (here,), (out,))
        for alpha, here, out in zip(alphas, ins, outs, strict=True)
    )
    larger = Filter("blend", (("c3_mode", "lighten"),))
    return Open(outs, (larger,), (*glow.then(Filter("split")).end(ins), *each))


def _exposed(*, clear: bool) -> Filter:
    """The picture and its glow as one: the first input's share of each plane, green, blue, red."""
    kept = (("c0", _GREEN), ("c1", Fraction(0)), ("c2", _RED))
    shares = tuple((f"{plane}_opacity", f"{float(1 - _back(of)):.9g}") for plane, of in kept)
    alpha = (("c3_mode", "lighten"), ("c3_opacity", f"{float(_back(_RED)):.9g}")) if clear else ()
    return Filter("blend", (*shares, *alpha))


def _back(given: Fraction) -> Fraction:
    """The share of a layer's exposure that came back."""
    return given / (1 + given)
