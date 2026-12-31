"""What a job writes with: this ffmpeg's encoders, and the output through a partial file."""

import os
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ffman.errors import refuse
from ffman.graph import Filter, Open
from ffman.graph.source import reserved, straight, transparent, without_alpha
from ffman.media.paths import ext_of, partial_output
from ffman.media.probe import Audio, Data, Media, Video, stream_tags, tag_names
from ffman.media.run import Runner, first_line, missing, note, put
from ffman.plan.encode import (
    FDK_AAC,
    container_flags,
    enc_time_base,
    family,
    ffv1_slices,
    holds_alpha,
    lossless_args,
    optimizer,
    parse_encoders,
)


def encoders(runner: Runner) -> frozenset[str]:
    """The encoders this ffmpeg has (bash's have_encoder: FFMAN_NO_FDK=1 hides FDK)."""
    listing = runner.capture(["ffmpeg", "-hide_banner", "-encoders"]).stdout
    found = parse_encoders(listing)
    return found - {FDK_AAC} if os.environ.get("FFMAN_NO_FDK") == "1" else found


def write(
    runner: Runner, target: Path, args: list[str], finish: Callable[[str], None] | None = None
) -> None:
    """Write through a partial file beside ``target``: optimised, finished, renamed, printed.

    ``finish`` works on the partial before the rename (a FLAC's CUESHEET block), so the
    target never is without it. Under --dry-run nothing is written: the commands are printed
    with the partial's pattern in its place.
    """
    ext = ext_of(str(target))
    if runner.dry_run:
        _produce(runner, args, str(target.parent / f".ffman.XXXXXX.{ext}"), ext, finish)
        return
    with partial_output(target) as partial:
        _produce(runner, args, str(partial), ext, finish)
    put(str(target))


def _produce(
    runner: Runner, args: list[str], partial: str, ext: str, finish: Callable[[str], None] | None
) -> None:
    """The output made in ``partial``, losslessly optimised if its format has one, finished."""
    runner.ffmpeg([*args, partial])
    optimise = optimizer(ext, partial)
    if optimise is not None:
        if shutil.which(optimise[0]) is None:  # optional: the output kept
            note(f"{missing(optimise[0])}: the .{ext} written unoptimised")
        elif runner.run(optimise) != 0:
            refuse(f"{optimise[0]} failed (its message is above)")
    if finish is not None:
        finish(partial)


@dataclass(frozen=True, slots=True)
class Trial:
    """A header-only trial's answer: ffmpeg's first error line, or the tags it wrote."""

    error: str | None
    tags: frozenset[str] | None = None  # lower-cased; None unread (or unreadable)
    streams: tuple[frozenset[tuple[str, str]], ...] = ()  # each stream's: names lower-cased, values


def trial(
    runner: Runner, args: list[str], ext: str, *, read_tags: bool = False, seconds: str = "0"
) -> Trial:
    """The planned command with ``-t`` 0, or ``seconds``, into a .``ext``; its tags read if asked.

    Each encoder opened, the header written, no frame (spec 3.11); the tags as ffprobe reads
    them (3.13). Under --dry-run too, as a probe: in a directory of its own, gone after.
    """
    with tempfile.TemporaryDirectory(prefix="ffman-trial.") as folder:  # not a job's ffman.*
        written = Path(folder) / f"trial.{ext}"
        argv = [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-v",
            "error",
            *args,
            "-t",
            seconds,
            "-y",
            str(written),
        ]
        done = runner.capture(argv)
        if done.returncode != 0:
            return Trial(first_line(done.stderr))
        return _read_back(runner, written) if read_tags else Trial(None)


def _read_back(runner: Runner, path: Path) -> Trial:
    """A trial's tags as ffprobe reads them; None when it reads none of it."""
    entries = "format_tags:stream_tags"
    done = runner.capture(
        ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "json", str(path)]
    )
    names = tag_names(done.stdout) if done.returncode == 0 else None
    return Trial(None) if names is None else Trial(None, names, stream_tags(done.stdout))


def holds(runner: Runner, args: list[str], ext: str) -> str | None:
    """None if a .``ext`` takes ``args``' streams; else ffmpeg's first error line."""
    return trial(runner, args, ext).error


@dataclass(frozen=True, slots=True)
class Held:
    """One kind of stream as planned: its arguments, the codec a refusal names, asked or not."""

    kind: str  # video, audio: its flag is --KIND-codec
    args: list[str]
    codec: str
    asked: bool


