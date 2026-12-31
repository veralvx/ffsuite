"""What the source's own picture asks of a graph: its fields, its depth, its transparency."""

import re
from collections.abc import Sequence
from typing import Final

from ffman.graph import Chain, Filter, Labels, Open
from ffman.media.probe import UNSAID, Video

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
# whose decoders may say the colours come multiplied by the alpha (libjxldec.c, exr.c, n9.0.2)
_MULTIPLIED: Final = frozenset({"jpegxl", "jpegxl_anim", "exr"})
# swscale loses rows between a deep gbrap and the gbrp of its depth, each slice's last its right
# half (its ff_copyPlane given pixels for bytes, 9.0.2; measured): packed between, exact
PACKED: Final = Filter("format", ("rgb48le",))
_LOSSY: Final = "gbrap16le"
# four planes, the last an alpha: its depth and byte order
PLANES: Final = re.compile(r"(?:yuva4\d\dp|gbrap)((?:9|1[0246])le|)$")
# what pad takes, of more than 8 bits little-endian alone (libavfilter/drawutils.c, 9.0.2; measured)
_PADDED: Final = re.compile(
    r"(yuv[aj]?444p|(?:yuva?444p|gbra?p|gray|ya)(?:9|1[0246])|rgb48)([bl]e)?"
)
_SHARED: Final = re.compile(r"(?<=[vaj])4[1-4][0-4](?=p)")  # how many colours for its pixels
LEVEL: Final = Filter("setparams", (("range", "pc"), ("colorspace", "unknown")))
_NO_MATRIX: Final = Filter("setparams", (("colorspace", "unknown"),))
# a format with an alpha, its name without one (libavutil/pixdesc.c); a packed one's by its depth
_NO_ALPHA: Final = (("yuva4", "yuv4"), ("gbrap", "gbrp"), ("ya8", "gray"), ("ya", "gray"))
_WHOLE: Final = re.compile(r"(?:p|a8|(?:9|1[0246])le)$")  # its samples whole, 16 bits at most
_PACKED_YUV: Final = ("ayuv", "vuya", "uyva")
# matrices whose Y'CbCr is no weighted sum of R, G and B's codes, or not of as many bits (H.273,
# table 4), by ffmpeg's names
UNWEIGHTED: Final = frozenset(
    {"bt2020c", "chroma-derived-c", "ictcp", "ipt-c2", "smpte2085", "ycgco-re", "ycgco-ro"}
)
# those the ass filter has not, or has wrong: it draws bt2020c as if it were bt2020nc (csp.c,
# drawutils.c, 9.0.2)
_UNDRAWN: Final = UNWEIGHTED | {"chroma-derived-nc"}
_UNSCALED: Final = _UNDRAWN | {"ycgco"}  # those swscale has not, and refuses (format.c, 9.0.2)
# how many times its luma goes in the codes' range, for the bits its chromas have over it
_SHORT_LUMA: Final = {"ycgco-re": 4, "ycgco-ro": 2}
# green made the luma: BT.601's (2.5.1), as swscale's grey is
_LUMA: Final = (("gr", "0.299"), ("gg", "0.587"), ("gb", "0.114"))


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

    An RGB's do too, but its YUV is limited unless asked.
    """
    said = video.color_range == "pc" or video.pixels.startswith("yuvj")
    return said and not is_rgb(video)


def deep(video: Video) -> bool:
    """Whether it holds more than 8 bits a component."""
    return depth(video) > 8  # noqa: PLR2004 -- a byte's


def rgb(video: Video) -> str:
    """Planar RGB at the source's depth: 8 bits, or 16."""
    return "gbrp16le" if deep(video) else "gbrp"


def opaque(video: Video) -> tuple[Filter, ...]:
    """The source's own frames made ``rgb``, their alpha gone."""
    return (*packed(video), Filter("format", (rgb(video),)))


def widened(video: Video) -> tuple[Filter, ...]:
    """A deep grey's own frames in a grey of 16 bits, which RGB of as many takes whole; else none.

    Straight to it, swscale fills the lower bits with zeros: a 10-bit white is 65472 of 65535, and
    comes back half its codes one lower (9.0.2; measured). Its own alone: an RGB of it would go
    through swscale's own luma (``grey``). Named first, for a scale before would do both at once.
    """
    if not (video.pixels.startswith("gray") and deep(video)) or depth(video) == 16:  # noqa: PLR2004 -- bits
        return ()
    return Filter("format", (video.pixels,)), Filter("format", ("gray16le",))


def is_grey(video: Video) -> bool:
    """Whether it holds a luma alone, or that and an alpha."""
    return video.pixels.startswith(("gray", "ya"))


def is_rgb(video: Video) -> bool:
    """Whether its codes are red, green and blue's, or a palette's: a camera's raw mosaic's too."""
    return _RGB.search(video.pixels) is not None


def halved_down(video: Video) -> bool:
    """Whether a chroma is for two rows, not across alone (``halved``)."""
    return video.pixels.startswith(("p0", "nv12", "nv21")) or "420" in video.pixels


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


def drawn_whole(video: Video) -> tuple[Filter, ...]:
    """Each pixel opaque or clear by half its alpha, as a GIF holds it (``palette.seen``).

    A deep one in 16 bits: lut takes no transparent YUV of 9 to 12, and would be given another
    depth unsaid (vf_lut.c, 9.0.2).
    """
    held = _rgba(video)
    if video.pixels.startswith("yuva"):
        held = "yuva444p16le" if deep(video) else video.pixels
    whole = "65535*gte(val,32768)" if deep(video) else "255*gte(val,128)"
    return Filter("format", (held,)), Filter("lut", (("c3", whole),))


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
    return (*lost, *unnamed(video, Filter("format", (opaque_format(video),))))


