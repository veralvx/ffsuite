"""The writers: a reading to a format's text, with a note for each thing the format cannot hold.

Every cue of a time is written, overlaps and cues of no length too: a converter is no burn. Its
text is the form's (``subverter.styled``) -- but into its own format, where it is as written.
"""

from typing import Final

from subverter._errors import refuse
from subverter.transcript import Reading
from subverter.writers import ass, lrc, subrip, table, webvtt, whisper
from subverter.writers.parts import Form, Written, parts

__all__ = ["WRITTEN", "Written", "write"]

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


def write(fmt: str, reading: Reading) -> Written:
    """``reading`` as ``fmt`` (``WRITTEN``), and its notes.

    ``json`` and ``json-full`` are whisper-cli's ``-oj`` and ``-ojf``, ``whisperx`` WhisperX's
    JSON; ``ass`` an SSA's too, made one.
    """
    form = _FORMS.get(fmt)
    if form is None:
        refuse(f"unsupported subtitle format to write '{fmt}' ({', '.join(WRITTEN)})")
    if form.words and not reading.has_words:
        refuse(f"no word timings to write as {form.name}: {reading.source} times none")
    found, notes = parts(reading, form)
    return Written(form.write(reading, found), (*notes, *form.losses(reading, found)))
