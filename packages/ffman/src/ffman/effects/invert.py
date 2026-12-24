"""``--vfx invert``: each colour's code taken from white's (decisions.md: An inversion).

The coded value, not the light, as CSS's ``invert()`` (Filter Effects 1), GIMP and Photoshop: a
grey stays a grey as bright. 1 - R, 1 - G and 1 - B are 1 - Y, -Cb and -Cr, so a Y'CbCr picture is
inverted as it is, to the code. An HDR one's white is BT.2408's 203 nits, not its curve's peak.
"""

import re
from typing import Final

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Request, Stage
from ffman.graph import Filter, Labels, Open
from ffman.graph.light import HDR, HLG, HLG_WHITE, PQ, WHITE, through
from ffman.graph.source import depth, opaque, rounded
from ffman.media.probe import Video

EFFECT: Final = Effect("invert", Stage.PICTURE, "invert the colours")

# The formats of ffmpeg's lut (each Y'CbCr) and negate (vf_lut.c, vf_negate.c, n9.0.2; a test asks
# ffmpeg), their bytes in either order
_DEEP: Final = r"(?:(?:9|1[0246])[bl]e)?"
_YUV: Final = re.compile(
    rf"(?:yuv4\d\dp|gray){_DEEP}|yuvj4(?:20|22|40|44)p|yuva4(?:20|22|44)p(?:16[bl]e)?"
)
_PACKED: Final = r"rgb24|bgr24|rgba|bgra|argb|abgr|(?:rgb48|rgba64)[bl]e"
_RGB: Final = re.compile(rf"{_PACKED}|gbrp{_DEEP}|gbrap(?:1[026][bl]e)?")
# The code whose complement a component's is, in 8 bits: black's and white's together, and twice
# the chroma's centre (H.273, equations 30 to 32 and 36 to 38)
_LIMITED, _CHROMA = 16 + 235, 2 * 128
# Matrices whose Y'CbCr is no weighted sum of R, G and B's codes, or not of as many bits (H.273,
# table 4), by ffmpeg's names: swscale has none of them, and refuses
_OTHERWISE: Final = frozenset(
    {"bt2020c", "chroma-derived-c", "ictcp", "ipt-c2", "smpte2085", "ycgco-re", "ycgco-ro"}
)
_CLIPPED: Final = re.compile(r"gbrap\d")  # lut's top there, 1020 of 1023, is its alpha's too
_GAMMA: Final = 2.4  # a display's (BT.1886)


def build(graph: Open, _request: Request, frame: Frame, _: Labels) -> Open:
    """The colours inverted in RGB, after what leaves it in RGB."""
    return in_rgb(graph, frame.video)


def in_rgb(graph: Open, video: Video) -> Open:
    """The colours inverted in RGB, at the source's depth, opaque."""
    held = opaque(video)
    if video.color_transfer not in HDR:
        return graph.then(*held, Filter("negate"))
    curve = _pq() if video.color_transfer == "smpte2084" else _hlg()
    turned = Filter("lutrgb", tuple((component, curve) for component in "rgb"))
    # 16 bits, as the curves read. No profile to keep: ffmpeg names an image's PQ or has its profile
    return graph.then(*held, Filter("format", ("gbrp16le",)), turned)


def first(graph: Open, frame: Frame, labels: Labels) -> Open | None:
    """The source's own picture inverted ``as_it_is``; None where RGB must do."""
    video = frame.video
    filters = as_it_is(video)
    # a resize to an odd side made it RGB: its halved colours named here would reach back there
    if not filters or (frame.squared and rounded(video, frame.width, frame.height)):
        return None
    named, turned = filters
    if turned.name == "negate":  # keeps an image's profile
        return graph.then(named, turned)
    return through(graph, lambda own: own.then(*filters), video, labels, _named(video))


def as_it_is(video: Video) -> tuple[Filter, ...]:
    """The source's picture inverted in its own format, its alpha left; none where RGB must do.

    ``lut`` is told the codes: its own ``negval`` goes by the format's name, not the range said.
    """
    held, said = _named(video), video.color_range
    known = _RGB.fullmatch(held) or _YUV.fullmatch(held)
    if known is None or video.color_transfer in HDR:
        return ()
    alike = known.re is _RGB or held.startswith("gray")  # each component black to white
    named = Filter("format", (held,))
    if alike and said != "tv":
        return (named, Filter("negate"))
    unfit = _CLIPPED.match(held) if alike else video.color_space in _OTHERWISE
    if unfit:
        return ()
    bits = depth(video)
    full = said == "pc" or held.startswith("yuvj")
    luma = (1 << bits) - 1 if full else _LIMITED << bits - 8
    others = luma if alike else _CHROMA << bits - 8
    codes = (luma,) if held.startswith("gray") else (luma, others, others)
    return (named, Filter("lut", tuple((f"c{i}", f"{code}-val") for i, code in enumerate(codes))))


def _named(video: Video) -> str:
    """Its format, in the byte order lut and negate take: the same samples."""
    return re.sub("be$", "le", video.pixels)


def _pq() -> str:
    """A PQ code's inverse: as what 203 nits make white is inverted at a display's 2.4."""
    m1, m2, c1, c2, c3 = PQ
    light = f"pow(max(ld(0)-{c1:.10g},0)/({c2:.10g}-{c3:.10g}*ld(0)),{1 / m1:.10g})"
    turned = f"max(1-pow({light}/{WHITE},{1 / _GAMMA:.10g}),0)"
    weighed = f"pow({WHITE}*pow({turned},{_GAMMA}),{m1:.10g})"
    return (
        f"st(0,pow(val/65535,{1 / m2:.10g}));st(1,{weighed});"
        f"65535*pow(({c1:.10g}+{c2:.10g}*ld(1))/(1+{c3:.10g}*ld(1)),{m2:.10g})+0.5"
    )


def _hlg() -> str:
    """An HLG code's: its scene's light shown at a power of 1.2 (BT.2100), half the 2.4."""
    a, b, c = HLG
    light = f"if(lte(ld(0),0.5),ld(0)*ld(0)/3,(exp((ld(0)-{c:.10g})/{a})+{b:.10g})/12)"
    turned = f"{HLG_WHITE}*pow(max(1-sqrt({light}/{HLG_WHITE}),0),2)"
    coded = f"if(lte(ld(1),1/12),sqrt(3*ld(1)),{a}*log(12*ld(1)-{b:.10g})+{c:.10g})"
    return f"st(0,val/65535);st(1,{turned});65535*{coded}+0.5"
