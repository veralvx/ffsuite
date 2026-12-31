"""An ASS script over a picture: on its codes, and over a transparent one's alpha too.

The ``ass`` filter draws on colours alone; its own ``alpha`` blends the picture's with a glyph's: a
half-clear glyph makes an opaque picture clear (vf_subtitles.c, n9.0.2).
"""

import re
from typing import Final, NamedTuple

from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.light import with_profile
from ffman.graph.source import (
    LEVEL,
    PLANES,
    depth,
    halved,
    halved_down,
    joined,
    merged,
    named,
    undrawn,
)
from ffman.media.probe import Video

_NONE: Final = Filter("lut", (("c0", "0"), ("c1", "0"), ("c2", "0")))
# what unpremultiply divides, and by what: a frame called straight it lets through; and its two
# share one mode, by which, the other unsaid, the picture itself came multiplied by its alpha
# (vf_premultiply.c; avfiltergraph.c's own premultiply_dynamic, n9.0.2)
_SEEN: Final = Filter("setparams", (("range", "pc"), ("alpha_mode", "premultiplied")))
_DIVIDED: Final = Filter("unpremultiply")  # by the other's first plane; by 0 or all, as it is
_SPLIT: Final = Filter("split")
_THREE: Final = ((0, 0), (0, 1), (0, 2))
_ONE: Final = ((0, 0),) * 3  # a grey's luma, for each
# how many pixels, across and down, share one of the colours halved
_HALVED: Final = {
    "yuv420p": (2, 2),
    "yuv422p": (2, 1),
    "yuv440p": (1, 2),
    "yuv411p": (4, 1),
    "yuv410p": (4, 4),
}
_APART: Final = re.compile(r"(?:yuv4\d\dp|gray)((?:9|1[0246])le|)")  # a plane each, its depth
_SQUARE: Final = Filter("setsar", ("1",))  # mergeplanes takes pixels of one shape alone


class Held(NamedTuple):
    """The picture as it is drawn on: its format (``held_in``'s) and its size."""

    form: str
    width: int
    height: int


def burned(
    graph: Open, scripts: tuple[Filter, ...], held: Held, video: Video, labels: Labels
) -> Open:
    """``graph`` under ``scripts``, one over the other, its alpha too, as ``held``.

    Drawn on alone, it has at a soft edge some of the colour the picture's alpha hides. Drawn D on
    P, seen at A, it is P + (D - P) / A: "over" (Porter and Duff, 1984) solved for the colour, and
    exact where nothing is drawn (D is P) and where all is opaque (A is 1).
    """
    form = held.form
    bits = PLANES.sub(r"\1", form)
    opaque = _opaque(form)
    pair = _HALVED.get(opaque.removesuffix(bits))
    # as they are: one range, and no matrix a filter would undo
    rgb = form.startswith("gbrap")
    level = () if rgb else (LEVEL,)
    under, bare, own, over = (labels.new(n) for n in ("su", "sb", "sa", "so"))
    shape, seen, kept = (labels.new(n) for n in ("sh", "sn", "sk"))
    chains = (
        *graph.then(Filter("format", (form,)), Filter("split", ("3",))).end((under, bare, own)),
        *_on_codes(Open((bare,)), scripts, held._replace(form=opaque), video, labels).end((over,)),
        *_covered(Open((own,), level), held, scripts, labels).then(_SPLIT).end((shape, seen)),
        Chain((Filter("extractplanes", ("g" if rgb else "y",)),), (shape,), (kept,)),
    )
    made: list[str] = []
    pictures = (Open((under,), level), Open((over,), level), Open((seen,)))
    below, above, cover = (
        _parts(p, f"gbrp{bits}", labels, halved=pair is not None) for p in pictures
    )
    for p, d, a in zip(below, above, cover, strict=True):
        made.append(labels.new("sc"))
        chains += _over(p, d, a, labels).end((made[-1],))
    colours = ((0, 0), (1, 0), (2, 0)) if pair else _THREE
    return joined((*made, kept), (*colours, (len(made), 0)), form, video, chains)


