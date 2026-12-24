"""A metadata job's input and output (spec 3.9, 8): convert's metadata flow's and meta's."""

import sys
from collections.abc import Iterable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from ffmeta.convert import convert
from ffmeta.cue import is_file_name
from ffmeta.fields import Format
from ffmeta.files import EXTENSIONS, format_in, is_metadata, read, write
from ffmeta.model import Metadata, Tag

from ffman.errors import refuse, shown
from ffman.jobs.text import tell, write_text
from ffman.media.paths import ext_of, read_file
from ffman.media.probe import read as probe
from ffman.media.run import Runner


def cue_media(
    path: str | None, source: Format, target: Format, fallback: Path, named: str | None = None
) -> tuple[str, tuple[str, ...]]:
    """The media a cue written from ``path`` names in its FILE, and a note if it is a guess.

    A media file names itself; a metadata file knows no media, so its stem stands in, noted.
    Only a cue made from another format names one: a cue read keeps its own. ``named``
    (meta's --file) names it outright.
    """
    if named is not None:  # meta's --file: the media named, no guess
        return named, ()
    if target != "cue" or (source == "cue" and path is not None):
        return Path(path or fallback).name, ()
    if path is None:  # a new cue: the edits name no media either
        stem = _nameable(Path(fallback).stem)
        return stem, (f"the cue's FILE: {stem}, the media the edits do not name -- check it",)
    if not is_metadata(ext_of(path)):
        return _nameable(Path(path).name), ()
    stem = _nameable(Path(path).stem)
    return stem, (f"the cue's FILE: {stem}, the media a metadata file does not name -- check it",)


def _nameable(name: str) -> str:
    """``name``, a cue's FILE; refused where a cue sheet holds none such."""
    if not is_file_name(name):
        refuse(f"the cue's FILE: no cue sheet holds '{shown(name)}': name it, ffman meta --file")
    return name


def write_output(
    text: str, notes: Iterable[str], target: Path, source: str, runner: Runner
) -> None:
    """The notes told, then ``text`` written (``jobs/text``); an empty one is refused."""
    tell(notes)
    if not text:
        refuse(f"nothing to write: no tag or chapter of {source} is one {target} holds")
    write_text(text, target, runner)


def print_output(text: str, notes: Iterable[str], runner: Runner) -> None:
    """The notes told (stderr), then ``text`` on stdout.

    Nothing under --dry-run; an empty ``text`` prints nothing -- a pipe takes it, no file made.
    """
    tell(notes)
    if not runner.dry_run:  # UTF-8, as a metadata file is, whatever the locale's encoding
        _ = sys.stdout.flush()
        _ = sys.stdout.buffer.write(text.encode("utf-8"))


class Input(NamedTuple):
    """An input's metadata, and its format."""

    meta: Metadata
    fmt: Format
    keys: Format  # whose keys name its tags: ``fmt``'s, but a FLAC's or an Ogg's, Vorbis' own


def read_input(path: str, runner: Runner) -> Input:
    """The input's metadata: a metadata file read, a media file's probed."""
    if is_metadata(ext_of(path)):
        meta, fmt = _read_text(path)
        return Input(meta, fmt, fmt)
    media = probe(path, runner)  # the probe's refusals, as every flow's: no such file, not media
    tags = tuple(Tag(name, value) for name, value in media.tags)
    keys = "vorbis" if media.commented else "ffmetadata"
    return Input(Metadata(tags, chapters=media.chapters), "ffmetadata", keys)


def _read_text(path: str) -> tuple[Metadata, Format]:
    """A metadata file's metadata and its format; refused unless UTF-8."""
    raw = read_file(path)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        refuse(f"not UTF-8: {path} (byte {error.start})")
    fmt = format_in(ext_of(path), text)
    return read(text, fmt, path), fmt


def applied(path: str, runner: Runner, duration: Fraction | None) -> tuple[Path, tuple[str, ...]]:
    """A metadata file as ffmetadata, for ffmpeg to apply (spec 3.10), and its notes.

    The notes are the caller's to tell, with the job's others, after its refusals (F6).

    Refused unless a metadata file, or a cue over several files (several media).
    """
    if not is_metadata(ext_of(path)):
        refuse(
            f"--metadata takes a metadata file ({', '.join('.' + e for e in EXTENSIONS)}): {path}"
        )
    meta, source = _read_text(path)
    if meta.disc is not None and len(meta.disc.files) > 1:
        count = len(meta.disc.files)
        refuse(f"--metadata: a cue over {count} files describes {count} media")
    streams = ("the file's stream sections: not applied -- each stream keeps its own tags",)
    converted = convert(replace(meta, streams=()), source, "ffmetadata")
    written = write(converted.meta, "ffmetadata", duration)
    file = runner.workdir / "applied.ffmeta"
    _ = file.write_bytes(written.text.encode())
    return file, (*(streams if meta.streams else ()), *converted.notes, *written.notes)
