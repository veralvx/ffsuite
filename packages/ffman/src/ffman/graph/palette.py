"""What a palette is made from: a transparent picture's colours, as much as each is seen in a frame.

palettegen counts every pixel, one under a clear part as any other (vf_palettegen.c, n9.0.2):
hidden colours took entries, and a logo of two came out in the two's mean.
"""

from typing import Final

from ffman.graph import Chain, Filter, Labels, Open

# Bayer's 8x8 (1973), the bits of X xor Y and of Y taken in turn: 0 to 63
BAYER: Final = (
    "(st(0,bitor(X,Y)-bitand(X,Y))*0+bitand(ld(0),1)*32+bitand(Y,1)*16+bitand(ld(0),2)*4"
    "+bitand(Y,2)*2+bitand(ld(0),4)/2+bitand(Y,4)/4)"
)
# the pixels sampled of a frame, rounded up to whole rows: of two photographs cut out, as good a
# palette as four times as many, of 4 colours, 16 and 256, in half the time (measured)
_TAKEN: Final = 4096
# of 8 bits, the least alpha of a pixel drawn where each is whole or not at all: paletteuse's
# alpha_threshold
_WHOLE: Final = 128
_DRAWN: Final = Filter("lut", (("c0", f"255*gte(val,{_WHOLE})"),))
_RGB: Final = Filter("format", ("gbrp",))
_ROWS: Final = f"min(H,ceil({_TAKEN}/W))"
_PHI: Final = "0.6180339887"  # the golden ratio's fraction: its multiples fill 0 to 1 evenly

# geq's: 0 what is sought of the alpha's running sum, 1 and 2 the bounds, 3 between them, 4 the row
_SOUGHT: Final = f"st(0,mod((Y*W+X+0.5)*{_PHI},1)*psum(W-1,H-1))"


def _first(summed: str, last: str) -> str:
    """The first place, of 0 to ``last``, where ``summed`` (of ``ld(3)``) is past what is sought."""
    halved = f"st(3,trunc((ld(1)+ld(2))/2));if(gt({summed},ld(0)),st(2,ld(3)),st(1,ld(3)+1))"
    return f"st(1,0);st(2,{last});while(lt(ld(1),ld(2)),{halved});ld(1)"


_ROW: Final = f"{_SOUGHT};{_first('psum(W-1,ld(3))', 'H-1')}"
_COLUMN: Final = (
    f"{_ROW};st(4,ld(1));st(0,ld(0)-psum(W-1,ld(4)-1));"
    f"{_first('psum(ld(3),ld(4))-psum(ld(3),ld(4)-1)', 'W-1')}"
)


def shown(graph: Open, labels: Labels, *, whole: bool = False) -> Open:
    """``graph`` without its wholly clear frames, whose hidden colours alone are left to count.

    ``whole``: ``seen``'s.
    """
    least = str(_WHOLE if whole else 1)
    every, alpha, told = (labels.new(n) for n in ("pm", "pn", "po"))
    chains = (
        *graph.then(Filter("format", ("gbrap",)), Filter("split")).end((every, alpha)),
        Chain(
            (
                Filter("extractplanes", ("a",)),
                Filter("blackframe", (("amount", "0"), ("threshold", least))),
                Filter("format", ("gbrap",)),
            ),
            (alpha,),
            (told,),
        ),
    )
    # the first input's frames, with what blackframe says of them; the other's pixels
    taken = Filter("blend", (("all_mode", "normal"), ("all_opacity", "0")))
    # "less" is at most (f_metadata.c, n9.0.2); 100, of 100, is a frame wholly clear
    less = (("key", "lavfi.blackframe.pblack"), ("value", "99"), ("function", "less"))
    return Open((told, every), (taken, Filter("metadata", (("mode", "select"), *less))), chains)


def seen(graph: Open, labels: Labels, *, whole: bool = False) -> Open:
    """``graph``'s colours, opaque, those under its clear parts others of its own.

    A pixel of half its alpha and more is itself, so none is missed however small, and of the
    fainter as many as their alpha weighs, by Bayer's pattern; in place of the others, a sample of
    the picture. ``whole``: each pixel is drawn whole or not at all, a GIF's: none of the fainter.
    """
    own, bare, alpha, size = (labels.new(n) for n in ("pe", "pc", "pa", "pz"))
    drawn, weight, strip, stays = (labels.new(n) for n in ("ph", "pw", "ps", "pb"))
    others, kept, mask = (labels.new(n) for n in ("pf", "pg", "pk"))
    planes = tuple(pair for n in "012" for pair in ((f"map{n}s", "0"), (f"map{n}p", "0")))
    # each row of the sample again and again, to the picture's height
    stretched = Filter("scale", (("w", "rw"), ("h", "rh"), ("flags", "neighbor")))
    four = Filter("split", ("4",))
    chains = (
        *graph.then(Filter("format", ("gbrap",)), four).end((own, bare, alpha, size)),
        Chain((Filter("extractplanes", ("a",)), Filter("split")), (alpha,), (drawn, weight)),
        *_kept(drawn, labels, whole=whole).end((stays,)),
        Chain((Filter("mergeplanes", (*planes, ("format", "gbrp"))),), (stays,), (mask,)),
        *_sampled(bare, weight, labels, whole=whole).end((strip,)),
        Chain((stretched, _RGB), (strip, size), (others,)),
        Chain((_RGB,), (own,), (kept,)),
    )
    return Open((others, kept, mask), (Filter("maskedmerge"),), chains)


def _kept(alpha: str, labels: Labels, *, whole: bool) -> Open:
    """White where a pixel of ``alpha`` stands for itself (``seen``)."""
    if whole:
        return Open((alpha,), (_DRAWN,))
    given, first, tile = (labels.new(n) for n in ("pi", "pj", "pl"))
    chains = (
        Chain((Filter("split"),), (alpha,), (given, first)),
        # one frame, held under the others by blend: 0 to 126
        Chain(
            (Filter("trim", (("end_frame", "1"),)), Filter("geq", (("lum", f"2*{BAYER}"),))),
            (first,),
            (tile,),
        ),
    )
    over = Filter("blend", (("all_mode", "subtract"),))
    return Open((given, tile), (over, Filter("lut", (("c0", "255*gt(val,0)"),))), chains)


def _sampled(colours: str, alpha: str, labels: Labels, *, whole: bool) -> Open:
    """A few rows of ``colours``, each as often as ``alpha`` weighs.

    Pixel k is the one where the alpha's sum, row by row, passes the fraction of k golden ratios of
    the whole: even over it in any part of the rows, for only a part is used. By the alpha's own
    plane and ``remap``: geq sums no plane but the one it draws, and reads the others' unset
    (vf_geq.c, n9.0.2: it crashes).
    """
    across, down, columns, rows = (labels.new(n) for n in ("pq", "pr", "px", "py"))
    deep = Filter("format", ("gray16le",))  # the depth of remap's maps
    weighed = (_DRAWN, deep) if whole else (deep,)
    chains = (
        Chain((*weighed, Filter("split")), (alpha,), (across, down)),
        Chain(_map(_COLUMN), (across,), (columns,)),
        Chain(_map(_ROW), (down,), (rows,)),
    )
    return Open((colours, columns, rows), (Filter("remap"), _RGB), chains)


def _map(place: str) -> tuple[Filter, ...]:
    """The rows taken, each pixel the ``place`` it takes."""
    return (
        Filter("geq", (("lum", f"if(lt(Y,{_ROWS}),{place})"),)),
        Filter("crop", ("iw", f"min(ih,ceil({_TAKEN}/iw))", "0", "0")),
    )
