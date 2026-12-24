"""A transcript as ffman draws one: its chunks and words, no two shown at once."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Chunk:
    """A timed piece of text, its times in milliseconds (bash's chunks.tsv)."""

    start: int
    end: int
    text: str
    segment: str
    lead: str = (
        ""  # its text's start no word holds, drawn before its words (subverter's ``Cue.lead``)
    )


@dataclass(frozen=True, slots=True)
class Word:
    """A timed word of a chunk, its times in milliseconds (bash's words.tsv)."""

    segment: str
    start: int
    end: int
    text: str


@dataclass(frozen=True, slots=True)
class Transcript:
    """What ingesting found: the format, its source's name, the chunks, the words, the notes."""

    fmt: str  # bash's SUBFMT: the extension
    source: str  # bash's SUBSRC: the source's name, in messages
    has_words: bool  # bash's HAS_WORDS: the source times words
    chunks: tuple[Chunk, ...]
    words: tuple[Word, ...]
    notes: tuple[str, ...]
