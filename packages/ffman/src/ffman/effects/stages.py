"""The effects in order: stage by stage, the dither, the display (bash's fx_chain).

Each builder extends the open graph, in the registry's order -- the order the
bash ffman ran them (picture, lens and film, the tape; the display after the
subtitles). Numbers are the bash ffman's text (fmt.calc, fmt.round_int): each
step read the last one's %.6g text, not the exact value -- stage A's scaffolding,
which phase 6 replaces with exact arithmetic.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from ffman.effects import (
    blur,
    camcorder,
    chromatic_aberration,
    crt,
    dither,
    halation,
    invert,
    pixelate,
    vhs,
)
from ffman.effects.frame import Frame
from ffman.effects.spec import Request, Stage
from ffman.errors import refuse
from ffman.graph import NULL, Filter, Labels, Open
from ffman.graph.light import profiled, with_profile
from ffman.graph.source import PACKED, aside, grey, held_in, planar, rejoined, rgb, transparent
from ffman.media.probe import Video

STAGE_A: Final = frozenset({Stage.PICTURE, Stage.LENS})  # baked into the datamosh pass
STAGE_B: Final = frozenset({Stage.CAMCORDER, Stage.TAPE})  # after it
ALL: Final = STAGE_A | STAGE_B


@dataclass(frozen=True, slots=True)
class Effects:
    """What is drawn on the picture: the effects asked for and the subtitles.

    With what they are sized by, and the graph's labels.
    """

    requests: tuple[Request, ...]
    frame: Frame
    labels: Labels
    subtitles: Filter | None = None  # burned after the picture's and the tape's effects


type Builder = Callable[[Open, Request, Frame, Labels], Open]
PRE: Final[dict[str, Builder]] = {  # fx_pre's, in the registry's (bash's) order
    blur.EFFECT.name: blur.build,
    pixelate.EFFECT.name: pixelate.build,
    invert.EFFECT.name: invert.build,
    chromatic_aberration.EFFECT.name: chromatic_aberration.build,
    halation.EFFECT.name: halation.build,
    camcorder.EFFECT.name: camcorder.build,
    vhs.EFFECT.name: vhs.build,
}
# the picture's own that average it, first of PRE's: their alpha with their colours, where kept
AVERAGING: Final = {name: PRE[name] for name in (blur.EFFECT.name, pixelate.EFFECT.name)}
POST: Final[dict[str, Builder]] = {crt.EFFECT.name: crt.build}  # fx_post's: after the subtitles


def apply(
    builders: Mapping[str, Builder], fx: Effects, graph: Open, stages: frozenset[Stage]
) -> Open:
    """``graph`` through the effects asked of ``stages`` that ``builders`` has, in their order.

    The display's (its own stage) run whenever asked: they follow every pass.
    """
    wanted = {
        r.effect.name: r
        for r in fx.requests
        if r.effect.stage in stages or r.effect.stage is Stage.DISPLAY
    }
    for name, build in builders.items():
        if name in wanted:
            graph = build(graph, wanted[name], fx.frame, fx.labels)
    return graph


def before_dither(fx: Effects, graph: Open, stages: frozenset[Stage] = ALL) -> Open:
    """The effects up to the display's, then the subtitles (bash's DITHER_PRE); ``null`` if none."""
    graph, fx = _as_it_is(graph, fx, stages)
    if fx.frame.clear and any(r.effect.name in AVERAGING for r in fx.requests):
        graph, fx = _averaged(graph, fx)
        # packed between: swscale loses rows from one planar form to the other (``PACKED``)
        graph = graph.then(PACKED, Filter("format", (rgb(fx.frame.video),)))
    return _drawn(fx, graph, stages)


def _drawn(fx: Effects, graph: Open, stages: frozenset[Stage]) -> Open:
    """The effects of ``PRE`` left to draw, then the subtitles; ``null`` where there is nothing."""
    graph = apply(PRE, fx, graph, stages)
    if fx.subtitles is not None and stages >= STAGE_B:  # drawn after the tape's: never in the mosh
        graph = graph.then(fx.subtitles)
    return graph if graph.filters or graph.chains else graph.then(NULL)


def chain(
    fx: Effects,
    graph: Open,
    *,
    restore: bool,
    stages: frozenset[Stage] = ALL,
    palette: str | None = None,
) -> Open:
    """The effects, where bash's fx_chain put them: stage by stage, the dither, then the display.

    ``palette``: the stream the dither's palette arrives on (``N:v``). With
    ``restore`` (a video codec) the source's pixel format comes back: the effects
    work in 4:4:4 or RGB.
    """
    if not fx.requests and fx.subtitles is None:
        return graph
    graph, fx = _as_it_is(graph, fx, stages)
    asked, alpha, own = fx.requests, None, None
    clear = keeps_alpha(fx, stages)
    if clear and fx.frame.clear:
        graph, fx = _averaged(graph, fx)
    held = held_in(fx.frame.video, own=not fx.requests)
    if clear and (fx.requests or fx.subtitles):  # they draw opaque: their colours under its alpha
        if profiled(fx.frame.video):
            own, bare = fx.labels.new("ap"), fx.labels.new("ab")
            graph = Open((bare,), (), graph.then(Filter("split")).end((own, bare)))
        graph, alpha = aside(graph, held, fx.frame.video, fx.labels, _scripts(fx))
    graph = _drawn(fx, graph, stages)
    if dither.dithered(fx.requests) is not None:
        if palette is None:
            msg = "a dither needs its palette's stream"
            raise ValueError(msg)
        if alpha is not None:  # apart: paletteuse gives a pixel under half clear one colour for all
            graph = graph.then(Filter("format", (rgb(fx.frame.video),)))
        graph = dither.use_palette(graph, palette, fx.labels)
    graph = apply(POST, fx, graph, stages)
    if alpha is not None:
        graph = rejoined(graph, alpha, held, fx.frame.video, fx.labels)
    if own is not None:
        graph = with_profile(graph, Open((own,)), fx.labels, held)
    return _given_back(graph, asked, fx.frame.video, restore=restore, merged=alpha is not None)


def _given_back(
    graph: Open, asked: tuple[Request, ...], video: Video, *, restore: bool, merged: bool
) -> Open:
    """The source's format again: a video's whole (``restore``), an image's depth."""
    if not restore:
        kept = not asked or dither.dithered(asked) is not None  # a palette's picture is its own
        if kept:
            return graph
        # a grey one averaged is grey: each of three planes rounded its own way, it was tinted
        if video.pixels.startswith("gray") and {r.effect.name for r in asked} <= {*AVERAGING}:
            return graph.then(*grey(video), Filter("format", (video.pixels,)))
        return graph.then(Filter("format", (planar(video),)))
    if not (asked or merged):  # subtitles on an opaque one keep the format
        return graph
    if video.pix_fmt is None:
        msg = "an unknown pixel format to give back: check_restorable refuses it first"
        raise ValueError(msg)
    return graph.then(*grey(video), Filter("format", (video.pix_fmt,)))


