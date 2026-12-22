"""Transcripts in, chunks and words out: the bash ffman's ingest_subs, stage by stage.

The format's reader (``readers``) gives cues; the normalisers (``normalize``)
make them chunks and, where the source times words, words. U+FFFE (valid UTF-8,
rejected by ffmpeg's subtitle decoders) reads as U+FFFD, noted. ASS and SSA pass
through, no cue of ffman's: burned and attached from its copy -- UTF-8, NUL and
U+FFFE as U+FFFD (``passed``), its events as libass reads them (``subs/script.py``) --
if both ffmpeg's reader and libass take it (``_script``).
"""

import codecs
import re
from collections import defaultdict
from collections.abc import Sequence
from typing import Final, NamedTuple

from subverter import readers
from subverter.markup import Markup, unclosed
from subverter.readers.utf8 import Nuls, nul_notes, utf16
from subverter.transcript import Chunk, Cue, Transcript, Word

from ffman.errors import refuse, shown
from ffman.media.paths import ext_of
from ffman.subs import normalize, script
from ffman.subs.markup import hidden

# the formats kept as scripts, no cue of ffman's: burned and attached from its copy (``passed``)
PASSED_THROUGH: Final = ("ass", "ssa")
_FFFD: Final = "\ufffd"
_FFFD_BYTES: Final = _FFFD.encode()
_FFFE: Final = "\ufffe"
_FFFE_BYTES: Final = _FFFE.encode()
# libavcodec/decode.c (utf8_check, n8.1.2): rejects 0xFFFE, dropping the cue or failing the job
_FFFE_WHY: Final = "U+FFFE noncharacters read as U+FFFD (ffmpeg's decoders reject U+FFFE)"
_LINE_END: Final = re.compile(rb"\r\n|\r|\n")  # an editor's: the line a note or refusal names
_SIGNATURE: Final = b"[Script Info]"  # ffmpeg's ``ass_probe``: its 13 bytes, after blank lines
# libass's ``process_text`` and ``process_line``: a line, its BOMs and then spaces skipped
_LIBASS_LINE: Final = re.compile(rb"(?:\xef\xbb\xbf)*[ \t]*([^\r\n]*)")
_INFO: Final = _SIGNATURE.lower()  # libass's sections, by any case (``ass_strncasecmp``)
_STYLES: Final = (b"[v4+ styles]", b"[v4 styles]")  # each a type
_SECTIONS: Final = (_INFO, *_STYLES, b"[events]", b"[fonts]")  # any other leaves the last one
_SCRIPT_TYPE: Final = re.compile(rb"ScriptType:.*4\.00\+?[ \t]*")  # ``parse_script_type``


class Passed(NamedTuple):
    """An ASS's or SSA's bytes as ffmpeg is given them; their notes."""

    data: bytes
    notes: tuple[str, ...]


def passed(data: bytes, name: str) -> Passed:
    """The copy of ``data`` ffmpeg is given: UTF-8 (``_utf8``), NUL and U+FFFE as U+FFFD, noted.

    Kept, a NUL ends libass's script -- burned, every later event lost -- and ffmpeg's ASS
    reader cuts its line there, the rest a header line; one first on a line, or two in a row,
    ends its reading (measured, libass 0.17.1 and ffmpeg 8.1.2): U+FFFD, as in the transcripts
    ffman reads (``utf8.nul_notes``). U+FFFE is valid UTF-8 (Unicode Corrigendum #9) but
    rejected by ffmpeg's subtitle decoders (``libavcodec/decode.c`` ``utf8_check``, n8.1.2):
    attached into MP4 or WebM, or decoded back from Matroska, any event holding one -- in its
    text or style name -- is dropped or fails the job; U+FFFD keeps every event and matches
    style names alike. A UTF-16 file (its BOM) is recoded first, so its U+0000s and U+FFFEs
    are UTF-8 bytes then.
    """
    data = _utf8(data, name)
    notes: list[str] = []
    if (first := data.find(b"\0")) >= 0:
        nuls = Nuls(data.count(b"\0"), f"line {_line(data, first)}")
        data = data.replace(b"\0", _FFFD_BYTES)
        notes += nul_notes(nuls)
    if (first := data.find(_FFFE_BYTES)) >= 0:
        count = data.count(_FFFE_BYTES)
        line = _line(data, first)
        data = data.replace(_FFFE_BYTES, _FFFD_BYTES)
        notes.append(f"{count} {_FFFE_WHY}: the first in line {line}")
    return Passed(data, tuple(notes))


