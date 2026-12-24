"""What the source's own picture asks of a graph: its fields, its depth, its transparency."""

import re
from collections.abc import Sequence
from typing import Final

from ffman.graph import Chain, Filter, Labels, Open
from ffman.media.probe import Video

INTERLACED: Final = frozenset({"tt", "bb", "tb", "bt"})  # ffprobe's field orders of two fields
# a frame a pair of fields, the rate kept
DEINTERLACE: Final = Filter("bwdif", (("mode", "send_frame"), ("parity", "auto"), ("deint", "all")))
# ffmpeg's pixel formats with an alpha component (libavutil/pixdesc.c, n9.0.2; a test asks
# ffmpeg); pal8's colours may have one
_ALPHA: Final = re.compile(r"rgba|bgra|argb|abgr|gbrap|yuva|ayuv|vuya|uyva|ya\d|yaf|pal8")
# a depth past 8 bits: a component's, or an RGB's pixel's, then its byte order
_DEEP: Final = re.compile(r"(?:9|1[0246]|32|48|64|96|128|nv20|xv3[06])(?:msb)?(?:le|be)$|v30xle$")
# a chroma sample for two or four pixels
_HALVED: Final = re.compile(r"(?:yuv[aj]?4(?!44)|nv(?!24|42)|p[02]|y21|yuyv|uyvy|uyyv|yvyu|v210)")
_UNSAID: Final = frozenset({"unknown", "reserved"})  # ffprobe's names for no tag
# each colour made the alpha
_ALPHAS: Final = (("rr", "0"), ("ra", "1"), ("gg", "0"), ("ga", "1"), ("bb", "0"), ("ba", "1"))
# swscale loses rows between gbrap16le and gbrp16le, each slice's last its right half (its
# ff_copyPlane given pixels for bytes, 9.0.2; measured): packed between, exact
PACKED: Final = Filter("format", ("rgb48le",))
_LOSSY: Final = "gbrap16le"
# mergeplanes' map: the drawn picture's G, B and R, then the other input's one plane
_FOUR: Final = tuple(
    (f"map{plane}{part}", str(at))
    for plane, taken in enumerate(((0, 0), (0, 1), (0, 2), (1, 0)))
    for part, at in zip("sp", taken, strict=True)
)


def halved(video: Video) -> bool:
    """Whether its pixel format holds fewer colours than pixels: a chroma's for two or four."""
    return _HALVED.match(video.pix_fmt or "") is not None


def interlaced(video: Video) -> bool:
    """Whether its frames hold two fields, two moments: a scale or an effect would mix them.

    One turned a quarter is not: ffmpeg turns it first, and its fields are columns.
    """
    return video.field_order in INTERLACED and not _turned(video)


def fields_note(video: Video) -> str | None:
    """What is told of an interlaced picture's fields; None of another's."""
    if video.field_order not in INTERLACED:
        return None
    if _turned(video):
        return "interlaced, and turned by its display matrix: its fields left as they are"
    return "interlaced: deinterlaced, a frame a pair of fields"


def _turned(video: Video) -> bool:
    """Whether by a quarter: a half turn leaves its fields rows, which ``bwdif`` joins as well."""
    return video.rotation not in {None, "0", "180", "-180"}


def transparent(video: Video) -> bool:
    """Whether its pixel format holds an alpha."""
    return _ALPHA.match(video.pix_fmt or "") is not None


def deep(video: Video) -> bool:
    """Whether it holds more than 8 bits a component: its format names the depth last."""
    return _DEEP.search(video.pix_fmt or "") is not None


def rgb(video: Video) -> str:
    """Planar RGB at the source's depth: 8 bits, or 16."""
    return "gbrp16le" if deep(video) else "gbrp"


def opaque(video: Video) -> tuple[Filter, ...]:
    """The source's own frames made ``rgb``, their alpha gone."""
    return (*packed(video), Filter("format", (rgb(video),)))


def packed(video: Video) -> tuple[Filter, ...]:
    """The step between, where swscale would lose rows (``PACKED``); none where not."""
    return (PACKED,) if video.pix_fmt == _LOSSY else ()


def planar(video: Video) -> str:
    """Planar RGB at the source's depth, its alpha kept."""
    return _rgba(video) if transparent(video) else rgb(video)


def aside(
    graph: Open, video: Video, labels: Labels, scripts: Sequence[Filter] = ()
) -> tuple[Open, str]:
    """``graph``'s colours, open, and the label its alpha waits on (``rejoined``).

    ``scripts``: what draws on the picture past its own shape, seen in the alpha too (``_over``).
    """
    colour, whole, alpha = (labels.new(n) for n in ("ac", "aw", "aa"))
    split = graph.then(Filter("format", (_rgba(video),)), Filter("split")).end((colour, whole))
    bare = Filter("extractplanes", ("a",))
    kept = (
        _over(whole, alpha, video, labels, scripts)
        if scripts
        else (Chain((bare,), (whole,), (alpha,)),)
    )
    return Open((colour,), _unclear(video), (*split, *kept)), alpha


def _unclear(video: Video) -> tuple[Filter, ...]:
    """What goes from ``_rgba`` before ``rgb``: packed, where deep."""
    return (PACKED,) if deep(video) else ()


def _over(
    whole: str, alpha: str, video: Video, labels: Labels, scripts: Sequence[Filter]
) -> tuple[Chain, ...]:
    """The alpha of ``whole`` under ``scripts``: what shows through both is what neither covers.

    Drawn on a grey of how clear the picture is, less the same drawn on black, is that grey through
    the drawing alone. (The ``ass`` filter's own ``alpha`` blends the picture's with a glyph's: a
    half-clear glyph makes an opaque picture clear.)
    """
    grey, black, seen, own = (labels.new(n) for n in ("ae", "af", "ag", "ah"))
    clear = Filter("colorchannelmixer", _ALPHAS)
    dark = Filter("drawbox", (("color", "black"), ("t", "fill")))
    return (
        Chain(
            (
                clear,
                Filter("negate"),
                *_unclear(video),
                Filter("format", (rgb(video),)),
                Filter("split"),
            ),
            (whole,),
            (grey, black),
        ),
        Chain(tuple(scripts), (grey,), (seen,)),
        Chain((dark, *scripts), (black,), (own,)),
        Chain(
            (
                Filter("blend", (("all_mode", "subtract"),)),
                Filter("extractplanes", ("g",)),
                Filter("negate"),
            ),
            (seen, own),
            (alpha,),
        ),
    )


def rejoined(graph: Open, alpha: str, video: Video, labels: Labels) -> Open:
    """``graph``'s colours under the alpha ``aside`` left."""
    drawn = labels.new("ad")
    chains = graph.then(Filter("format", (rgb(video),))).end((drawn,))
    joined = Filter("mergeplanes", (*_FOUR, ("format", _rgba(video))))
    return Open((drawn, alpha), (joined, *tagged(video)), chains)


def tagged(video: Video) -> tuple[Filter, ...]:
    """The source's primaries and transfer, named again: mergeplanes' frames say none."""
    said = (("color_primaries", video.color_primaries), ("color_trc", video.color_transfer))
    given = tuple((key, value) for key, value in said if value and value not in _UNSAID)
    return (Filter("setparams", given),) if given else ()


def _rgba(video: Video) -> str:
    return _LOSSY if deep(video) else "gbrap"
