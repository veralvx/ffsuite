"""Tags and chapters kept (spec 3.13).

The tags an output holds not, told; chapters as Vorbis comments where ffmpeg's muxers write
none (Ogg, FLAC).
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Final

import ffmeta
from ffmeta import vorbis
from ffmeta.convert import convert
from ffmeta.fields import Format, key
from ffmeta.files import is_metadata
from ffmeta.model import Chapter, Metadata, folded

from ffman.errors import FfmanError, refuse
from ffman.jobs.convert import output
from ffman.jobs.meta.io import applied, read_input
from ffman.media import flac
from ffman.media.paths import ext_of, file_url
from ffman.media.probe import Media
from ffman.media.run import Runner
from ffman.plan.encode import family
from ffman.plan.request import ConvertOptions

COMMENTED: Final = frozenset({"ogg", "oga", "ogv", "spx", "opus", "flac"})  # oggenc.c, flacenc.c
_CHAPTER: Final = re.compile(r"CHAPTER[0-9]{3}(?:NAME|URL)?", re.IGNORECASE)  # a name
_READ_AS_CHAPTER: Final = re.compile(r"CHAPTER[0-9].*", re.IGNORECASE)  # oggparsevorbis.c, about
_TRACKED: Final = {family("mp4"), family("mkv"), family("webm")}  # each stream has a language
_ARGUMENT: Final = 131072  # Linux's most bytes an argument, its NUL among them (execve(2))
_MILLISECOND: Final = Fraction(1, 1000)
_HEARD: Final = (
    "1"  # a trial's seconds: sound written (0.001, before a Vorbis' second packet: none)
)
_MUXERS: Final = frozenset(
    {"encoder", "major_brand", "minor_version", "compatible_brands"}
)  # theirs


@dataclass(frozen=True, slots=True)
class Given:
    """Where a job's tags and chapters come from: --metadata's file, else the input."""

    media: Media
    source: str  # the input's path
    applied: Path | None = None  # --metadata's file, as ffmetadata


@dataclass(frozen=True, slots=True)
class Tagging:
    """The arguments that write the chapters as comments, and every note."""

    args: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def tagging(runner: Runner, given: Given, held: list[str], ext: str) -> Tagging:
    """The job's tags and chapters into a .``ext``.

    ``held``: the job's trial, its metadata mapped, already known held (3.11).
    """
    meta = read_input(str(given.applied), runner).meta if given.applied is not None else None
    tags = [(tag.name, tag.value) for tag in meta.tags] if meta else list(given.media.tags)
    # an empty tag says nothing: no loss
    asked = [(name, value) for name, value in tags if value and name.lower() not in _MUXERS]
    write = _into_ogg if ext in COMMENTED and ext != "flac" else _into_file
    args, notes = write(runner, given, asked, held, ext)
    if ext not in COMMENTED:
        return Tagging(tuple(args), tuple(notes))
    own, read = _own_chapters(given.source) if meta is None else ((), ())
    chapters = own or (meta or given.media).chapters
    fmt: Format = "vorbis" if own else "ffmetadata"
    notes.extend(read)  # told with the job's others (F6)
    if not chapters:
        return Tagging(tuple(args), tuple(notes))
    chapters = _unimplied(chapters, given.media.duration)
    converted = convert(Metadata(chapters=chapters), fmt, "vorbis")
    pairs, written = vorbis.comments(converted.meta)
    cleared, lost = _clashing(tags, pairs)
    long = too_long(pairs)
    notes += [*lost, *converted.notes, *written, *([long] if long else [])]
    # encoder= first: ffmpeg's dictionary moves its last entry into the slot of one replaced
    # (dict.c), and the muxer replaces encoder -- else the last title would precede its time
    args += ["-map_chapters", "-1", *metadata([("encoder", "")]), *cleared, *metadata(pairs)]
    return Tagging(tuple(args), tuple(notes))


def metadata(tags: Iterable[tuple[str, str]], where: str = "") -> list[str]:
    """Each tag as ffmpeg takes it: its value raw, an empty one removing the name."""
    given = (f"{name}={value}" for name, value in tags)
    return [
        arg for tag in given if len(tag.encode()) < _ARGUMENT for arg in (f"-metadata{where}", tag)
    ]


def too_long(tags: Iterable[tuple[str, str]]) -> str | None:
    """The note of the tags ``metadata`` leaves out: past the bytes the system gives an argument."""
    names = [name for name, value in tags if len(f"{name}={value}".encode()) >= _ARGUMENT]
    return f"the tags {', '.join(names)}: 128 KiB or longer: left out" if names else None


def _clashing(
    tags: list[tuple[str, str]], pairs: Iterable[tuple[str, str]]
) -> tuple[list[str], tuple[str, ...]]:
    """The tags whose names the chapters are written by, removed first; noted unless the same."""
    chapters = {name.upper(): value for name, value in pairs}
    names = [name for name, _ in tags if name.upper() in chapters]
    lost = [name for name, value in tags if chapters.get(name.upper(), value) != value]
    cleared = [(name, "") for name in names]
    why = f"the tags {', '.join(lost)}: the chapters are written by these names: left out"
    return [*metadata(cleared), *metadata(cleared, ":s")], (why,) if lost else ()


def _into_file(
    runner: Runner, given: Given, asked: list[tuple[str, str]], held: list[str], ext: str
) -> tuple[list[str], list[str]]:
    """The tags as the output's own: the arguments the map leaves to give, and the losses noted.

    An Ogg's are its streams', which no global map takes: each given by ``-metadata`` (a map
    from a stream would end ffmpeg's own copy of each stream's).
    """
    args: list[str] = []
    mp4 = family(ext) == family("mp4")
    language: tuple[str, str] | None = None
    if given.media.tags_on_stream and given.applied is None:
        if family(ext) in _TRACKED:  # its language is its stream's, copied: no word on the file
            language = next((tag for tag in asked if tag[0].lower() == "language"), None)
            asked = [tag for tag in asked if tag != language]
        args = metadata(asked)
    # an MP4 of no packet has no track read, and of sound alone few of its tags (measured)
    seconds = _HEARD if mp4 and (language or given.media.video is None) else "0"
    if not asked and language is None:
        return args, []
    trial = output.trial(runner, [*held, *args], ext, read_tags=True, seconds=seconds)
    return args, _dropped([name for name, _ in asked], language, trial, ext)


def _into_ogg(
    runner: Runner, given: Given, asked: list[tuple[str, str]], held: list[str], ext: str
) -> tuple[list[str], list[str]]:
    """The tags on an Ogg's streams, whose own ffmpeg keeps over the file's (``oggenc.c``).

    --metadata's replace each stream's; the media's go on a lone stream; else what no stream
    holds is noted.
    """
    # the last of a name, as ffmpeg's dictionary; one read back as a chapter is no tag to find
    last = {folded(name): (name, value) for name, value in asked}
    asked = [tag for tag in last.values() if not _READ_AS_CHAPTER.fullmatch(tag[0])]
    args: list[str] = []
    if given.applied is not None:
        own = given.media.tags if given.media.tags_on_stream else ()
        stays = _MUXERS | {"language"}
        old = [(name, "") for name, _ in own if name.lower() not in stays]
        args = metadata([*old, *asked], ":s")
    if not asked:
        return args, []
    streams, lost = _unheld(runner, asked, [*held, *args], ext)
    if lost and streams == 1 and given.applied is None:
        args = metadata(lost, ":s")
        _, lost = _unheld(runner, asked, [*held, *args], ext)
    names = ", ".join(name for name, _ in lost)
    why = f"the tags {names}: the .{ext}'s streams have their own: left out"
    return args, [why] if lost else []


def _parts(value: str) -> list[str]:
    """A value's parts, sorted: ffmpeg joins the comments of one name by ``;``, in its order.

    ``comment`` and ``DESCRIPTION`` are one name there (``ff_vorbiscomment_metadata_conv``).
    """
    return sorted(value.split(";"))


def _unheld(
    runner: Runner, asked: list[tuple[str, str]], held: list[str], ext: str
) -> tuple[int, list[tuple[str, str]]]:
    """A trial .``ext``'s streams, counted, and each tag asked that none holds."""
    streams = output.trial(runner, held, ext, read_tags=True, seconds=_HEARD).streams
    found = [(key(name), _parts(value)) for stream in streams for name, value in stream]
    names = {name for name, _ in found}
    together: dict[str, list[str]] = defaultdict(list)
    for name, value in asked:
        together[key(name)].append(value)
    lost = [
        (name, value)
        for name, value in asked
        for known in (key(name),)
        if (known, _parts(value)) not in found
        and (known, _parts(";".join(together[known]))) not in found
        and not (known == "language" and known in names)  # a stream's own is the true one
    ]
    return len(streams), lost if streams else []  # none read: no loss known


