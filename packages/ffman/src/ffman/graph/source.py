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
_DEEP: Final = re.compile(r"(9|1[0246]|32|48|64|96|128|nv20|xv3[06]|v30x)(?:msb)?(?:le|be)$")
_PER_PIXEL: Final = {
    "48": 16,
    "64": 16,
    "96": 32,
    "128": 32,
    "nv20": 10,
    "xv30": 10,
    "xv36": 12,
    "v30x": 10,
}
_RGB: Final = re.compile(r"rgb|bgr|gbr|pal8")  # but a camera's raw mosaic
# a chroma sample for two or four pixels
_HALVED: Final = re.compile(r"(?:yuv[aj]?4(?!44)|nv(?!24|42)|p[02]|y21|yuyv|uyvy|uyyv|yvyu|v210)")
UNSAID: Final = frozenset({"unknown", "reserved"})  # ffprobe's names for no tag
# swscale loses rows between a deep gbrap and the gbrp of its depth, each slice's last its right
# half (its ff_copyPlane given pixels for bytes, 9.0.2; measured): packed between, exact
PACKED: Final = Filter("format", ("rgb48le",))
_LOSSY: Final = "gbrap16le"
# four planes, the last an alpha: its depth and byte order
_PLANES: Final = re.compile(r"(?:yuva4\d\dp|gbrap)((?:9|1[0246])le|)$")
# every colour the first input's fourth plane, copied: a conversion would round it
_ALPHA_ONLY: Final = tuple(
    pair for plane in "012" for pair in ((f"map{plane}s", "0"), (f"map{plane}p", "3"))
)
_BLACK: Final = Filter("lutrgb", (("r", "0"), ("g", "0"), ("b", "0")))  # drawbox: 8 bits
_NO_MATRIX: Final = ("colorspace", "unknown")
_LEVEL: Final = Filter("setparams", (("range", "pc"), _NO_MATRIX))
# a format with an alpha, its name without one (libavutil/pixdesc.c); a packed one's by its depth
_NO_ALPHA: Final = (("yuva4", "yuv4"), ("gbrap", "gbrp"), ("ya8", "gray"), ("ya", "gray"))
_WHOLE: Final = re.compile(r"(?:p|a8|(?:9|1[0246])le)$")  # its samples whole, 16 bits at most
_PACKED_YUV: Final = ("ayuv", "vuya", "uyva")
# green made the luma: BT.601's (2.5.1), as swscale's grey is
_LUMA: Final = (("gr", "0.299"), ("gg", "0.587"), ("gb", "0.114"))
# mergeplanes' map: the drawn picture's G, B and R, then the other input's one plane
_FOUR: Final = tuple(
    (f"map{plane}{part}", str(at))
    for plane, taken in enumerate(((0, 0), (0, 1), (0, 2), (1, 0)))
    for part, at in zip("sp", taken, strict=True)
)


def halved(video: Video) -> bool:
    """Whether its pixel format holds fewer colours than pixels: a chroma's for two or four."""
    return _HALVED.match(video.pixels) is not None


def rounded(video: Video, width: int, height: int) -> bool:
    """Whether pad and crop, on its colours halved, would round an odd side to an even one."""
    return bool(width % 2 or height % 2) and halved(video)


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
    return _ALPHA.match(video.pixels) is not None


def depth(video: Video) -> int:
    """The bits a component holds: its format names them last, past 8."""
    named = _DEEP.search(video.pixels)
    if named is None:
        return 8
    return _PER_PIXEL.get(named[1]) or int(named[1])


def full_range(video: Video) -> bool:
    """Whether a YUV's or a grey's codes run from the first to the last, as a JPEG's do.

    A grey's do unless said limited, as swscale takes it. An RGB's do too, but its YUV is limited
    unless asked.
    """
    if video.pixels.startswith(("gray", "ya")):
        return video.color_range != "tv"
    said = video.color_range == "pc" or video.pixels.startswith("yuvj")
    return said and _RGB.search(video.pixels) is None


def deep(video: Video) -> bool:
    """Whether it holds more than 8 bits a component."""
    return depth(video) > 8  # noqa: PLR2004 -- a byte's


def rgb(video: Video) -> str:
    """Planar RGB at the source's depth: 8 bits, or 16."""
    return "gbrp16le" if deep(video) else "gbrp"


def opaque(video: Video) -> tuple[Filter, ...]:
    """The source's own frames made ``rgb``, their alpha gone."""
    return (*packed(video), Filter("format", (rgb(video),)))


def grey(video: Video) -> tuple[Filter, ...]:
    """A deep grey source's planar RGB, one plane again: its luma; nothing for another source's.

    swscale's own deep grey is a 256th too light, the last of it clipped, and a lesser depth
    dithered (9.0.2; measured): zscale's are rounded.
    """
    if not (video.pixels.startswith("gray") and deep(video)):
        return ()
    own = Filter("format", (f"gbrp{min(depth(video), 16)}le",))
    return (
        *(Filter("colorchannelmixer", _LUMA), Filter("zscale"), own),
        Filter("extractplanes", ("g",)),
        Filter("setparams", (("colorspace", _matrix(video)),)),  # else called RGB's
    )


def packed(video: Video) -> tuple[Filter, ...]:
    """The step between, where swscale would lose rows (``PACKED``); none where not."""
    return (PACKED,) if video.pix_fmt == _LOSSY else ()