def _utf8(data: bytes, name: str) -> bytes:
    """``data`` as UTF-8: a UTF-16 file (its BOM) recoded, as ffmpeg's reader recodes it.

    Refused at the line where it is neither, as subverter refuses a transcript not UTF-8:
    ``not UTF-8: NAME (line N)``, or ``not UTF-16`` (``utf16``). ffmpeg's ``ass`` filter gives
    libass no codepage, which then reads a byte not UTF-8 as its Latin-1 character
    (``ass_utf8_get_char``: CP1252's quotes become controls) and a UTF-16 script up to its
    first NUL byte -- no track, the burn failed; ffmpeg's decoder drops an event not UTF-8
    from the attached track, and its reader takes a lone surrogate for a NUL
    (``ff_text_r8``) -- each measured.
    """
    text = utf16(data, name, _lines)
    if text is not None:
        return text.encode()
    try:
        _ = data.decode()
    except UnicodeDecodeError as e:  # its start a character's: what is before it is whole
        refuse(f"not UTF-8: {name} (line {_line(data, e.start)})")
    return data  # UTF-8 already: no second copy


def _lines(text: str) -> int:
    """How many lines ``text`` holds, as an editor counts them (``_line``)."""
    data = text.encode()
    return _line(data, len(data))


def _line(data: bytes, at: int) -> int:
    """The line offset ``at`` is on, from 1, as an editor counts them."""
    return len(_LINE_END.findall(data, 0, at)) + 1


def _script(data: bytes, fmt: str, name: str, notes: tuple[str, ...]) -> None:
    """Refused unless ``data`` is a script ffmpeg detects and libass draws, after ``notes``.

    ffmpeg's detection (``ass_probe``): ``[Script Info]`` first, after a UTF-8 BOM and blank lines
    -- else, probed, no reader or the LRC one (a ``[`` first): an empty track, unnoted (measured).
    ffman's attach names the demuxer (``-f ass``: a probe reads a file's first MiB alone) and libass
    seeks no signature; held so the file is one ``ffmpeg -i`` takes for ASS. libass's: a type, a
    styles section or ``[Script Info]``'s ``ScriptType`` of ``4.00+`` or ``4.00`` -- else no
    track, the burn failed (measured).
    """
    kind = "an SSA" if fmt == "ssa" else "an ASS"
    if not data.removeprefix(codecs.BOM_UTF8).lstrip(b"\r\n").startswith(_SIGNATURE):
        refuse(f"not {kind} file: {name} (its first line is not [Script Info])", notes)
    info = False
    for found in _LIBASS_LINE.finditer(data):
        line = found[1]
        section = line[: len(_INFO)].lower()  # as long as the longest section's name
        if section.startswith(_STYLES):
            return
        if section.startswith(_SECTIONS):
            info = section.startswith(_INFO)
        elif info and _SCRIPT_TYPE.fullmatch(line):
            return
    why = "no [V4+ Styles] or [V4 Styles] section, nor ScriptType v4.00+ or v4.00"
    refuse(f"not {kind} file: {name} ({why})", notes)


def _markup_notes(cues: Sequence[Cue], markup: Markup) -> list[str]:
    """The notes of what markup hid or cut of the texts: SubRip's braced runs, WebVTT's tags."""
    if markup is Markup.SUBRIP and (runs := [run for cue in cues for run in hidden(cue.text)]):
        how = "ASS's override blocks, as ffmpeg and mpv hide them"
        return [f"{len(runs)} braced runs hidden, {how}: {_first(runs)}"]
    if markup is Markup.WEBVTT and (cut := [rest for cue in cues if (rest := unclosed(cue.text))]):
        what = f"{len(cut)} texts cut at a < with no > after it, a tag to their end (W3C)"
        return [f"{what}: the first, {shown(cut[0].rstrip())}"]
    return []


def _first(texts: Sequence[str]) -> str:
    """A note's first text, quoted."""
    return f"the first, {shown(texts[0])}"


def _dropped(texts: Sequence[str], how: str) -> list[str]:
    """The note of the cues dropped ``how``, their texts lost: counted, the first named."""
    return [f"{len(texts)} cues dropped: {how}, {_first(texts)}"] if texts else []


