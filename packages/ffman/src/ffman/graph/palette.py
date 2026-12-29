"""What a palette is made from: a transparent picture's colours, as much as each is seen in a frame.

palettegen counts every pixel, one under a clear part as any other (vf_palettegen.c, n9.0.2):
hidden colours took entries, and a logo of two came out in the two's mean.
"""

from typing import Final

from ffman.graph import Chain, Filter, Labels, Open

# the pixels sampled of a frame, rounded up to whole rows: of two photographs cut out, as good a
# palette as four times as many, of 4 colours, 16 and 256, in half the time (measured)
_TAKEN: Final = 4096
# of 8 bits, the least alpha of a pixel drawn where each is whole or not at all: paletteuse's
# alpha_threshold
_WHOLE: Final = 128
_DRAWN: Final = Filter("lut", (("c0", f"255*gte(val,{_WHOLE})"),))
_RGB: Final = Filter("format", ("gbrp",))
_ROWS: Final = f"min(H,ceil({_TAKEN}/W))"
_PHI: Final = "0.6180339887"  # the golden ratio's fraction: its multiples keep off any column

# geq's: 0 what is sought of the alpha's running sum, 1 and 2 the bounds, 3 between them, 4 the row
_SOUGHT: Final = f"st(0,Y*W+X);st(0,(ld(0)+mod(ld(0)*{_PHI},1))/(W*{_ROWS})*psum(W-1,H-1))"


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

    A pixel of half its alpha and more is itself, so none is missed however small; in place of each
    fainter one, a sample of the picture, each colour as often as its alpha weighs. ``whole``: each
    pixel is drawn whole or not at all, a GIF's: the fainter ones are not drawn.
    """
    own, bare, alpha, drawn = (labels.new(n) for n in ("pe", "pc", "pa", "ph"))
    weight, strip, size, others, mask = (labels.new(n) for n in ("pw", "ps", "pz", "pf", "pk"))
    planes = tuple(pair for n in "012" for pair in ((f"map{n}s", "0"), (f"map{n}p", "0")))
    chains = (
        *graph.then(Filter("format", ("gbrap",)), Filter("split", ("4",))).end(
            (own, bare, alpha, size)
        ),
        Chain((Filter("extractplanes", ("a",)), Filter("split")), (alpha,), (drawn, weight)),
        Chain((_DRAWN, Filter("mergeplanes", (*planes, ("format", "gbrp")))), (drawn,), (mask,)),
        *_sampled(bare, weight, labels, whole=whole).end((strip,)),
        # each row of the sample again and again, to the picture's height
        Chain(
            (Filter("scale", (("w", "rw"), ("h", "rh"), ("flags", "neighbor"))), _RGB),
            (strip, size),
            (others,),
        ),
    )
    kept = labels.new("pg")
    return Open(
        (others, kept, mask), (Filter("maskedmerge"),), (*chains, Chain((_RGB,), (own,), (kept,)))
    )


def _sampled(colours: str, alpha: str, labels: Labels, *, whole: bool) -> Open:
    """A few rows of ``colours``, each as often as ``alpha`` weighs, even over it.

    Pixel k of n is the one where the alpha's sum, row by row, passes (k + a fraction) / n of the
    whole. By the alpha's own plane and ``remap``: geq sums no plane but the one it draws, and reads
    the others' unset (vf_geq.c, n9.0.2: it crashes).
    """
    across, down, columns, rows = (labels.new(n) for n in ("pq", "pr", "px", "py"))
    weighed = (
        *((_DRAWN,) if whole else ()),
        Filter("format", ("gray16le",)),
    )  # remap's maps' depth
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
