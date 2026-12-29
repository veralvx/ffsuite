"""A GIF's end of the graph (the bash ffman's gif_chain).

A palette a frame, the most colour a GIF holds (palettegen stats_mode=single,
paletteuse new=1; ffmpeg's default error diffusion), all 256 colours
(palettegen keeps one for transparency unless told not to: told where the
source has none), 50 frames a second at most. --loop-reverse
plays forward, then back, repeating neither end frame; it holds the clip in
memory, as GIFs are short.
"""

from fractions import Fraction
from typing import Final, Literal

from ffman.graph import Filter, Labels, Open
from ffman.graph.palette import seen

# frames a second: a delay is in centiseconds, and browsers slow one under 2 to 10 (measured,
# Chromium: a second of 60 a second in 2.8)
FASTEST: Final = 50
_FROM_ZERO: Final = Filter("setpts", ("PTS-STARTPTS",))
_NOT_THE_FIRST: Final = Filter("trim", (("start_frame", "1"),))


def gif_tail(
    graph: Open,
    loop: Literal["once", "loop", "reverse"],
    labels: Labels,
    *,
    rate: Fraction | None = None,
    clear: bool = False,
) -> Open:
    """``graph`` into a GIF's frames, left open for its output label.

    ``rate``: the source's frames a second, ``FASTEST`` at most kept; ``clear``: whether it holds
    an alpha.
    """
    if rate is not None and (rate > FASTEST or loop == "reverse"):
        # reversed, a frame takes the time of the one shown then: right where all are one length
        graph = graph.then(Filter("fps", (str(min(rate, FASTEST)),)))
    if loop == "reverse":
        forward, backward, reversed_ = (labels.new(n) for n in ("gf", "gr", "grv"))
        split = graph.then(Filter("split")).end((forward, backward))
        back = Open((backward,)).then(
            _NOT_THE_FIRST, _FROM_ZERO, Filter("reverse"), _NOT_THE_FIRST, _FROM_ZERO
        )
        concat = Filter("concat", (("n", "2"), ("v", "1"), ("a", "0")))
        graph = Open((forward, reversed_), (concat,), (*split, *back.end((reversed_,))))
    frames, sampled, palette = (labels.new(n) for n in ("ga", "gb", "gp"))
    split = graph.then(Filter("split")).end((frames, sampled))
    counted = seen(Open((frames,)), labels, whole=True) if clear else Open((frames,))
    generated = counted.then(
        Filter(
            "palettegen", (("stats_mode", "single"), ("reserve_transparent", "1" if clear else "0"))
        )
    )
    use = Filter("paletteuse", (("new", "1"),))
    return Open((sampled, palette), (use,), (*split, *generated.end((palette,))))
