"""CSV, TSV and plain text, as the whisper tools write them.

CSV whisper-cli's (``-ocsv``; ``-di``'s ``speaker`` where a cue has one), quoted by RFC 4180; TSV
OpenAI whisper's and WhisperX's (``WriteTSV``), which quote nothing: a tab or a line break a space;
plain text a line a cue (``-otxt``, ``WriteTXT``). By word, a row a word (``-ml 1 -sow``).
"""

import csv
import io
from typing import Final

from subverter.markup import Markup
from subverter.transcript import Reading
from subverter.writers.parts import Form, Holds, Part, noted
from subverter.writers.words import losses, split, timed, units

__all__ = ["CSV", "CSV_WORDS", "TSV", "TSV_WORDS", "TXT"]


def _line(part: Part) -> str:
    return part.text.replace("\n", " ")


def _csv(_reading: Reading, parts: list[Part]) -> str:
    said = any(part.speaker for part in parts)
    out = io.StringIO()
    rows = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_NONNUMERIC)
    _ = out.write("start,end,speaker,text\n" if said else "start,end,text\n")
    for part in parts:
        speaker = [part.speaker] if said else []
        rows.writerow([part.start, part.end, *speaker, part.text])
    return out.getvalue()


def _tsv(_reading: Reading, parts: list[Part]) -> str:
    rows = [f"{part.start}\t{part.end}\t{_line(part)}\n" for part in parts]
    return "start\tend\ttext\n" + "".join(rows)


def _txt(_reading: Reading, parts: list[Part]) -> str:
    return "".join(f"{_line(part)}\n" for part in parts)


def _losses(reading: Reading, parts: list[Part]) -> list[str]:
    found = timed(reading, parts)
    apart = [one.part.text for one in found if len(units(one)) > 1]
    return [*losses(found), *noted(apart, "cues written a row a word, no row saying its cue")]


CSV: Final = Form("CSV", frozenset((Holds.TIMES, Holds.BREAKS, Holds.SPEAKERS)), _csv, Markup.PLAIN)
TSV: Final = Form("TSV", frozenset((Holds.TIMES,)), _tsv)
CSV_WORDS: Final = Form(
    "CSV by word",
    CSV.holds | {Holds.WORDS},
    lambda reading, parts: _csv(reading, split(reading, parts)),
    words=True,
    losses=_losses,
)
TSV_WORDS: Final = Form(
    "TSV by word",
    TSV.holds | {Holds.WORDS},
    lambda reading, parts: _tsv(reading, split(reading, parts)),
    words=True,
    losses=_losses,
)
TXT: Final = Form("plain text", frozenset(), _txt)
