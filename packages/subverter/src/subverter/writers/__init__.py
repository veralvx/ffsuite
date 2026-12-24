"""The writers: a reading to a format's text, with a note for each thing the format cannot hold.

Every cue of a time is written, overlaps and cues of no length too: a converter is no burn. Its
text is the form's (``subverter.styled``) -- but into its own format, where it is as written.

A cue is a chunk, a sentence or so; by word, its words are timed too, each format's own way
(``_BY_WORD``).
"""

from dataclasses import replace
from typing import Final, Literal

from subverter._errors import refuse
from subverter.styled import unmarked
from subverter.transcript import Reading
from subverter.writers import ass, lrc, subrip, table, webvtt, whisper
from subverter.writers.parts import Form, Holds, Written, parts, timings

__all__ = ["WRITTEN", "By", "Written", "write"]

type By = Literal["chunk", "word"]

_FORMS: Final[dict[str, Form]] = {
    "srt": subrip.FORM,
    "vtt": webvtt.FORM,
    "ass": ass.FORM,
    "lrc": lrc.FORM,
    "csv": table.CSV,
    "tsv": table.TSV,
    "txt": table.TXT,
    "json": whisper.CLI,
    "json-full": whisper.CLI_FULL,
    "whisperx": whisper.WHISPERX,
}
WRITTEN: Final = tuple(_FORMS)  # the formats a writer writes
_BY_WORD: Final[dict[str, Form]] = {
    "srt": subrip.WORDS,
    "vtt": webvtt.WORDS,
    "ass": ass.WORDS,
    "lrc": lrc.WORDS,
    "csv": table.CSV_WORDS,
    "tsv": table.TSV_WORDS,
    "json": whisper.CLI_FULL,
    "json-full": whisper.CLI_FULL,
    "whisperx": replace(whisper.WHISPERX, words=True),
}
_BY_CHUNK: Final[dict[str, Form]] = _FORMS | {"json-full": whisper.CLI}
_BY: Final[dict[object, dict[str, Form]]] = {None: _FORMS, "word": _BY_WORD, "chunk": _BY_CHUNK}


def write(fmt: str, reading: Reading, by: By | None = None) -> Written:
    """``reading`` as ``fmt`` (``WRITTEN``), and its notes.

    ``json`` and ``json-full`` are whisper-cli's ``-oj`` and ``-ojf``, ``whisperx`` WhisperX's
    JSON; ``ass`` an SSA's too, made one.

    ``by``: ``"word"``, each word timed, refused where ``reading`` times none or ``fmt`` holds no
    time; ``"chunk"``, none. By default as the format has it: ``json-full`` and ``whisperx`` their
    words, a text into its own format its marks, any other none.
    """
    form = _FORMS.get(fmt)
    if form is None:
        refuse(f"unsupported subtitle format to write '{fmt}' ({', '.join(WRITTEN)})")
    forms = _BY.get(by)
    if forms is None:
        refuse(f"timings by '{by}': by word or by chunk")
    if fmt not in forms:
        refuse(f"no word timings to write as {form.name}: it holds no time")
    form = forms[fmt]
    count = timings(reading)
    if form.words and not count:
        refuse(f"no word timings to write as {form.name}: {reading.source} times none")
    left: tuple[str, ...] = ()
    is_marked = form.owns(reading) and reading.is_marked
    if count and (by == "chunk" or not (is_marked or Holds.WORDS in form.holds)):
        why = ": written by chunk" if fmt in _BY_WORD else f", {form.name} holding none"
        left = (f"{count} word timings left out{why}",)
    if by == "chunk" and reading.has_words:
        reading = _chunks(reading, form)
    found, notes = parts(reading, form)
    return Written(form.write(reading, found), (*notes, *left, *form.losses(reading, found)))


def _chunks(reading: Reading, form: Form) -> Reading:
    """``reading`` without its words, nor, where its texts are written as they are, their marks."""
    cues = reading.cues
    if form.owns(reading):
        cues = tuple(replace(cue, text=unmarked(cue.text, reading.markup)) for cue in cues)
    return replace(reading, has_words=False, cues=cues, words=())
