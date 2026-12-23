"""The readers: a transcript's format to what it holds -- cues, word timings, notes, refusals."""

from typing import Final

from subverter._errors import refuse
from subverter.readers import ass, lrc, subrip, table, webvtt, whisper, whisper_filter
from subverter.transcript import Reading

__all__ = ["FORMATS", "read"]

# the formats a reader reads
FORMATS: Final = ("srt", "vtt", "ass", "ssa", "lrc", "csv", "tsv", "json")
_CUES: Final = {"srt": subrip.read, "vtt": webvtt.read}
_READERS: Final = {"lrc": lrc.read, "json": whisper.read}


def read(fmt: str, data: bytes, name: str, *, as_cues: bool = False) -> Reading:
    """One format's reader, on the transcript's bytes (``name``: its name, in messages).

    ``as_cues``: a SubRip's or a WebVTT's highlighted cues as they stand, not read into sentences
    and words.
    """
    if fmt == "txt":
        use = "use whisper-cli -osrt, -ovtt, -olrc, -ocsv, -oj or -ojf"
        theirs = "OpenAI whisper's or WhisperX's"
        refuse(f"a .txt transcript has no timestamps; {use}, or {theirs} srt, vtt, tsv or json")
    if fmt not in FORMATS:
        refuse(f"unsupported subtitle format '.{fmt}' ({', '.join(FORMATS)})")
    match fmt:
        case "srt" | "vtt":
            return _CUES[fmt](data, name, as_cues=as_cues)
        case "ass" | "ssa":
            return ass.read(fmt, data, name)
        case "csv" | "tsv":
            return table.read(fmt, data, name)
        case "json" if whisper_filter.written(data):  # one object a line, no JSON document
            return whisper_filter.read(data, name)
        case _:
            return _READERS[fmt](data, name)
