"""What the effects need before the render: their frame, the camcorder's script, their passes."""

from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Final

from ffman.effects.camcorder import STAMP_FONT, clock, recorded, script
from ffman.effects.datamosh import CODEC, SCENE_SCORES, TICKED, Scenes, melted, notes, resumed
from ffman.effects.dither import dithered, palette_graph
from ffman.effects.frame import Frame, Stamp
from ffman.effects.spec import Request, Stage, asked
from ffman.effects.stages import ALL, STAGE_A, STAGE_B, Effects, before_dither, chain, keeps_alpha
from ffman.graph import Labels, Open
from ffman.graph.light import outpaced
from ffman.graph.resize import blurred_fit
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import (
    DEINTERLACE,
    fields_note,
    interlaced,
    reserved,
    straight,
    without_alpha,
)
from ffman.graph.still import UNTOUCHED, assembled
from ffman.jobs.convert import render
from ffman.jobs.convert.fonts import fonts_dir
from ffman.media.paths import file_url
from ffman.media.probe import Media, Video
from ffman.media.run import AUTO_THREADS_CAP, Runner, ffmpeg_args, note
from ffman.plan.outputs import Output
from ffman.plan.request import ConvertOptions
from ffman.subs import hdr, matrix
from ffman.subs.coded import coded as rewritten
from ffman.values import is_num

# the effects with a gblur
_BLURRING: Final = frozenset({"blur", "halation", "vhs", "crt"})


def source(video: Video, labels: Labels) -> Open:
    """The source's picture, its colours as they are, its interlaced fields made frames, said."""
    for line in video.notes:
        note(line)
    if video.still is not None:
        return assembled(video, video.still, labels)
    graph = Open(("0:V:0",)).then(*reserved(video), *straight(video))
    if (said := fields_note(video)) is not None:
        note(said)
    return graph.then(DEINTERLACE) if interlaced(video) else graph


def frame_for(source: Displayed, size: Target | None, video: Video, *, clear: bool) -> Frame:
    """What the effects are sized by (bash's fx_chain arguments and FX_SAR).

    The target after a resize, which squares the pixels (FX_SAR 1); else the
    frame as stored, turned, with its own SAR. ``clear``: ``render.clear``'s.
    """
    if size is not None:
        return Frame.resized(size.width, size.height, video, clear=clear)
    return Frame(source.frame_width, source.frame_height, source.sar, video, clear=clear)


def camcorder(o: ConvertOptions, runner: Runner, media: Media, frame: Frame) -> Frame:
    """The camcorder's script written, when it runs, and the frame told."""
    stamp = _requested(o, "camcorder")
    if stamp is None:
        return frame
    began = recorded(media) or datetime.now()  # noqa: DTZ005 -- a wall's clock, here
    start = clock(began, stamp.values.get("date"), stamp.values.get("time"))
    path = runner.workdir / "camcorder.ass"
    seconds = media.duration or _length(runner, o.input, frame.video)
    _ = path.write_bytes(script(start, seconds, frame).encode())
    coded(path, frame.video)
    return replace(frame, camcorder=Stamp(str(path), fonts_dir(runner, STAMP_FONT)))


def coded(script: Path, video: Video) -> None:
    """``script``, written, with its colours as the picture's matrix has them, or its HDR light."""
    codes = matrix.coding(video)
    coding = codes or hdr.coding(video.color_transfer)
    if coding is not None:
        text = script.read_bytes().decode()
        _ = script.write_bytes(rewritten(text, coding, own_matrix=codes is not None).encode())


def _length(runner: Runner, path: str, video: Video) -> Fraction | None:
    """How long the picture is shown, by its packets, where the file holds no length; or longer.

    To a second past the last one's time. A raw stream's have none: by their number then, at the
    slower of two rates -- ffprobe tells 25 a second of a raw H.264 at any, and twice its own as
    the shortest frame's (its fields') -- so that no frame is left without its stamp.
    """
    shown = ("-select_streams", "V:0", "-show_entries", "packet=pts_time")
    argv = ["ffprobe", "-v", "error", *shown, "-of", "csv=p=0", "--", file_url(path)]
    told = [line.partition(",")[0] for line in runner.capture(argv).stdout.split()]
    times = [Fraction(at) for at in told if is_num(at)]
    if times:
        return max(times) + 1
    frame, shortest = video.frame_time(), video.base_rate()
    if frame is None:
        return None
    return len(told) * (frame if shortest is None else max(frame, 2 / shortest))