def _own_chapters(source: str) -> tuple[tuple[Chapter, ...], tuple[str, ...]]:
    """A FLAC's chapters from its own comment block, byte-exact (``media.flac``); none, the probe's.

    ffmpeg reads a FLAC with a CUESHEET block with the block's tracks overwriting the comments'
    chapters of the same id (flacdec.c, avpriv_new_chapter: measured), and a text export cannot
    tell a value's line break from two comments. Malformed comments are read as ffmpeg reads
    them, noted.
    """
    comments = (flac.comments(source) or ()) if ext_of(source) == "flac" else ()
    held = [(name, value) for name, value in comments if _CHAPTER.fullmatch(name)]
    try:
        return vorbis.read(vorbis.text(held), source).chapters, ()
    except ffmeta.Error as malformed:  # ffmpeg skips what it cannot read: so do we, said
        return (), (f"the source's chapter comments: {malformed}: read as ffmpeg reads them",)


def _dropped(
    asked: list[str], language: tuple[str, str] | None, trial: output.Trial, ext: str
) -> list[str]:
    """Each tag asked a .``ext`` holds not, by its ``trial`` read back; none if unreadable.

    ``language``: a stream's, looked for on the streams.
    """
    kept = trial.tags
    if kept is None:
        return []
    # a FLAC's comment is read back by ffmpeg's generic key: DISCSUBTITLE as disc_subtitle
    known = key if ext == "flac" else str
    kept = {known(name) for name in kept}
    if ext == "flac":  # held, and read back as a chapter
        asked = [name for name in asked if not _READ_AS_CHAPTER.fullmatch(name)]
    missing = [name for name in asked if known(name.lower()) not in kept]
    if language is not None and trial.streams:  # none read: no loss known
        name, value = language
        missing += [] if any(("language", value) in s for s in trial.streams) else [name]
    return [f"the tags {', '.join(missing)}: a .{ext} holds them not: left out"] if missing else []