def _as_it_is(graph: Open, fx: Effects, stages: frozenset[Stage]) -> tuple[Open, Effects]:
    """The source's own picture inverted, where nothing averages it first; and what is left.

    Asked of all the effects, once: after an average the picture is RGB, and stays it.
    """
    names = {r.effect.name for r in fx.requests}
    first = invert.EFFECT.name in names and names.isdisjoint(AVERAGING)
    if not first or invert.EFFECT.stage not in stages:
        return graph, fx
    turned = invert.first(graph, fx.frame, fx.labels)
    if turned is None:
        return graph, fx
    rest = tuple(r for r in fx.requests if r.effect.name != invert.EFFECT.name)
    return turned, replace(fx, requests=rest)


def _averaged(graph: Open, fx: Effects) -> tuple[Open, Effects]:
    """A transparent picture through what averages it, its alpha too; and what is left to draw."""
    rest = tuple(r for r in fx.requests if r.effect.name not in AVERAGING)
    return apply(AVERAGING, fx, graph, ALL), replace(fx, requests=rest)


def _scripts(fx: Effects) -> list[Filter]:
    """What is drawn on the picture past its own shape: the camcorder's stamp, the subtitles."""
    stamp = fx.frame.camcorder
    drawn = [] if stamp is None else [fx.frame.ass(stamp.script, stamp.fonts)]
    return drawn if fx.subtitles is None else [*drawn, fx.subtitles]


def keeps_alpha(fx: Effects, stages: frozenset[Stage]) -> bool:
    """Whether the picture's transparency goes past the effects: a mosh's file has none."""
    drawn = bool(fx.requests) or fx.subtitles is not None
    return drawn and transparent(fx.frame.video) and stages == ALL


def check_restorable(requests: Sequence[Request], video: Video, *, restore: bool) -> None:
    """Effects give the picture its format back: refused, before any work, when it is unknown."""
    if restore and requests and video.pix_fmt is None:  # bash wrote "format=", ffmpeg refused it
        refuse("the source's pixel format is unknown: the effects cannot give it back")