def _undrawn(found: script.Script) -> list[str]:
    """The notes of a script's events drawn otherwise than written, or not at all."""
    notes: list[str] = []
    if commas := found.commas:
        what = "events timed with a comma, read as its point"
        notes.append(f"{len(commas)} {what} (libass reads none): {_first(commas)}")
    notes += _dropped(found.reversed, "ending before they begin")
    if stray := found.stray:
        notes.append(f"{len(stray)} events outside [Events]: not drawn: {_first(stray)}")
    return notes


def _noncharacters(
    chunks: tuple[Chunk, ...], words: tuple[Word, ...]
) -> tuple[tuple[Chunk, ...], tuple[Word, ...], list[str]]:
    """Replace U+FFFE with U+FFFD in kept chunks and words, noting the count and first text.

    Valid UTF-8 (Unicode Corrigendum #9) kept by subverter, but rejected by ffmpeg's subtitle
    decoders (``libavcodec/decode.c`` ``utf8_check``, n8.1.2): kept, ``--add-subs`` drops the
    cue silently or fails the job, and ffman's bundled fonts lack a glyph for it while mapping
    U+FFFD. Each cue counts its speaker lead's occurrences plus the larger of its body's (after
    the lead) and its placed words' occurrences, so a word timing carrying its sentence's U+FFFE
    is counted once, and one in words alone is still replaced and noted.
    """
    by_segment: dict[str, list[Word]] = defaultdict(list)
    for word in words:
        by_segment[word.segment].append(word)
    total = 0
    first: str | None = None
    for chunk in chunks:
        in_lead = chunk.lead.count(_FFFE)
        in_body = chunk.text.count(_FFFE, len(chunk.lead))
        seg_words = by_segment.get(chunk.segment, ())
        word_hits = [w.text for w in seg_words if _FFFE in w.text]
        in_words = sum(text.count(_FFFE) for text in word_hits)
        if count := in_lead + max(in_body, in_words):
            total += count
            if first is None:
                first = chunk.text if (in_lead or in_body) else word_hits[0]
    if first is None:
        return chunks, words, []
    cleaned_chunks = tuple(
        Chunk(
            c.start,
            c.end,
            c.text.replace(_FFFE, _FFFD),
            c.segment,
            c.lead.replace(_FFFE, _FFFD),
        )
        for c in chunks
    )
    cleaned_words = tuple(
        Word(w.segment, w.start, w.end, w.text.replace(_FFFE, _FFFD)) for w in words
    )
    return cleaned_chunks, cleaned_words, [f"{total} {_FFFE_WHY}: the first, {shown(first)}"]


def ingest(name: str, data: bytes) -> Transcript:
    """A transcript from its bytes, as bash's ingest_subs read it: its refusals, its notes."""
    fmt = ext_of(name)
    if fmt in PASSED_THROUGH:
        copy, notes = passed(data, name)
        _script(copy, fmt, name, notes)
        found = script.read(copy)
        notes = (*notes, *_undrawn(found))
        if not found.drawn:
            refuse(f"no timed text found in: {name}", notes)
        return Transcript(fmt, f".{fmt}", has_words=False, chunks=(), words=(), notes=notes)
    found = readers.read(fmt, data, name)
    markup = found.markup
    chunks, untimed, reversed_, same_start, named = normalize.cues(found.cues, markup)
    notes = list(found.notes)
    notes += _dropped(untimed, "no time read for their start or end")
    notes += _dropped(reversed_, "ending before they begin")
    notes += _dropped(same_start, "beginning with the next, one cue shown at a time")
    notes += _markup_notes([c for k, c in enumerate(found.cues) if k not in named], markup)
    if not chunks:  # after every note that says why
        refuse(f"no timed text found in: {name}", tuple(notes))
    placed_words: tuple[Word, ...] = ()
    word_notes: list[str] = []
    if found.has_words:
        placed_words, placed, bare = normalize.words(chunks, found.words, markup)
        if placed:
            why = "(untimed, tied, out of order or outside their sentence)"
            word_notes.append(
                f"{placed} words had no usable time of their own {why}: placed between their "
                + "neighbours"
            )
        if bare:
            word_notes.append(
                f"{bare} sentences had no word timings: shown without word highlighting"
            )
    chunks, placed_words, fffe_notes = _noncharacters(chunks, placed_words)
    notes += fffe_notes + word_notes
    return Transcript(fmt, found.source, found.has_words, chunks, placed_words, tuple(notes))
