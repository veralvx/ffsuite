"""The effects in order: stage by stage, the dither, the display (bash's fx_chain).

Each builder extends the open graph, in the registry's order -- the order the
bash ffman ran them (picture, lens and film, the tape; the display after the
subtitles).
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
from ffman.graph import Filter, Labels, Open
from ffman.graph.light import through
from ffman.graph.script import Held, burned, drawn
from ffman.graph.source import aside, grey, held_in, planar, rejoined, transparent, undrawn, widened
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
AVERAGING: Final = {blur.EFFECT.name, pixelate.EFFECT.name}  # the picture's own that average it
# those in RGB that no other but the source's own inverted is drawn before
_IN_RGB: Final = AVERAGING | {
    *(invert.EFFECT.name, chromatic_aberration.EFFECT.name, halation.EFFECT.name)
}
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
    """The effects up to the display's, then the subtitles (bash's DITHER_PRE).

    A transparency that is kept is there, for the palette's pass to weigh the colours by.
    """
    graph, fx = _as_it_is(graph, fx, stages)
    return _drawn(fx, graph, stages, clear=fx.frame.clear)


def _drawn(fx: Effects, graph: Open, stages: frozenset[Stage], *, clear: bool = False) -> Open:
    """The effects of ``PRE`` left to draw, then the subtitles.

    ``clear``: a transparent picture's, each with its alpha: the next sees what the last left.
    """
    video = fx.frame.video
    names = {r.effect.name for r in fx.requests}
    if stages >= STAGE_A and names & _IN_RGB:  # its own frames, once: a mosh's are its file's
        graph = graph.then(*widened(video))
    held = held_in(video, own=names <= {camcorder.EFFECT.name})
    waiting: list[Filter] = []  # the stamp, where no tape is between it and the subtitles

    def written(own: Open, *scripts: Filter) -> Open:
        return _written(fx, own, scripts, held if clear else None)

    def inverted(own: Open, _request: Request, _frame: Frame, _labels: Labels) -> Open:
        return _under(fx, own, lambda bare: invert.in_rgb(bare, video))

    def stamped(own: Open, _request: Request, frame: Frame, _: Labels) -> Open:
        if vhs.EFFECT.name in names:
            return written(own, camcorder.stamp(frame))
        waiting.append(camcorder.stamp(frame))
        return own

    seen: dict[str, Builder] = {invert.EFFECT.name: inverted} if clear else {}
    if clear or undrawn(video):
        seen[camcorder.EFFECT.name] = stamped
    graph = apply({**PRE, **seen}, fx, graph, stages)
    if fx.subtitles is not None and stages >= STAGE_B:  # drawn after the tape's: never in the mosh
        waiting.append(fx.subtitles)
    if waiting:
        graph = written(graph, *waiting)
    if names - {camcorder.EFFECT.name} == {crt.EFFECT.name}:  # still its own, for the display's
        graph = graph.then(*widened(video))
    return graph


def _written(fx: Effects, own: Open, scripts: tuple[Filter, ...], held: str | None) -> Open:
    """``own`` under ``scripts``: opaque, in its own format; or in ``held``, with its alpha."""
    frame, video, labels = fx.frame, fx.frame.video, fx.labels
    here = Held(held or video.pixels, frame.width, frame.height, frame.sar)
    if held is None:
        return drawn(own, scripts, here, video, labels)
    return through(
        own, lambda bare: burned(bare, scripts, here, video, labels), video, labels, held
    )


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
    alpha = keeps_alpha(fx, stages)
    clear = alpha and fx.frame.clear

    def dithered(own: Open) -> Open:
        return _dithered(fx, own, palette)

    def shown(own: Open) -> Open:
        return apply(POST, fx, dithered(_drawn(fx, own, stages)), stages)

    if clear:
        graph = _drawn(fx, graph, stages, clear=True)
        # drawn opaque: its colours, under its alpha
        if dither.dithered(fx.requests) is not None:
            graph = _under(fx, graph, dithered)
        graph = apply(POST, fx, graph, stages)
    else:
        graph = _under(fx, graph, shown) if alpha and fx.requests else shown(graph)
    return _given_back(graph, fx.requests, fx.frame.video, restore=restore, merged=alpha)


def _dithered(fx: Effects, graph: Open, palette: str | None) -> Open:
    """``graph`` in its palette's colours, where asked."""
    colours = dither.dithered(fx.requests)
    if colours is None:
        return graph
    if palette is None:
        msg = "a dither needs its palette's stream"
        raise ValueError(msg)
    return dither.use_palette(graph, palette, colours, fx.labels)


def _under(fx: Effects, graph: Open, draw: Callable[[Open], Open]) -> Open:
    """``graph`` as ``draw`` leaves its colours, opaque, under its own alpha: ``aside``'s."""
    video, labels = fx.frame.video, fx.labels
    held = held_in(video)

    def apart(own: Open) -> Open:
        colours, alpha = aside(own, held, labels)
        return rejoined(draw(colours), alpha, held, video, labels)

    return through(graph, apart, video, labels, held)


def _given_back(
    graph: Open, asked: tuple[Request, ...], video: Video, *, restore: bool, merged: bool
) -> Open:
    """The source's format again: a video's whole (``restore``), an image's depth."""
    if not restore:
        kept = not asked or dither.dithered(asked) is not None  # a palette's picture is its own
        if kept:
            return graph
        # a grey one averaged is grey: each of three planes rounded its own way, it was tinted
        if video.pixels.startswith("gray") and {r.effect.name for r in asked} <= AVERAGING:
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


def keeps_alpha(fx: Effects, stages: frozenset[Stage]) -> bool:
    """Whether the picture's transparency goes past the effects: a mosh's file has none."""
    drawn = bool(fx.requests) or fx.subtitles is not None
    return drawn and transparent(fx.frame.video) and stages == ALL


def check_restorable(requests: Sequence[Request], video: Video, *, restore: bool) -> None:
    """Effects give the picture its format back: refused, before any work, when it is unknown."""
    if restore and requests and video.pix_fmt is None:  # bash wrote "format=", ffmpeg refused it
        refuse("the source's pixel format is unknown: the effects cannot give it back")
