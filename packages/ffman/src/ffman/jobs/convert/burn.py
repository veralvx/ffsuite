"""The burn flow: bash's overlay -- subtitles drawn in, in the bar when there is one."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Final

from ffman.effects.datamosh import check_size
from ffman.effects.stages import Effects, check_restorable
from ffman.errors import refuse
from ffman.graph import Filter, Labels, Open
from ffman.graph.resize import Picture, blurred_fit, head
from ffman.graph.source import drawn_whole, measured, reserved, straight, transparent, without_alpha
from ffman.jobs.convert import passes, render, tagging
from ffman.jobs.convert.fonts import fonts_dir
from ffman.media.paths import ext_of, read_file, resolve_output
from ffman.media.probe import Media, Video, read
from ffman.media.run import Runner, ffmpeg_args, note
from ffman.plan.geometry import check_fit, displayed, picture_stream, target_size
from ffman.plan.outputs import Output, check_burn_source, output_kind
from ffman.plan.request import ConvertOptions
from ffman.subs import script
from ffman.subs.ass import FONT, FONT_FILES, Style, bold
from ffman.subs.ass import script as ass_script
from ffman.subs.ingest import PASSED_THROUGH, ingest, passed
from ffman.subs.layout import Bar, BarKind, bar_args, bar_centre, bar_rows, bar_times
from ffman.subs.metrics import Metrics, parse
from ffman.subs.transcript import Transcript

# Where OpenAI whisper and WhisperX write word timings, in the word modes' refusals: options as
# they parse them (str2bool: `True` written), OpenAI whisper's --highlight_words refused without
# --word_timestamps True (transcribe.py), WhisperX aligning by default
_WHISPERS: Final = (
    "OpenAI whisper --word_timestamps True or WhisperX: JSON, or srt/vtt with"
    " --highlight_words True"
)


def run(o: ConvertOptions, subs: str, runner: Runner) -> None:
    """Subtitles burned in (bash's overlay): resized, its effects, the text drawn after them."""
    media = read(o.input, runner)
    video = picture_stream(media.video, o.input)
    source = displayed(video, o.input)
    check_burn_source(ext_of(o.input), o.input, still=video.still is not None)
    # decided, and refused, before any work: from the options and the probe
    target = resolve_output(o.input, o.output, in_place=o.in_place, overwrite=o.overwrite)
    out_ext = ext_of(str(target))
    kind = output_kind(o, burn=True, moving=True, out_ext=out_ext)
    tags = tagging.metadata_file(
        o, runner, media, out_ext
    )  # after the flow's refusals, before any pass (F6)
    check_restorable(o.effects, video, restore=kind is Output.VIDEO)
    fonts = fonts_dir(runner, None if ext_of(subs) in PASSED_THROUGH else o.font)  # an ASS: its own
    size = target_size(source, video=True, width=o.width, height=o.height, aspect=o.aspect_text)
    data = read_file(subs)
    transcript = ingest(subs, data)
    for line in transcript.notes:
        note(line)
    _check_timings(o, transcript)
    encoded = render.encoding(o, runner, media, kind, out_ext)  # this ffmpeg's encoders: asked last
    if size is not None and size.note:
        note(size.note)
    labels = Labels()
    headed = passes.source(video, labels)
    clear = render.clear(o, encoded, video, out_ext)
    sized = passes.frame_for(source, size, video, clear=clear)
    check_size(o.effects, sized)
    picture = Picture(source, size, video, moving=True, clear=clear) if size is not None else None
    if picture is not None:
        if o.resize_mode == "fit":
            check_fit(source, picture.target, video=True)
        headed, blur_note = head(o.resize_mode, o.bblur, picture, labels, headed)
        if blur_note:
            note(blur_note)
    fx = Effects(o.effects, passes.camcorder(o, runner, media, sized), labels)
    shown = (size.width, size.height) if size is not None else (source.width, source.height)
    bar = None
    if not o.margin_bottom_given and transcript.fmt not in PASSED_THROUGH:
        whole = kind is Output.GIF
        chain = detection_chain(o, picture, video, clear=clear, whole=whole)
        filled = _filled(o, picture, clear=clear)
        bar = _bar(o, runner, media, chain, height=shown[1], kind=filled)
    bar_y = bar.y if bar is not None else None
    style = Style(
        mode=o.overlay_mode,
        highlight=o.highlight_mode,
        size=o.font_size,
        margin=o.margin_bottom,
        bar_y=bar_y,
        font=o.font,
        colorize=o.highlight_colorize,
        text=o.font_color,
        outline=o.outline_color,
    )
    frame = video.frame_time()
    burned = _subtitles(
        subs, data, runner, transcript, shown=shown, style=style, fonts=fonts, frame=frame
    )
    passes.coded(burned, video)
    fx = replace(fx, subtitles=fx.frame.ass(str(burned), fonts))
    prepared = passes.effects(o, runner, fx, headed, kind)
    render.run(o, runner, render.Render(target, encoded, media, video, fx, prepared, tags))


def _check_timings(o: ConvertOptions, t: Transcript) -> None:
    """What the mode needs of the transcript (bash's overlay, after ingest_subs)."""
    mode = o.overlay_mode
    if t.fmt in PASSED_THROUGH and mode != "plain":
        refuse(f"an .{t.fmt} file can only be burned with --overlay-mode plain")
    if mode == "chunk-word":
        if not t.has_words:
            sources = f"whisper-cli -ojf JSON; {_WHISPERS}"
            refuse(f"--overlay-mode chunk-word needs word timings ({sources}); {t.source} has none")
        counts = Counter(w.segment for w in t.words)
        worded = sum(1 for n in counts.values() if n > 1)  # sentences with more than one word
        # sentences, not a word a cue: a fifth of them, at least, more than one word
        if not counts or worded / len(counts) < 0.2:  # noqa: PLR2004 -- bash's fifth
            why = "--overlay-mode chunk-word needs sentences with their words"
            refuse(f"this {t.source} is word-level (e.g. whisper-cli -sow/-ml 1): {why}")
    spaced = any(" " in c.text for c in t.chunks)  # a cue of more than one word
    if mode in ("word", "word-highlight") and not t.has_words and spaced:
        tools = f"whisper-cli -sow -ml 1 or -ojf; {_WHISPERS}"
        why = f"--overlay-mode {mode} needs word timings or one word per cue"
        refuse(f"{why}; {t.source} has neither ({tools})")


def _filled(o: ConvertOptions, picture: Picture | None, *, clear: bool) -> BarKind:
    """What fills a bar: the resize's blur, where a fit leaves rows for one; else the picture's own.

    Two rows at most are its rounding to even sizes, no bar. ``clear``: the output keeps a
    transparency.
    """
    if picture is not None and blurred_fit(o.resize_mode, o.bblur):
        source, target = picture.source, picture.target
        if target.height - Fraction(target.width * source.height, source.width) > 2:  # noqa: PLR2004 -- rows
            return "blurred"
    return "dark or clear" if clear else "black"


def _bar(  # noqa: PLR0913 -- the job, its media, the chain, the frame's height, its bar's kind
    o: ConvertOptions, runner: Runner, media: Media, chain: str, *, height: int, kind: BarKind
) -> Bar | None:
    """A bar under the picture the text will sit on (bash's bottom_bar): read-only passes.

    What is black under the picture, the frames sampled through ``chain`` (``detection_chain``),
    the resize alone: the source's own bars and the resize's. ``height`` is the planned frame's --
    the one the ASS is drawn for, which the chain makes (bash read it from ffmpeg's log: 360 in
    the tests).
    """
    duration = media.duration
    if duration is None and media.video is not None:
        duration = media.video.duration
    times, frames = bar_times(duration)
    samples = [ffmpeg_args(bar_args(o.input, at, frames, chain), runner.cores) for at in times]
    ffmpeg = ("ffmpeg", "-hide_banner", "-nostdin")
    # a sample that fails prints nothing (bash: || true)
    printed = "".join(runner.capture([*ffmpeg, *args]).stdout for args in samples)
    lowest = bar_rows(printed)
    bar = bar_centre(height, lowest, o.font_size, kind) if lowest is not None else None
    if bar is not None:
        note(bar.note)
    return bar


def detection_chain(
    o: ConvertOptions, picture: Picture | None, video: Video, *, clear: bool, whole: bool
) -> str:
    """The picture the text will sit on, as a -vf prefix: "" or "FILTERS," (bash's det).

    The resize alone, its blurred bars filled black (``measure``): the bar is the picture's
    geometry -- the source's and the resize's -- and no effect before the text moves it, while
    they recolour it (bash read it after them: an inverted bar went unseen, a blur's spill
    took 6 rows of 92). Built from an unlabelled start, as bash's text was: the head's own
    first chain then reads -vf's input (its note was given with the render's head).

    ``clear``: the output keeps a transparency, so a colour counts by its alpha, as it is seen;
    else the colours hidden under one are shown, and count. ``whole``: it holds a pixel opaque or
    clear, a GIF, so it counts whole or not at all. Without its alpha, for cropdetect takes
    one with it as RGB, not its luma: a dark row was picture in ``yuv420p`` and bar in ``yuva420p``.
    """
    det = Open(()).then(*reserved(video), *straight(video))
    if picture is not None:
        det, _ = head(o.resize_mode, o.bblur, picture, Labels(), det, measure=True)
    if clear:
        det = det.then(
            *(drawn_whole(video) if whole else ()), Filter("premultiply", (("inplace", "1"),))
        )
    return _vf(det.then(*(without_alpha(video) if transparent(video) else ()), *measured(video)))


def _vf(graph: Open) -> str:
    """A graph as a -vf prefix: "" or "FILTERS,"."""
    return f"{graph.close().render()}," if graph.filters or graph.chains else ""


def font_metrics(fonts: str, style: Style) -> Metrics | None:
    """The shipped font's metrics for the style's weight; None: its lines estimated.

    None for another font (libass finds it, ffman cannot) or a font file missing or unreadable.
    """
    if style.font.lower() != FONT.lower():  # libass: ass_strcasecmp
        return None
    try:
        return parse((Path(fonts) / FONT_FILES[bold(style)]).read_bytes())
    except OSError, ValueError:
        return None


def _subtitles(  # noqa: PLR0913 -- the subtitles, where, what, how big, how, with which fonts
    subs: str,
    data: bytes,
    runner: Runner,
    t: Transcript,
    *,
    shown: tuple[int, int],
    style: Style,
    fonts: str,
    frame: Fraction | None,
) -> Path:
    """The ASS to burn, written -- a transcript's, or the user's own copied -- and where."""
    if t.fmt in PASSED_THROUGH:
        path = runner.workdir / f"subs.{t.fmt}"
        _ = path.write_bytes(script.burned(passed(data, subs).data))
    else:
        # the source's frames: a burn keeps them, so its words' animations end a frame early
        text, notes = ass_script(t, *shown, style, frame=frame, metrics=font_metrics(fonts, style))
        path = runner.workdir / "subs.ass"
        _ = path.write_bytes(text.encode())  # libass reads UTF-8, whatever the locale
        for said in notes:
            note(said)
    return path
