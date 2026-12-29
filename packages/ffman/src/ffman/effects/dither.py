"""``--vfx dither``: an N-colour palette made for the content, ordered dither.

decisions.md: A dither's threshold, A palette's hidden colours.

Its palette is a pass of its own (``palette_graph``); the stages chain it.
"""

import math
from fractions import Fraction
from typing import Final

from ffman.effects.spec import Effect, Param, Request, Stage, asked, between
from ffman.graph import Chain, Filter, Graph, Labels, Open
from ffman.graph.palette import seen, shown

EFFECT: Final = Effect(
    "dither",
    Stage.DISPLAY,
    "an N-colour palette made for the content, ordered dither",
    (
        Param(
            "colours",
            between(Fraction(2), Fraction(256), integer=True),
            "must be auto or a palette size from 2 to 256 colours",
            "16",
        ),
    ),
)

# the threshold's reach, over the palette's size to the power 2/3: measured (vfx-dither)
_REACH: Final = 0.32
# Bayer's 8x8 (1973), the bits of X xor Y and of Y taken in turn
_BAYER: Final = (
    "(st(0,bitor(X,Y)-bitand(X,Y))*0+bitand(ld(0),1)*32+bitand(Y,1)*16+bitand(ld(0),2)*4"
    "+bitand(Y,2)*2+bitand(ld(0),4)/2+bitand(Y,4)/4)"
)
# a code, taken as sRGB's, to the cube root of its light and back: the scale of Oklab, by which
# paletteuse takes the nearest colour, whatever the picture's own curve (palette.c, n9.0.2)
_CODE: Final = "val/65535"
_LIGHT: Final = f"if(lte({_CODE},0.04045),{_CODE}/12.92,pow(({_CODE}+0.055)/1.055,2.4))"
_EVEN: Final = f"65535*pow({_LIGHT},1/3)"
_CODED: Final = (
    f"if(lte({_CODE},pow(0.0031308,1/3)),12.92*pow({_CODE},3),1.055*pow({_CODE},3/2.4)-0.055)"
)
_BACK: Final = f"256*round(255*{_CODED})"  # whole 8-bit codes: swscale would dither to them

_WIDENED: Final = (Filter("zscale"), Filter("format", ("gbrp16le",)))  # white whole: not swscale's
# another colour, and not palettegen's own rounding of it: of all 2^24, those its Oklab gives back
# changed are so in two planes at most, by a code (palette.c, n9.0.2; one is by 2). A third for a
# plane a code off, summed in each: white where all three are, as a grey's next, or one by more
_OFF: Final = "if(gt(val,1),255,85*val)"
_OTHER: Final = "255*eq(val,255)"
_SUM: Final = Filter("colorchannelmixer", tuple((into + of, "1") for into in "rgb" for of in "rgb"))
_CODES: Final = Filter("format", ("gbrp",))  # what paletteuse reads: 8 bits
_NEAREST: Final = Filter("paletteuse", (("dither", "none"),))


def dithered(requests: tuple[Request, ...]) -> str | None:
    """The dither's palette size, if it runs (auto: 16)."""
    dither = next((r for r in requests if r.effect.name == "dither"), None)
    return None if dither is None else (asked(dither, "colours") or "16")


def palette_graph(
    before: Open, colours: str, labels: Labels, *, clear: bool = False, whole: bool = False
) -> Graph:
    """The palette pass: the picture as the dither sees it, its palette made (fx_palette).

    ``clear``: its transparency is kept, so what is seen counts, and a black palette follows for a
    picture never seen at all (the first is the one written). ``whole``: for a GIF (``seen``).
    """
    made = Filter(
        "palettegen",
        (("max_colors", colours), ("stats_mode", "full"), ("reserve_transparent", "0")),
    )
    if not clear:
        return before.then(made).close("p")
    own, none = labels.new("dp"), labels.new("db")
    black = Chain((Filter("color", (("c", "black"), ("s", "16x16"), ("d", "1"))),), (), (none,))
    counted = seen(shown(before, labels, whole=whole), labels, whole=whole).then(made).end((own,))
    return Open((own, none), (Filter("concat"),), (*counted, black)).close("p")


def use_palette(graph: Open, palette: str, colours: str, labels: Labels) -> Open:
    """``graph`` in the palette's colours, arriving on ``palette``: each pixel's nearest, dithered.

    A pixel of a colour the palette has, to its rounding, is left as it is. ``maskedmerge`` gives
    its first input's frames, the picture's own: an ICC profile, which lutrgb drops, stays.
    """
    own, picture, moved, other = (labels.new(n) for n in ("do", "dp", "dm", "dx"))
    known, last, into = (labels.new(n) for n in ("dk", "dl", "di"))
    apart = labels.new("da")
    chains = (
        *graph.then(_CODES, Filter("split", ("3",))).end((own, apart, picture)),
        Chain((Filter("split"),), (palette,), (known, last)),
        *_unknown(Open((apart,)), known, labels).end((other,)),
        *_moved(Open((picture,)), int(colours), labels).end((moved,)),
        Chain((Filter("maskedmerge"),), (own, moved, other), (into,)),
    )
    return Open((into, last), (_NEAREST,), chains)


def _unknown(graph: Open, palette: str, labels: Labels) -> Open:
    """White where ``graph``'s colour is none of the palette's: its nearest is another."""
    own, near, given = (labels.new(n) for n in ("dw", "dn", "dg"))
    chains = (
        *graph.then(Filter("split")).end((own, near)),
        Chain((_NEAREST, _CODES), (near, palette), (given,)),
    )
    differs = Filter("blend", (("all_mode", "difference"),))
    return Open(
        (own, given), (differs, _each("lutrgb", _OFF), _SUM, _each("lutrgb", _OTHER)), chains
    )


def _moved(graph: Open, colours: int, labels: Labels) -> Open:
    """``graph`` by Bayer's threshold (8x8), which holds still from frame to frame.

    Added where a step looks the same in the dark as in the light, and less for more colours, which
    lie closer: paletteuse's own is added to the codes, whatever the palette.
    """
    even, first, root, tile = (labels.new(n) for n in ("de", "df", "dr", "dt"))
    reach = _REACH * math.pow(colours, -2 / 3)
    threshold = _each("geq", f"32768+65535*{reach:.6g}*(({_BAYER}+0.5)/64-0.5)")
    chains = (
        *graph.then(*_WIDENED, Filter("split")).end((even, first)),
        # one frame, held under the others by blend
        Chain((Filter("trim", (("end_frame", "1"),)), threshold), (first,), (tile,)),
        Chain((_each("lutrgb", _EVEN),), (even,), (root,)),
    )
    added = Filter("blend", (("all_mode", "grainmerge"),))
    return Open((root, tile), (added, _each("lutrgb", _BACK), _CODES), chains)


def _each(name: str, value: str) -> Filter:
    """A filter that gives red, green and blue the same expression."""
    return Filter(name, tuple((plane, value) for plane in "rgb"))
