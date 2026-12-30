"""``--vfx crt``: a CRT television showing 240 lines (decisions.md: CRT).

Each line is drawn by a beam, each colour by its own: its spot is a Gaussian in the dark, wider and
flatter the more light it carries. A row holds the light that falls on it from the lines around it.
"""

import math
from collections.abc import Callable
from fractions import Fraction
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import (
    UNWEIGHED,
    coded_in,
    from_light,
    gaussian,
    in_light,
    most,
    through,
    to_light,
    white,
)

EFFECT: Final = Effect(
    "crt", Stage.DISPLAY, "a CRT television at 240 lines: scanlines from the beam"
)

LINES: Final = 240  # a console's or a home computer's frame: one field's, drawn again each time
# A spot is exp(-|d/a|^p) at d line pitches: a, with no light and what a full one adds, and p. Even
# with the light, as a 25V tube's was measured (Morrell and others, Color Television Picture Tubes,
# 1974, figures 5.29 and 5.30: at half its height 1.15, 1.62 and 2.5 mm wide at 0.5, 1 and 2 mA; by
# that and its width at 5%, p is 1.7, 2.6 and 3.4). Chosen: 3.5 mA a full light, p's ends, and the
# size, at which a full line is just white: a white keeps its light
_THIN: Final = Fraction("0.13")
_WIDER: Final = Fraction("0.42")
_SHAPE: Final = 2
_FLATTER: Final = 2
_NEAR: Final = (-1, 0, 1)  # the lines that light a row, from its own: a pitch away, a spot is 2e-5
# across, of a pitch: between the spot's own sigma, 0.09 to 0.32, and a 3 MHz receiver's 0.27
_ACROSS: Final = Fraction("0.25")

_TOP: Final = 65535  # a table's most
_CODES: Final = 1023  # a light's code, in 10 bits: in 8, a row came out up to 0.9 of 255 off
# the steps a row's place in its line is told by, in 8 bits: the lines' own where they are fewer
_PLACES: Final = 255
_SAMPLE: Final = Fraction("0.03")  # pitches: a row's light is summed by no more, a thin spot's 1/4
_STOPS: Final = 3  # exposure's most, either way (vf_exposure.c, n9.0.2)
# gamma(1 + x), x from 0 to 1, to 5e-5 (Abramowitz and Stegun, 6.1.35)
_GAMMA: Final = ("1", "-0.5748646", "0.9512363", "-0.6998588", "0.4245549", "-0.1010678")
_SPLIT: Final = Filter("split")


def build(graph: Open, _request: Request, frame: Frame, labels: Labels) -> Open:
    """The picture at 240 lines, each its beam's, whose width and shape follow its light.

    A transparent picture's light is what is seen of it (``Frame.clear``), under its alpha,
    softened across alike. Of fewer rows than lines, that alone: no line could be told.
    """
    video, clear = frame.video, frame.clear
    across = gaussian(_ACROSS * Fraction(frame.height, LINES) / frame.sar, Fraction(0))
    if frame.height < LINES:
        return in_light(graph, video, labels, across, clear=clear)

    # its lines are counted for one size: a broadcast's may change, a container crop the frame
    sized = graph.then(Filter("scale", (str(frame.width), str(frame.height))))

    def drawn(coded: Open) -> Open:
        own, seen, lines = (labels.new(n) for n in ("ka", "kb", "kc"))
        split = coded.then(*to_light(video, clear=clear), *across, _SPLIT).end((own, seen))
        beams = _beams(Open((seen,), (), split), frame, labels).end((lines,))
        # the first's frames and alpha, the second's colours
        shown = Filter("blend", tuple((f"c{plane}_opacity", "0") for plane in range(3)))
        return Open((own, lines), (shown,), beams).then(*from_light(video, clear=clear))

    return through(sized, drawn, video, labels, coded_in(clear=clear))


def _beams(graph: Open, frame: Frame, labels: Labels) -> Open:
    """A light's lines as their beams leave them on each row, over black."""
    clear, height = frame.clear, frame.height
    peak = most(frame.video)  # made 1: blend's addition gives no more (blend_modes.c, n9.0.2)
    floats = _planes("f32le", clear=clear)
    light, first = labels.new("kl"), labels.new("kf")
    # zimg's triangle: no light below none, as a sharper filter's lobes have
    sampled = Filter("zscale", (("h", str(LINES)), ("filter", "bilinear")))
    chains = graph.then(sampled, *_gained(1 / peak), floats, _SPLIT).end((light, first))
    lit, coded = (tuple(labels.new(n) for _ in _NEAR) for n in ("kn", "ko"))
    places = tuple(labels.new("kp") for _ in _NEAR)
    whole, widths = labels.new("kw"), labels.new("kx")
    each = Filter("split", (str(len(_NEAR)),))
    bounded = _bounded(Open((light,), (), chains), floats, labels)
    code = (  # the colour's own light: a partly clear white's line is a white's
        *(UNWEIGHED if clear else ()),
        *_gained(peak / white(frame.video)),
        Filter("zscale", (("transferin", "linear"), ("transfer", "bt709"))),
        _planes("10le", clear=clear),
    )
    chains = (
        *bounded.then(_SPLIT).end((whole, widths)),
        Chain((each,), (whole,), lit),
        Chain((*code, each), (widths,), coded),
        Chain((*_placed(frame), each), (first,), places),
    )
    spread = Filter("zscale", (("h", str(height)), ("filter", "point")))
    beams = tuple(labels.new("kk") for _ in _NEAR)
    for i, line in enumerate(_NEAR):
        here, width, share = (labels.new(n) for n in ("kh", "ki", "kj"))
        only = Filter("crop", ("iw", str(LINES), "0", str(i)))
        table = _share(line, height)
        shares = (*((f"c{plane}", table) for plane in range(3)), *((("c3", "0"),) if clear else ()))
        chains += (
            Chain((only, spread), (lit[i],), (here,)),
            Chain((only, spread), (coded[i],), (width,)),
            Chain((Filter("lut2", (("d", "16"), *shares)), floats), (width, places[i]), (share,)),
            Chain((_all("multiply"),), (here, share), (beams[i],)),
        )
    two = labels.new("ks")
    chains += (Chain((_all("addition"),), beams[:2], (two,)),)
    return Open((two, beams[2]), (_all("addition"), *_gained(peak * height / LINES)), chains)