def planar(video: Video) -> str:
    """Planar RGB at the source's depth, its alpha kept."""
    return _rgba(video) if transparent(video) else rgb(video)


def padded(video: Video) -> str:
    """The format an image of more than 8 bits, or of halved colours, is padded in.

    Its own, its bytes as ``pad`` takes them, else planar RGB; and its colours one for a pixel: they
    would be halved again at the size it is scaled to.
    """
    whole = _SHARED.sub("444", video.pixels)
    own = _PADDED.fullmatch(whole)
    return planar(video) if own is None else own[1] + ("le" if own[2] else "")


def held_in(video: Video, *, own: bool = False) -> str:
    """The format its colours and its alpha wait in, planes apart: planar RGB, for the effects.

    ``own``: the source's, for a script draws on that, and what it leaves is then exact.
    """
    held = video.pixels
    return held if own and PLANES.match(held) else _rgba(video)


def merged(taken: Sequence[tuple[int, int]], into: str) -> Filter:
    """A picture in the format ``into`` whose every plane is a (input, plane) ``taken``, copied."""
    return Filter(
        "mergeplanes",
        (
            *(
                (f"map{plane}{part}", str(at))
                for plane, one in enumerate(taken)
                for part, at in zip("sp", one, strict=True)
            ),
            ("format", into),
        ),
    )


def aside(graph: Open, held: str, labels: Labels) -> tuple[Open, str]:
    """``graph``'s colours, open, and the label its alpha waits on (``rejoined``).

    ``held``: ``held_in``'s.
    """
    colour, whole, alpha = (labels.new(n) for n in ("ac", "aw", "aa"))
    chains = (
        *graph.then(Filter("format", (held,)), Filter("split")).end((colour, whole)),
        Chain((Filter("extractplanes", ("a",)),), (whole,), (alpha,)),
    )
    return Open((colour,), (PACKED,) if held == _LOSSY else (), chains), alpha


def rejoined(graph: Open, alpha: str, held: str, video: Video, labels: Labels) -> Open:
    """``graph``'s colours, in RGB, under the alpha ``aside`` left, in ``held``."""
    drawn = labels.new("ad")
    chains = graph.then(Filter("format", (rgb(video),))).end((drawn,))
    return joined((drawn, alpha), ((0, 0), (0, 1), (0, 2), (1, 0)), held, video, chains)


def joined(
    inputs: tuple[str, ...],
    taken: Sequence[tuple[int, int]],
    held: str,
    video: Video,
    chains: tuple[Chain, ...],
) -> Open:
    """The picture in ``held`` of the planes ``taken`` (``merged``), named as the source is.

    A YUV's are called full range, of no matrix (``LEVEL``), as its alpha is, until they are one:
    mergeplanes takes one range and one matrix, and swscale would round the alpha into theirs.
    """
    tags = named(video) if held.startswith("yuva") else tagged(video)
    return Open(inputs, (merged(taken, held), *tags), chains)


def named(video: Video) -> tuple[Filter, ...]:
    """The source's range, matrix, primaries and transfer, named again: a YUV's."""
    own = (("range", video.color_range or "unknown"), ("colorspace", _matrix(video)))
    return tagged(video, own)


def reserved(video: Video) -> tuple[Filter, ...]:
    """A colour tag of a reserved number made none: ffmpeg's filters refuse its frames."""
    tags = (
        ("color_primaries", video.color_primaries),
        ("color_trc", video.color_transfer),
        ("colorspace", video.color_space),
    )
    unnamed = tuple((key, "unknown") for key, value in tags if value == "reserved")
    return (Filter("setparams", unnamed),) if unnamed else ()


def undrawn(video: Video) -> str | None:
    """The matrix of a picture whose colours ``ass`` cannot draw in; None where it can."""
    return _within(video, _UNDRAWN)


def _within(video: Video, matrices: frozenset[str]) -> str | None:
    """A picture's matrix, one of ``matrices``: an RGB has none, and ffmpeg passes over a grey's."""
    apart = is_rgb(video) or is_grey(video)
    return video.color_space if video.color_space in matrices and not apart else None


def unnamed(video: Video, *steps: Filter) -> tuple[Filter, ...]:
    """``steps`` that convert no matrix, under no name of one swscale refuses; then named again.

    A luma short of its codes' range is full there: what they fill black is 0, its black or under.
    They end in a format of its own kind: ffmpeg would else take the scale to the RGB a later filter
    asks, by a matrix the picture is not of, unsaid.
    """
    matrix = _within(video, _UNSCALED)
    form = next((f.args[0] for f in reversed(steps) if f.name == "format"), video.pixels)
    if matrix is None or _RGB.search(str(form)):  # one that needs RGB, refused
        return steps
    none = LEVEL if matrix in _SHORT_LUMA else _NO_MATRIX
    held = Filter("format", (form,))
    return (none, *steps, *(() if steps[-1:] == (held,) else (held,)), *named(video))


def measured(video: Video) -> tuple[Filter, ...]:
    """A picture as cropdetect is given it: no matrix swscale refuses, its luma all of its codes."""
    matrix = _within(video, _UNSCALED)
    if matrix is None:
        return ()
    if matrix not in _SHORT_LUMA:
        return (_NO_MATRIX,)
    return LEVEL, Filter("lut", (("c0", f"min(val*{_SHORT_LUMA[matrix]},maxval)"),))


def straight(video: Video) -> tuple[Filter, ...]:
    """Colours that may come multiplied by their alpha divided by it, where their frames say so.

    In their own format: ffmpeg would leave them in the one it divides in.
    """
    if video.codec not in _MULTIPLIED or not transparent(video):
        return ()
    return (Filter("format", (("pix_fmts", video.pixels), ("alpha_modes", "straight"))),)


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