def opaque_format(video: Video) -> str:
    """The source's own format but its alpha."""
    held = video.pixels
    for clear, name in _NO_ALPHA:
        if held.startswith(clear) and _WHOLE.search(held):
            return name + held.removeprefix(clear)
    if held.startswith(_PACKED_YUV):
        return "yuv444p16le" if deep(video) else "yuv444p"
    return rgb(video)


def without_alpha(video: Video) -> tuple[Filter, ...]:
    """The picture in ``opaque_format``: named, for ffmpeg would halve the colours for an alpha."""
    lost = (PACKED,) if deep(video) and video.pixels.startswith("gbrap") else ()
    return (*lost, Filter("format", (opaque_format(video),)))


def planar(video: Video) -> str:
    """Planar RGB at the source's depth, its alpha kept."""
    return _rgba(video) if transparent(video) else rgb(video)


def held_in(video: Video, *, own: bool = False) -> str:
    """The format its colours and its alpha wait in, planes apart: planar RGB, for the effects.

    ``own``: the source's, for a script draws on that, and what it leaves is then exact.
    """
    held = video.pixels
    return held if own and _PLANES.match(held) else _rgba(video)


def aside(
    graph: Open, held: str, labels: Labels, scripts: Sequence[Filter] = ()
) -> tuple[Open, str]:
    """``graph``'s colours, open, and the label its alpha waits on (``rejoined``).

    ``held``: ``held_in``'s. ``scripts``: what draws on the picture past its own shape, seen in the
    alpha too (``_over``).
    """
    colour, whole, alpha = (labels.new(n) for n in ("ac", "aw", "aa"))
    split = graph.then(Filter("format", (held,)), Filter("split")).end((colour, whole))
    bare = Filter("extractplanes", ("a",))
    kept = (
        _over(whole, alpha, held, labels, scripts)
        if scripts
        else (Chain((bare,), (whole,), (alpha,)),)
    )
    return Open((colour,), (PACKED,) if held == _LOSSY else (), (*split, *kept)), alpha


def _over(
    whole: str, alpha: str, held: str, labels: Labels, scripts: Sequence[Filter]
) -> tuple[Chain, ...]:
    """The alpha of ``whole`` under ``scripts``: what shows through both is what neither covers.

    Drawn on a grey of how clear the picture is, less the same drawn on black, is that grey through
    the drawing alone. (The ``ass`` filter's own ``alpha`` blends the picture's with a glyph's: a
    half-clear glyph makes an opaque picture clear.)
    """
    grey, black, seen, own = (labels.new(n) for n in ("ae", "af", "ag", "ah"))
    # an alpha has no matrix: under a rare one (YCgCo) swscale would refuse it, asked between
    bare = (Filter("setparams", (_NO_MATRIX,)),) if held.startswith("yuva") else ()
    bits = _PLANES.sub(r"\1", held)
    clear = Filter("mergeplanes", (*_ALPHA_ONLY, ("format", f"gbrp{bits}")))
    return (
        Chain((*bare, clear, Filter("negate"), Filter("split")), (whole,), (grey, black)),
        Chain(tuple(scripts), (grey,), (seen,)),
        Chain((_BLACK, *scripts), (black,), (own,)),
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


def rejoined(graph: Open, alpha: str, held: str, video: Video, labels: Labels) -> Open:
    """``graph``'s colours under the alpha ``aside`` left, in ``held``.

    A YUV's colours are called full range, of no matrix, as the alpha is, until they are one:
    mergeplanes takes one range and one matrix, and swscale would round the alpha into theirs.
    """
    drawn = labels.new("ad")
    yuv = held.startswith("yuva")
    drawn_in = rgb(video) if held == _rgba(video) else held
    colours = (Filter("format", (drawn_in,)), *((_LEVEL,) if yuv else ()))
    joined = Filter("mergeplanes", (*_FOUR, ("format", held)))
    own = (("range", video.color_range or "unknown"), ("colorspace", _matrix(video)))
    chains = graph.then(*colours).end((drawn,))
    return Open((drawn, alpha), (joined, *tagged(video, own if yuv else ())), chains)


def reserved(video: Video) -> tuple[Filter, ...]:
    """A colour tag of a reserved number made none: ffmpeg's filters refuse its frames."""
    tags = (
        ("color_primaries", video.color_primaries),
        ("color_trc", video.color_transfer),
        ("colorspace", video.color_space),
    )
    unnamed = tuple((key, "unknown") for key, value in tags if value == "reserved")
    return (Filter("setparams", unnamed),) if unnamed else ()


def tagged(video: Video, own: tuple[tuple[str, str], ...] = ()) -> tuple[Filter, ...]:
    """The source's primaries and transfer, named again: mergeplanes' frames say none."""
    said = (("color_primaries", video.color_primaries), ("color_trc", video.color_transfer))
    given = tuple((key, value) for key, value in said if value and value not in UNSAID)
    return (Filter("setparams", (*own, *given)),) if own or given else ()


def _matrix(video: Video) -> str:
    """The source's matrix as ``setparams`` takes it: ``unknown`` where none is said."""
    said = video.color_space
    return "unknown" if said is None or said in UNSAID else said


def _rgba(video: Video) -> str:
    return _LOSSY if deep(video) else "gbrap"