def effects(
    o: ConvertOptions, runner: Runner, fx: Effects, headed: Open, kind: Output
) -> render.Passes:
    """The mosh and palette passes, and the chain."""
    still = fx.frame.video.still
    plain = [*_plain(o, runner, fx), *(() if still is None else UNTOUCHED)]
    mosh = _requested(o, "datamosh")
    begun = (
        _Begun(headed, headed, ALL, file_url(o.input), ())
        if mosh is None
        else _moshed(o.input, runner, fx, headed, plain, mosh)
    )
    restore = kind is Output.VIDEO  # the effects give the picture its format back
    inputs = [*begun.inputs]
    colours = dithered(o.effects)
    palette = f"{1 + inputs.count('-i')}:v"  # the dither's, if asked
    graph = chain(fx, begun.graph, restore=restore, stages=begun.stages, palette=palette)
    if colours is not None:  # after the chain, before the render, as bash's fx_palette
        before = before_dither(fx, begun.alone, begun.stages)
        clear, whole = fx.frame.clear, kind is Output.GIF
        made = palette_graph(before, colours, fx.labels, clear=clear, whole=whole).render()
        path = str(runner.workdir / "palette.png")
        source = [*plain, "-i", begun.reads]
        runner.ffmpeg([*source, "-filter_complex", made, "-map", "[p]", *render.ONE_FRAME, path])
        inputs += ["-i", path]
    return render.Passes(plain, inputs, graph)


@dataclass(frozen=True, slots=True)
class _Begun:
    """The picture the effects left to draw begin from, after a mosh or without one."""

    graph: Open  # in the render, whose first input is the source
    alone: Open  # the same where ``reads`` is the one input: the palette's pass
    stages: frozenset[Stage]
    reads: str
    inputs: tuple[str, ...]  # the render's, after the source


def _moshed(  # noqa: PLR0913, PLR0917 -- the pass's own: a class of them would be made for it alone
    path: str, runner: Runner, fx: Effects, headed: Open, plain: list[str], request: Request
) -> _Begun:
    """The mosh's passes: its scenes found, then melted -- or the picture as it is, without one."""
    video = fx.frame.video
    picture = before_dither(fx, headed, STAGE_A)  # the head, the picture's and the lens's
    if keeps_alpha(fx, ALL):
        note("--datamosh: the picture's transparency: its MPEG-4 holds none: left out")
        picture = picture.then(*without_alpha(video))
    source = [*plain, "-i", file_url(path)]
    ticked = picture.then(*TICKED)
    scenes = _scenes(runner, source, ticked)
    if not scenes.cuts:
        note("--datamosh: no scene cut found, so nothing melts")
        return _Begun(picture, picture, STAGE_B, file_url(path), ())
    for line in notes(video):
        note(line)
    moshed = str(runner.workdir / "mosh.mkv")
    encoder = [*CODEC]
    for option, text in melted(scenes, asked(request, "seconds")).items():
        given = runner.workdir / f"{option}.txt"
        _ = given.write_bytes(text.encode())
        encoder += [f"-/{option}", str(given)]
    runner.ffmpeg([*source, *render.mapped(ticked), *encoder, moshed])
    back = resumed(scenes, fx.frame)
    graph, alone = (Open((label,)).then(*back) for label in ("1:v:0", "0:V:0"))
    return _Begun(graph, alone, STAGE_B, file_url(moshed), ("-i", moshed))


def _plain(o: ConvertOptions, runner: Runner, fx: Effects) -> list[str]:
    """Options for ffmpeg's C alone, where its vector code breaks on a blur (``outpaced``)."""
    frame = fx.frame
    bars = frame.squared and blurred_fit(o.resize_mode, o.bblur)
    if not (bars or any(r.effect.name in _BLURRING for r in fx.requests)):
        return []
    threads = max(AUTO_THREADS_CAP, runner.cores + 1)  # the most ffmpeg blurs by (ffmpeg_args)
    return ["-cpuflags", "0"] if outpaced(frame.width, frame.height, threads) else []


def _scenes(runner: Runner, source: list[str], picture: Open) -> Scenes:
    """The scenes of the picture the mosh melts (read-only: --dry-run runs it too)."""
    analysis = [*source, "-filter_complex", picture.then(*SCENE_SCORES).close().render()]
    argv = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        *ffmpeg_args([*analysis, "-f", "null", "-"], runner.cores),
    ]
    return Scenes.read(runner.capture(argv).stdout)  # a failed analysis finds none


def _requested(o: ConvertOptions, name: str) -> Request | None:
    return next((r for r in o.effects if r.effect.name == name), None)