def drawn(
    graph: Open, scripts: tuple[Filter, ...], held: Held, video: Video, labels: Labels
) -> Open:
    """``graph``, opaque, under ``scripts``, one over the other: in its own format, as ``held``.

    Drawn on its codes, its frames keep what mergeplanes drops of them: an HDR one's light told.
    """
    if undrawn(video) is None:
        return graph.then(*scripts)
    own, bare = labels.new("do"), labels.new("db")
    split = graph.then(_SPLIT).end((own, bare))
    done = _on_codes(Open((bare,), (), split), scripts, held, video, labels)
    return with_profile(done.then(*named(video)), Open((own,)), labels, held.form)


def _on_codes(
    graph: Open, scripts: tuple[Filter, ...], held: Held, video: Video, labels: Labels
) -> Open:
    """``graph``, opaque, under ``scripts``: on its codes, where ``ass`` cannot draw in its matrix.

    Its luma and its chromas are called the green, the blue and the red of an RGB, a halved chroma's
    repeated and then averaged: what is not drawn on is as it was, to the code. The scripts' colours
    are such codes (``subs/matrix.py``). What comes out is called of no matrix (``LEVEL``), its
    pixels square.
    """
    if undrawn(video) is None:
        return graph.then(*scripts)
    own = held.form.removesuffix("be")
    form = f"{own}le" if own != held.form else own
    form = form if _APART.fullmatch(form) else _planes(video)
    grey = form.startswith("gray")
    bits = _APART.sub(r"\1", form)
    pair = _HALVED.get(form.removesuffix(bits))
    back = () if form == held.form else (Filter("format", (held.form,)),)
    graph = graph.then(LEVEL, Filter("format", (form,)), _SQUARE)  # a resize's or a mosh's too
    if pair is not None:
        graph = _repeated(graph, held, pair, f"gbrp{bits}", labels)
    else:
        graph = graph.then(merged(_ONE if grey else _THREE, f"gbrp{bits}"))
    graph = graph.then(*scripts)
    if grey:
        return graph.then(Filter("extractplanes", ("g",)), LEVEL, *back)
    halved = () if pair is None else halving(held, pair, form)
    return graph.then(merged(_THREE, f"yuv444p{bits}"), LEVEL, *halved, *back)