def _bounded(graph: Open, floats: Filter, labels: Labels) -> Open:
    """The lines with a dark one above and below: pad takes no floats."""
    lines, one, top, foot = (labels.new(n) for n in ("kd", "ke", "kt", "ku"))
    chains = (
        *graph.then(_SPLIT).end((lines, one)),
        Chain(
            (Filter("crop", ("iw", "1", "0", "0")), _each(lambda _: "0"), floats, _SPLIT),
            (one,),
            (top, foot),
        ),
    )
    return Open((top, lines, foot), (Filter("vstack", ("3",)), floats), chains)


def _placed(frame: Frame) -> tuple[Filter, ...]:
    """Where each row lies in its line, of ``_places``: a picture's first frame, held.

    Its line is the one zimg gives it: its number is scaled as the lines are. swscale makes a float
    16 bits, then its 256th: a code over 255 came out one more from 126 (9.0.2; measured).
    """
    floats, height = _planes("f32le", clear=frame.clear), str(frame.height)
    steps = _places(frame.height)

    def place(plane: str) -> str:
        return f"round({steps}*((Y+0.5)*{LINES}/{height}-{plane}(X,Y)*{LINES}))*256/65535"

    return (
        Filter("trim", (("end_frame", "1"),)),
        Filter("crop", ("1", "ih", "0", "0")),
        _each(lambda _: f"Y/{LINES}"),
        floats,
        Filter("zscale", (("h", height), ("filter", "point"))),
        _each(place),
        floats,  # said, or geq would take the 8 bits
        _planes("", clear=frame.clear),
        Filter("scale", (str(frame.width), height, ("flags", "neighbor"))),
    )


def _places(height: int) -> int:
    """The steps that tell every row's place in its line, where 8 bits hold them."""
    return min(2 * height // math.gcd(height, LINES), _PLACES)


def _share(line: int, height: int) -> str:
    """The share of a line's light on a row, of 65535: its light's code x, the row's place y.

    ``line``: from the row's own, up or down. Summed in ``count`` parts of the row, in ld(5).
    """
    steps, row = _places(height), Fraction(LINES, height)
    count = math.ceil(row / _SAMPLE)
    *factors, gamma = _GAMMA
    for factor in reversed(factors):
        gamma = f"({factor}+{gamma}/ld(2))"
    # ld: 0 the light, 1 the spot's a, 2 its p, 3 the row's middle, 4 the part, 5 their sum
    spot = f"st(0,pow(x/{_CODES},2.4));st(1,{float(_THIN)}+{float(_WIDER)}*ld(0))"
    shape = f"st(2,{_SHAPE}+{_FLATTER}*ld(0));st(3,y/{steps}-{line + 0.5});st(4,0);st(5,0)"
    part = f"(ld(3)+((ld(4)+0.5)/{count}-0.5)*{float(row):.9g})/ld(1)"
    summed = f"while(lt(ld(4),{count}),st(5,ld(5)+exp(-pow(abs({part}),ld(2))));st(4,ld(4)+1))"
    lit = f"round({_TOP}*ld(5)*{float(row / count):.9g}/(2*ld(1)*{gamma}))"
    return f"if(lte(y,{steps}),{spot};{shape};{summed};{lit})"


def _gained(times: float) -> tuple[Filter, ...]:
    """A light multiplied, by as many of exposure's as that takes."""
    stops = math.log2(times)
    if not stops:
        return ()
    count = math.ceil(abs(stops) / _STOPS)
    return (Filter("exposure", (("exposure", f"{stops / count:.9g}"),)),) * count


def _planes(depth: str, *, clear: bool) -> Filter:
    """Planar RGB of a depth, with an alpha where ``clear``."""
    return Filter("format", (f"{'gbrap' if clear else 'gbrp'}{depth}",))


def _each(value: Callable[[str], str]) -> Filter:
    """geq, its three colours' values by their planes' names."""
    return Filter("geq", tuple((plane, value(plane)) for plane in "rgb"))


def _all(mode: str) -> Filter:
    """blend, every plane the same."""
    return Filter("blend", (("all_mode", mode),))
