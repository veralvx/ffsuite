"""An ASS script over a transparent picture: what is seen of both, in its colours and its alpha.

The ``ass`` filter draws on colours alone; its own ``alpha`` blends the picture's with a glyph's: a
half-clear glyph makes an opaque picture clear (vf_subtitles.c, n9.0.2).
"""

from typing import Final, NamedTuple

from ffman.graph import Chain, Filter, Labels, Open
from ffman.graph.source import LEVEL, PLANES, joined, merged
from ffman.media.probe import Video

_NONE: Final = Filter("lut", (("c0", "0"), ("c1", "0"), ("c2", "0")))
# zscale's: swscale's floats do not come back to the codes they were, past 8 bits (9.0.2; measured)
_FLOATS: Final = (Filter("zscale"), Filter("format", ("gbrpf32le",)))
# a clear pixel's 0 of 0 made 0 of 1: blend's divide calls it white
_SOME: Final = Filter("limiter", (("min", "1"),))
_SPLIT: Final = Filter("split")
_THREE: Final = ((0, 0), (0, 1), (0, 2))
_LIGHT: Final = ((0, 0),) * 3
# how many pixels, across and down, share one of the colours halved
_HALVED: Final = {"yuva420p": (2, 2), "yuva422p": (2, 1)}


class Held(NamedTuple):
    """The picture as it is drawn on: its format (``held_in``'s) and its size."""

    form: str
    width: int
    height: int


def burned(graph: Open, script: Filter, held: Held, video: Video, labels: Labels) -> Open:
    """``graph`` under ``script``, its alpha too, as ``held``.

    Drawn on alone, it has at a soft edge some of the colour the picture's alpha hides. Drawn D on
    P, seen at A, it is P + (D - P) / A: "over" (Porter and Duff, 1984) solved for the colour, and
    exact where nothing is drawn (D is P) and where all is opaque (A is 1).
    """
    bits = PLANES.sub(r"\1", form := held.form)
    half = _halved(held, form.removesuffix(bits))
    # as they are: one range, and no matrix a filter would undo
    level = () if form.startswith("gbrap") else (LEVEL,)
    under, bare, own, over = (labels.new(n) for n in ("su", "sb", "sa", "so"))
    shape, seen, kept = (labels.new(n) for n in ("sh", "sn", "sk"))
    chains = (
        *graph.then(Filter("format", (form,)), Filter("split", ("3",))).end((under, bare, own)),
        Chain((script,), (bare,), (over,)),
        *_covered(Open((own,), level), form, half, script, labels).then(_SPLIT).end((shape, seen)),
        Chain((Filter("extractplanes", ("g" if not level else "y",)),), (shape,), (kept,)),
    )
    made: list[str] = []
    pictures = (Open((under,), level), Open((over,), level), Open((seen,), (_SOME,)))
    below, above, cover = (_parts(p, f"gbrp{bits}", labels, halved=bool(half)) for p in pictures)
    for p, d, a in zip(below, above, cover, strict=True):
        made.append(labels.new("sc"))
        chains += _over(p, d, a, bits, labels).end((made[-1],))
    colours = ((0, 0), (1, 0), (1, 1)) if half else _THREE
    return joined((*made, kept), (*colours, (len(made), 0)), form, video, chains)


def _halved(held: Held, planes: str) -> tuple[Filter, ...]:
    """An alpha to the size of the colours of ``planes``, where they are halved: its pixels' mean.

    An odd side's last pixel counts twice, for the one that is not there: opaque, it stays so.
    """
    if planes not in _HALVED:
        return ()
    across, down = _HALVED[planes]
    more, taller = held.width % across, held.height % down
    width, height = held.width + more, held.height + taller
    evened = (
        Filter("pad", (str(width), str(height))),
        Filter("fillborders", (("right", str(more)), ("bottom", str(taller)))),
    )
    mean = Filter("scale", (str(width // across), str(height // down), ("flags", "area")))
    return (*(evened if more or taller else ()), mean)


def _parts(picture: Open, into: str, labels: Labels, *, halved: bool) -> tuple[Open, ...]:
    """The planes of ``picture``'s colours, as an RGB's; ``halved``: its light's, then the rest."""
    if not halved:
        return (picture.then(merged(_THREE, into)),)
    light, u, v = (labels.new(n) for n in ("sl", "sp", "sq"))
    apart = picture.then(Filter("extractplanes", ("y+u+v",))).end((light, u, v))
    return (
        Open((light,), (merged(_LIGHT, into),), apart),
        Open((u, v), (merged(((0, 0), (1, 0), (1, 0)), into),)),
    )


def _over(under: Open, over: Open, shape: Open, bits: str, labels: Labels) -> Open:
    """``under`` + (``over`` - ``under``) / ``shape``, plane by plane: what is gained, then lost."""
    p, q, r = (labels.new("tp") for _ in range(3))
    drawn, d = labels.new("td"), labels.new("td")
    a, b = labels.new("ta"), labels.new("ta")
    more, less, gained, lost, risen = (labels.new(n) for n in ("tm", "tl", "tg", "tf", "tr"))
    chains = (
        *under.then(*_FLOATS, Filter("split", ("3",))).end((p, q, r)),
        *over.then(*_FLOATS, _SPLIT).end((drawn, d)),
        *shape.then(*_FLOATS, _SPLIT).end((a, b)),
        Chain((_blend("subtract"),), (drawn, p), (more,)),
        Chain((_blend("divide"),), (more, a), (gained,)),
        Chain((_blend("subtract"),), (q, d), (less,)),
        Chain((_blend("divide"),), (less, b), (lost,)),
        Chain((_blend("addition"),), (r, gained), (risen,)),
    )
    back = (Filter("zscale"), Filter("format", (f"gbrp{bits}",)))
    return Open((risen, lost), (_blend("subtract"), *back), chains)


def _blend(mode: str) -> Filter:
    return Filter("blend", (("all_mode", mode),))


def _covered(
    own: Open, form: str, half: tuple[Filter, ...], script: Filter, labels: Labels
) -> Open:
    """The alpha of ``own`` under ``script``: what shows through both is what neither covers.

    Drawn on a grey of how clear the picture is, less the same drawn on nothing, is that grey
    through the drawing alone. In the picture's own format, its colours halved (``half``) too: the
    script's layers cover those by means of their own.
    """
    clear, none, seen, drawn = (labels.new(n) for n in ("ae", "af", "ag", "ah"))
    opaque = form.replace("yuva", "yuv").replace("gbrap", "gbrp")
    if half:
        alpha, small, halved = (labels.new(n) for n in ("ai", "aj", "ak"))
        chains = (
            *own.then(Filter("extractplanes", ("a",)), _SPLIT).end((alpha, small)),
            Chain(half, (small,), (halved,)),
        )
        grey = Open((alpha, halved), (merged(((0, 0), (1, 0), (1, 0)), opaque),), chains)
    else:
        grey = own.then(merged(((0, 3),) * 3, opaque))
    chains = (
        *grey.then(Filter("negate"), _SPLIT).end((clear, none)),
        Chain((script,), (clear,), (seen,)),
        Chain((_NONE, script), (none,), (drawn,)),
    )
    return Open((seen, drawn), (_blend("subtract"), Filter("negate")), chains)
