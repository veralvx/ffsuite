"""A video's subtitle streams (spec 3.12): each copied, converted, or left out -- noted.

What the output holds is asked of ffmpeg (``output.holds``), a trial a candidate: the
stream as it is first, then each text encoder. An image subtitle passes the copy alone:
no conversion makes text of a picture. An ASS or SSA converted is read by ffman first
(``read_first``), as one attached is.
"""

from dataclasses import replace
from pathlib import Path
from typing import Final

import subverter

from ffman.errors import FfmanError, refuse, shown
from ffman.jobs.convert import output, tagging
from ffman.jobs.text import tell
from ffman.media.paths import ext_of, file_url, read_file
from ffman.media.probe import Media, Subtitle
from ffman.media.run import Runner, note
from ffman.plan.encode import container_flags
from ffman.subs import script
from ffman.subs.ingest import PASSED_THROUGH, passed

_TEXT: Final = ("mov_text", "webvtt", "srt", "ass")  # MP4's, WebM's, then Matroska's own


def kept(runner: Runner, media: Media, source: str, ext: str) -> output.Kept:
    """Each of ``media``'s subtitle streams as a .``ext`` holds it, if it does.

    ``source`` is the input as ffmpeg opens it.
    """
    args: list[str] = []
    notes: list[str] = []
    written = 0  # the output's subtitle streams so far: each kept one's index there
    answers: dict[str, str | None] = {}  # one per codec: the trial sees nothing else
    for index, track in enumerate(media.subtitles):
        if track.codec is not None and track.codec in answers:
            codec = answers[track.codec]
        else:
            tried = (c for c in ("copy", *_TEXT) if _holds(runner, source, index, c, ext))
            codec = next(tried, None)  # the first held: as it is, else as text
            if track.codec is not None:
                answers[track.codec] = codec
        if codec is None:
            why = f"a .{ext} holds it neither as it is nor as text"
            notes.append(f"{_named(index, track)} -- {why}: left out")
            continue
        args += ["-map", f"0:s:{index}", f"-c:s:{written}", codec]
        written += 1
        if codec != "copy":
            notes.append(f"{_named(index, track)} converted to {codec}")
    return output.Kept(tuple(args), tuple(notes))


def forwards(name: str, runner: Runner) -> str:
    """The input to read for ``name``: a SubRip or a WebVTT, no cue ending before it begins.

    ffmpeg gives the last cue such a length: an MP4 refused, a WebM of 1193 hours (measured). The
    file is written anew without them, its other cues as they are. One subverter does not read is
    ffmpeg's to read.
    """
    fmt = ext_of(name)
    if fmt not in {"srt", "vtt"}:
        return name
    try:
        reading = subverter.read(fmt, read_file(name), name, as_cues=True)
    except subverter.Error:
        return name
    if not any(c.start is not None and c.end is not None and c.end < c.start for c in reading.cues):
        return name
    written = subverter.write(fmt, reading)
    if written.text == subverter.write(fmt, replace(reading, cues=())).text:
        refuse(f"no timed text found in: {name}", written.notes)
    tell(written.notes)
    path = runner.workdir / f"forwards.{fmt}"
    _ = path.write_bytes(written.text.encode())
    return str(path)


def read_first(runner: Runner, media: Media, source: str, args: list[str]) -> list[str]:
    """A job's ``args``, each ASS or SSA track they convert to MP4's or WebM's read by ffman first.

    ffmpeg's encoders lose what the script says of its text (``subs/script.py``): the track, out
    of ``source`` (as ffmpeg opens it), is written anew as one attached is, an input after the
    others, its names and marks given again. One ffmpeg cannot copy out, or not UTF-8, is as it was.
    """
    args = list(args)
    for index, track in enumerate(media.subtitles):
        mapped = f"0:s:{index}"
        if track.codec not in PASSED_THROUGH or mapped not in args:
            continue
        at = args.index(mapped)
        codec = args[at + 2]  # ``kept``'s: -map 0:s:N -c:s:M CODEC
        if codec not in {"mov_text", "webvtt"}:
            continue
        written = _written(runner, source, index, codec)
        if written is None:
            continue
        if not script.shows(written.read_bytes()):
            note(f"{_named(index, track)} of no text (drawings alone, or nothing): kept empty")
        stream = args[at + 1].removeprefix("-c:")
        named = (("language", track.language), ("title", track.title), *track.others)
        tags = [(name, value) for name, value in named if value is not None]
        note_long = tagging.too_long(tags)
        if note_long is not None:
            note(f"{_named(index, track)}: {note_long}")
        given = tagging.metadata(tags, f":s:{stream}")
        given += [f"-disposition:{stream}", "+".join(track.marks) or "0"]
        args[at : at + 3] = [f"{args.count('-i')}:s:0", *args[at + 1 : at + 3], *given]
        last = len(args) - args[::-1].index("-i") + 1  # after the last input's name
        args[last:last] = ["-f", "ass", "-i", file_url(str(written))]
    return args


def _written(runner: Runner, source: str, index: int, codec: str) -> Path | None:
    """The source's ASS track ``index``, copied out, then written for a ``codec`` track."""
    path = runner.workdir / f"track{index}.ass"
    copy = ["-map", f"0:s:{index}", "-c", "copy", "-f", "ass", str(path)]
    done = runner.capture(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", source, *copy])
    if done.returncode != 0 or not path.is_file():
        return None
    try:
        data = passed(path.read_bytes(), str(path)).data
    except FfmanError:  # not UTF-8
        return None
    made = script.converted(data, None, codec, muxed=True)
    if made.left:
        note(script.crowded(made.left))
    _ = path.write_bytes(made.data)
    return path


def _holds(runner: Runner, source: str, index: int, codec: str, ext: str) -> bool:
    trial = ["-i", source, "-map", f"0:s:{index}", "-c:s", codec, *container_flags(ext)]
    return output.holds(runner, trial, ext) is None


def _named(index: int, track: Subtitle) -> str:
    """``subtitle track N (LANGUAGE, TITLE): CODEC`` -- what a reader knows it by."""
    known = ", ".join(shown(part) for part in (track.language, track.title) if part)
    return f"subtitle track {index + 1}{f' ({known})' if known else ''}: {track.codec or 'unknown'}"
