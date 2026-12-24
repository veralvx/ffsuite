"""What the effects need before the render: their frame, the camcorder's script, their passes."""

from dataclasses import replace
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Final

from ffman.effects.camcorder import STAMP_FONT, clock, script, width
from ffman.effects.datamosh import MOSH_CODEC, SCENE_CUTS, cuts, mosh
from ffman.effects.dither import dithered, palette_graph
from ffman.effects.frame import Frame, Stamp
from ffman.effects.spec import Request
from ffman.effects.stages import ALL, STAGE_A, STAGE_B, Effects, before_dither, chain, keeps_alpha
from ffman.graph import Open
from ffman.graph.light import HDR, outpaced
from ffman.graph.resize import blurred_fit
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import DEINTERLACE, fields_note, interlaced, reserved
from ffman.jobs.convert import render
from ffman.jobs.convert.fonts import fonts_dir
from ffman.media.paths import file_url
from ffman.media.probe import Media, Video
from ffman.media.run import AUTO_THREADS_CAP, Runner, ffmpeg_args, note
from ffman.plan.request import ConvertOptions
from ffman.subs import hdr
from ffman.values import decimal

# the effects with a gblur
_BLURRING: Final = frozenset({"blur", "halation", "vhs"})


def source(video: Video) -> Open:
    """The source's picture, its interlaced fields made frames, said."""
    graph = Open(("0:V:0",)).then(*reserved(video))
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
    """The camcorder's script written, when it runs (bash's cam_prepare), and the frame told."""
    stamp = _requested(o, "camcorder")
    if stamp is None:
        return frame
    now = datetime.now()  # noqa: DTZ005 -- bash's date: local wall-clock time, read as UTC
    start = clock(media.creation_time, stamp.values.get("date"), stamp.values.get("time"), now)
    path = runner.workdir / "camcorder.ass"
    seconds = media.duration or _length(runner, o.input, frame.video)
    text = script(start, seconds, width(frame.width, frame.height))
    _ = path.write_bytes(text.encode())
    coded(path, frame.video)
    return replace(frame, camcorder=Stamp(str(path), fonts_dir(runner, STAMP_FONT)))


def coded(script: Path, video: Video) -> None:
    """``script``, written, with its colours as an HDR picture's (``subs/hdr.py``)."""
    if (transfer := video.color_transfer) in HDR:
        _ = script.write_bytes(hdr.coded(script.read_bytes().decode(), transfer).encode())


def _length(runner: Runner, path: str, video: Video) -> Fraction | None:
    """The picture's length by its packets, where the file holds none (a raw H.264)."""
    shown = ("-select_streams", "V:0", "-count_packets", "-show_entries", "stream=nb_read_packets")
    argv = ["ffprobe", "-v", "error", *shown, "-of", "csv=p=0", "--", file_url(path)]
    count = runner.capture(argv).stdout.strip()
    frame = video.frame_time()
    return int(count) * frame if frame is not None and count.isdecimal() else None


def effects(
    o: ConvertOptions, runner: Runner, fx: Effects, headed: Open, *, restore: bool
) -> render.Passes:
    """The mosh and palette passes, as bash ran them (mosh_prepare, fx_palette), and the chain."""
    plain = _plain(o, runner, fx)
    inputs: list[str] = []
    output: list[str] = []
    start, stages, reads = headed, ALL, file_url(o.input)
    mosh_request = _requested(o, "datamosh")
    if mosh_request is not None:
        if keeps_alpha(fx, ALL):
            note("--datamosh: the picture's transparency: its MPEG-4 holds none: left out")
        moshed = runner.workdir / "mosh.mkv"
        picture = before_dither(fx, headed, STAGE_A)  # the head, the picture's and the lens's
        seconds = mosh_request.values.get("seconds")
        heal = None if seconds in (None, "auto") else seconds
        plan = mosh(
            _scene_cuts(runner, [*plain, "-i", file_url(o.input)], picture),
            heal,
            fx.frame.video.avg_frame_rate,
        )
        keys = ["-force_key_frames", plan.keys] if plan.keys else []
        melt = [*MOSH_CODEC, *keys, "-bsf:v", plan.drop, str(moshed)]
        runner.ffmpeg([*plain, "-i", file_url(o.input), *render.mapped(picture), *melt])
        output = plan.output
        late = fx.frame.video.begins  # which ffmpeg takes off a file of the picture alone
        inputs = [*(["-itsoffset", decimal(late)] if late else []), "-i", str(moshed)]
        start, stages, reads = Open(("1:v:0",)), STAGE_B, file_url(moshed)
    colours = dithered(o.effects)
    palette = None
    if colours is not None:
        palette = f"{1 + inputs.count('-i')}:v"
    graph = chain(fx, start, restore=restore, stages=stages, palette=palette)
    if colours is not None:  # after the chain, before the render, as bash's fx_palette
        before = before_dither(fx, Open(("0:V:0",)) if mosh_request else headed, stages)
        made = palette_graph(before, colours).render()
        path = str(runner.workdir / "palette.png")
        runner.ffmpeg(
            [*plain, "-i", reads, "-filter_complex", made, "-map", "[p]", *render.ONE_FRAME, path]
        )
        inputs += ["-i", path]
    return render.Passes(plain, inputs, graph, output)


def _plain(o: ConvertOptions, runner: Runner, fx: Effects) -> list[str]:
    """Options for ffmpeg's C alone, where its vector code breaks on a blur (``outpaced``)."""
    frame = fx.frame
    bars = frame.squared and blurred_fit(o.resize_mode, o.bblur)
    if not (bars or any(r.effect.name in _BLURRING for r in fx.requests)):
        return []
    threads = max(AUTO_THREADS_CAP, runner.cores + 1)  # the most ffmpeg blurs by (ffmpeg_args)
    return ["-cpuflags", "0"] if outpaced(frame.width, frame.height, threads) else []


def _scene_cuts(runner: Runner, source: list[str], picture: Open) -> list[str]:
    """The scene cuts, found on the picture the mosh melts (read-only: --dry-run runs it too)."""
    analysis = [*source, "-filter_complex", picture.then(SCENE_CUTS).close().render()]
    argv = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        *ffmpeg_args([*analysis, "-f", "null", "-"], runner.cores),
    ]
    found = cuts(runner.capture(argv).stderr)  # bash: || true -- a failed analysis finds none
    if not found:
        note("--datamosh: no scene cut found, so nothing melts")
    return found


def _requested(o: ConvertOptions, name: str) -> Request | None:
    return next((r for r in o.effects if r.effect.name == name), None)