def _unimplied(chapters: tuple[Chapter, ...], duration: Fraction | None) -> tuple[Chapter, ...]:
    """In time order, the last one's end gone if the media's, so one that says more is noted lost.

    Within a millisecond -- the comments' own precision, and ffmpeg's: it ends a comment's last
    chapter at the duration rounded to its 1/1000 time base (measured, 3.007 for 3.0065). An end
    at the next one's start is no loss either: ffmeta's writer knows.
    """
    *before, last = sorted(chapters, key=lambda chapter: chapter.start)
    end = last.end
    if end is not None and duration is not None and abs(end - duration) < _MILLISECOND:
        last = replace(last, end=None)
    return (*before, last)


@dataclass(frozen=True, slots=True)
class Applied:
    """A metadata file as ffmetadata for ffmpeg to apply, and a note for each step to it.

    The notes are told with the job's others, after its refusals (F6).
    """

    path: Path | None = None
    notes: tuple[str, ...] = ()


def metadata_file(o: ConvertOptions, runner: Runner, media: Media, out_ext: str) -> Applied:
    """--metadata's file as ffmetadata, else an attached one's where attachments are not held.

    A flow calls it after its own refusals and before any pass (F6), so a malformed file
    never precedes an output that exists, a container refused, a transcript unreadable.
    """
    if o.metadata is not None:  # the user's word wins
        return Applied(*applied(o.metadata, runner, media.duration))
    if family(out_ext) == family("mkv"):  # attachments carried as they are (3.14)
        return Applied()
    return _attached(runner, o.input, media)


def _attached(runner: Runner, source: str, media: Media) -> Applied:
    """The first attached metadata file that applies, as --metadata would (3.14).

    Tried in order: one refused is noted with its reason, never a refusal of the job (an
    attachment, not the user's word); those after the one applied, noted left out.
    """
    notes: list[str] = []
    applied_name: str | None = None
    result: Path | None = None
    for index, attachment in enumerate(media.attachments):
        name = attachment.filename
        if name is None or not is_metadata(ext_of(name)):
            continue
        if applied_name is not None:
            notes.append(f"the attached {name}: {applied_name} applied already: left out")
            continue
        dumped = runner.workdir / f"attached{index}.{ext_of(name)}"  # only now: none made for none
        # ffmpeg dumps it, then exits non-zero (no output file given): the file is the answer
        dump = [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-y",
            f"-dump_attachment:t:{index}",
            str(dumped),
        ]
        _ = runner.capture([*dump, "-i", file_url(source)])
        try:
            if not dumped.is_file():
                refuse("ffmpeg extracted none")  # as the cover's (3.15)
            result, told = applied(str(dumped), runner, media.duration)
        except (FfmanError, ffmeta.Error) as why:  # ours (none extracted), ffmeta's (malformed)
            notes.append(f"the attached {name}: {why}: left out")
            continue
        applied_name = name
        notes.append(f"the attached {name}: its tags and chapters applied, in place of the media's")
        notes.extend(told)  # its conversion's own, after what it is
    return Applied(result, tuple(notes))