def check_held(
    runner: Runner, ext: str, inputs: list[str], kinds: tuple[Held, ...], rest: list[str]
) -> None:
    """Refused before any work unless a .``ext`` holds each kind's streams (spec 3.11).

    The whole asked of ffmpeg first; on a failure, each kind alone tells which.
    """
    whole = [*inputs, *(arg for held in kinds for arg in held.args), *rest]
    error = holds(runner, whole, ext)
    if error is None:
        return
    for held in kinds:
        dropped = held.codec == "none" and held.asked  # nothing to hold
        if dropped or holds(runner, [*inputs, *held.args, *container_flags(ext)], ext) is None:
            continue
        flag = f"--{held.kind}-codec"
        if held.asked:
            refuse(f"{flag} {held.codec}: a .{ext} holds no {held.codec}")
        refuse(
            f"a .{ext} holds no {held.codec} {held.kind}, the source's: {flag} to give one it holds"
        )
    refuse(f"a .{ext} holds not these streams together: {error}")


def named(asked: str | None, stream: Video | Audio | None) -> str:
    """The codec a refusal names: the one asked, else the source's."""
    if asked is not None and asked != "copy":
        return asked
    return (stream.codec if stream else None) or "unknown"


def source_slices(runner: Runner, media: Media) -> int | None:
    """FFV1's slices for the source's picture, as its encode would take them; None unknown."""
    video = media.video
    if video is None or video.width is None or video.height is None:
        return None
    return ffv1_slices(runner.cores, video.width, video.height)


def opaque(video: Video, codec: str, ext: str) -> tuple[Filter, ...]:
    """What leaves out an alpha the output's ``codec`` cannot hold; none where it can."""
    if not transparent(video) or holds_alpha(codec, ext, video.pixels):
        return ()
    return without_alpha(video)


def lossless_picture(runner: Runner, media: Media, codec: str, ext: str) -> list[str]:
    """The source's pictures (an attached one left: ``0:V``), encoded losslessly in ``codec``."""
    own: list[str] = []
    for n, video in enumerate(media.pictures):
        if bared := (*reserved(video), *straight(video), *opaque(video, codec, ext)):
            own += [f"-filter:v:{n}", Open(()).then(*bared).close().render()]
        if n > 0:  # what the encoder is told below is the first's
            own += [f"-enc_time_base:v:{n}", enc_time_base(video.time_base)]
            own += (
                [f"-color_range:v:{n}", video.color_range or "unknown"] if codec == "ffv1" else []
            )
    time_base = media.video.time_base if media.video else None
    slices = source_slices(runner, media)
    full = media.video is not None and media.video.color_range == "pc"
    encoder = lossless_args(codec, time_base=time_base, slices=slices, full=full)
    return ["-map", "0:V?", *encoder, *own]


@dataclass(frozen=True, slots=True)
class Kept:
    """Streams an output keeps beside the picture and the sound: their arguments, every note."""

    args: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


# what an MP4's or MOV's muxer writes anew by itself: chapters, as a text track
_CHAPTERS: Final = "text"
_NAMELESS: Final = frozenset({None, "unknown", "bin_data"})  # a data stream of no codec
_TS: Final = frozenset({"ts", "m2t", "m2ts", "mts"})  # mpegtsenc.c's
_TIMECODE: Final = "tmcd"  # and, from the picture's tag, a timecode


def data(runner: Runner, media: Media, source: str, ext: str) -> Kept:
    """Each data stream a .``ext`` holds as it is, copied; one it does not, noted.

    But for a timecode, which the muxer writes from the picture's own tag, or keeps as it, and
    chapters' text, always written anew. ``source`` is the input as ffmpeg opens it.
    """
    args: list[str] = []
    notes: list[str] = []
    mp4 = family(ext) == family("mp4")
    for index, stream in enumerate(media.data):
        if stream.tag == _CHAPTERS and media.chapters:
            continue
        mapped = ["-map", f"0:d:{index}"]
        copied = ["-i", source, *mapped, "-c:d", "copy", *container_flags(ext)]
        # one of no codec is known by an MP4's four letters, or in a TS by none: elsewhere, AVI
        # and TS hold it as nothing named, and movenc.c names it a GoPro's telemetry
        home = mp4 if (stream.tag or "").isalnum() else ext in _TS
        named = home or stream.codec not in _NAMELESS
        if named and holds(runner, copied, ext) is None:
            args += mapped
        elif stream.tag != _TIMECODE:
            notes.append(f"{_data_named(index, stream)}: a .{ext} holds it not: left out")
    return Kept((*args, *(("-c:d", "copy") if args else ())), tuple(notes))


def unrendered(media: Media) -> tuple[str, ...]:
    """What a picture made anew leaves out, noted: the video streams after it, and the data."""
    more = len(media.pictures) - 1
    several = f"the {more} video tracks after the first" if more > 1 else "the second video track"
    notes = [f"{several}: one picture is rendered: left out"] if more > 0 else []
    own = {_TIMECODE, _CHAPTERS} if media.chapters else {_TIMECODE}
    notes += [
        f"{_data_named(index, stream)}: not carried by a render: left out"
        for index, stream in enumerate(media.data)
        if stream.tag not in own
    ]
    return tuple(notes)


def _data_named(index: int, stream: Data) -> str:
    known = stream.tag if stream.codec in _NAMELESS else stream.codec
    return f"data track {index + 1} ({known or 'unknown'})"