def _repeated(graph: Open, held: Held, pair: tuple[int, int], into: str, labels: Labels) -> Open:
    """``graph``'s planes as ``into``'s, each halved chroma's sample repeated over its pixels.

    Each apart, for pad would drop the last column of an odd side (vf_pad.c, 9.0.2; measured).
    """
    luma, *halves = (labels.new(n) for n in ("cl", "cb", "cr"))
    size = (str(-(-held.width // pair[0]) * pair[0]), str(-(-held.height // pair[1]) * pair[1]))
    wide = Filter("scale", (*size, ("flags", "neighbor")))
    chains = graph.then(Filter("extractplanes", ("y+u+v",))).end((luma, *halves))
    planes = [luma]
    for half in halves:
        planes.append(labels.new("cw"))
        chains += Open((half,)).then(wide, _cropped(held), _SQUARE).end((planes[-1],))
    return Open(tuple(planes), (merged(((0, 0), (1, 0), (2, 0)), into),), chains)


def _planes(video: Video) -> str:
    """The format of a plane a component that holds a YUV's codes as they are, however packed."""
    shared = "444" if not halved(video) else "420" if halved_down(video) else "422"
    bits = depth(video)
    return f"yuv{shared}p{'' if bits == 8 else f'{bits}le'}"  # noqa: PLR2004 -- a byte's


def _opaque(form: str) -> str:
    return form.replace("yuva", "yuv").replace("gbrap", "gbrp")


def _cropped(held: Held) -> Filter:
    size = (("w", str(held.width)), ("h", str(held.height)), ("x", "0"), ("y", "0"))
    return Filter("crop", (*size, ("exact", "1")))


def halving(held: Held, pair: tuple[int, int], opaque: str) -> tuple[Filter, ...]:
    """Three planes as ``opaque``'s, whose colours are halved: each the mean of its ``pair``.

    At one size, so its pixels' shape stays: mergeplanes takes one shape alone. An odd side's last
    pixel counts twice, for the one that is not there: opaque, it stays so.
    """
    width, height = _whole(held, pair)
    more = (("right", str(width - held.width)), ("bottom", str(height - held.height)))
    padded = (width, height) != (held.width, held.height)
    before = (Filter("pad", (str(width), str(height))), Filter("fillborders", more))
    across, down = (str(128 * max(by - 1, 1)) for by in pair)  # its middle, of 256ths of a pixel
    centred = (("out_h_chr_pos", across), ("out_v_chr_pos", down))
    return (
        *(before if padded else ()),
        Filter("scale", (("flags", "area"), *centred)),
        Filter("format", (opaque,)),
        *((_cropped(held),) if padded else ()),
    )


def _whole(held: Held, pair: tuple[int, int]) -> tuple[int, int]:
    """Its sides, each in whole pairs."""
    return _paired(held.width, pair[0]), _paired(held.height, pair[1])


def _paired(side: int, by: int) -> int:
    """``side`` in pairs, where halved; never one alone, whose mean swscale does not take."""
    return 2 * by if 1 < side <= by else side + -side % by


def _parts(picture: Open, into: str, labels: Labels, *, halved: bool) -> tuple[Open, ...]:
    """What one alpha covers of ``picture``'s colours: all, as ``into``, or a halved one's each."""
    if not halved:
        return (picture.then(merged(_THREE, into)),)
    y, u, v = (labels.new(n) for n in ("sl", "sp", "sq"))
    apart = picture.then(Filter("extractplanes", ("y+u+v",))).end((y, u, v))
    return Open((y,), (), apart), Open((u,)), Open((v,))


def _over(under: Open, over: Open, shape: Open, labels: Labels) -> Open:
    """``under`` + (``over`` - ``under``) / ``shape``: what is gained, then what is lost."""
    p, q, r = (labels.new("tp") for _ in range(3))
    drawn, d = labels.new("td"), labels.new("td")
    a, b = labels.new("ta"), labels.new("ta")
    more, less, gained, lost, risen = (labels.new(n) for n in ("tm", "tl", "tg", "tf", "tr"))
    chains = (
        *under.then(Filter("split", ("3",))).end((p, q, r)),
        *over.then(_SPLIT).end((drawn, d)),
        *shape.then(_SEEN, _SPLIT).end((a, b)),
        Chain((_blend("subtract"), _SEEN), (drawn, p), (more,)),
        Chain((_DIVIDED,), (more, a), (gained,)),
        Chain((_blend("subtract"), _SEEN), (q, d), (less,)),
        Chain((_DIVIDED,), (less, b), (lost,)),
        Chain((_blend("addition"),), (r, gained), (risen,)),
    )
    return Open((risen, lost), (_blend("subtract"),), chains)


def _blend(mode: str) -> Filter:
    return Filter("blend", (("all_mode", mode),))


def _covered(own: Open, held: Held, scripts: tuple[Filter, ...], labels: Labels) -> Open:
    """The alpha of ``own`` under ``scripts``: what shows through both is what neither covers.

    Drawn on a grey of how clear the picture is, less the same drawn on nothing, is that grey
    through the drawing alone. In the picture's own format, its colours halved too: the script's
    layers cover those by means of their own.
    """
    clear, none, seen, drawn = (labels.new(n) for n in ("ae", "af", "ag", "ah"))
    opaque = _opaque(held.form)
    bits = PLANES.sub(r"\1", held.form)
    pair = _HALVED.get(opaque.removesuffix(bits))
    grey = opaque if pair is None else f"yuv444p{bits}"
    halved = () if pair is None else halving(held, pair, opaque)
    chains = (
        *own.then(merged(((0, 3),) * 3, grey), *halved, Filter("negate"), _SPLIT).end(
            (clear, none)
        ),
        Chain(scripts, (clear,), (seen,)),
        Chain((_NONE, *scripts), (none,), (drawn,)),
    )
    return Open((seen, drawn), (_blend("subtract"), Filter("negate")), chains)
