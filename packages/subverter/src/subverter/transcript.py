"""A transcript, as ffman reads one: its chunks and words, and what its readers found."""

from dataclasses import dataclass

from subverter.markup import Markup

__all__ = ["Chunk", "Comment", "Cue", "Event", "Reading", "Timing", "Transcript", "Word"]


@dataclass(frozen=True, slots=True)
class Chunk:
    """A timed piece of text, its times in milliseconds (bash's chunks.tsv)."""

    start: int
    end: int
    text: str
    segment: str
    lead: str = ""  # its text's start no word holds, drawn before its words (``Cue.lead``)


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


@dataclass(frozen=True, slots=True)
class Event:
    """An ASS or SSA event's fields no other format holds, as written."""

    layer: str
    style: str
    margins: tuple[str, str, str]  # left, right, vertical
    effect: str


@dataclass(frozen=True, slots=True)
class Cue:
    """A timed text as its reader found it: whole ms (None: no time read), its markup kept."""

    start: int | None
    end: int | None
    text: str
    segment: str = ""  # the sentence its words name, where words are timed
    # its text's start no word holds: a speaker, a highlighted sentence's or diarized
    lead: str = ""
    # its speaker, where its file holds one apart: ``lead``'s, an ASS's Name (a WebVTT's, a tag)
    speaker: str = ""
    identifier: str = ""  # a WebVTT's; a SubRip's index is its place
    settings: str = ""  # after its times, as written: a WebVTT's settings, a SubRip's coordinates
    event: Event | None = None  # an ASS's or SSA's


@dataclass(frozen=True, slots=True)
class Comment:
    """What a file says and never shows: a WebVTT's ``NOTE``, an ASS's ``Comment:`` event.

    ``before``, the cue it stands before (from 0; past the last, after every one). A ``NOTE`` has
    no time and no markup.
    """

    before: int
    cue: Cue


@dataclass(frozen=True, slots=True)
class Timing:
    """A word as its reader found it: its sentence, whole ms (None: no time read), its text."""

    segment: str
    start: int | None
    end: int | None
    text: str


@dataclass(frozen=True, slots=True)
class Reading:
    """A reader's answer: its source's name, word timings or not, its cues, words and notes.

    Its cues are its file's, none cut or dropped for drawing: they may overlap, share a start, or
    hold no length or no text. Merged alone: LRC's lines of one start, one cue; a highlighted
    file's cues, one a sentence, its words in ``words``. None is an LRC's line of no text: it
    ends the one before. Its texts keep their line breaks and their
    markup, ``markup`` its kind -- but a highlighted sentence, without the ``<u>`` that wraps whole
    words, nor WhisperX's spaces and breaks in a script it joins by nothing. A speaker its file
    holds apart stands before its text, as its writer's SubRip has it (``Cue.lead``).

    What stands outside its cues is held where a writer can take it: ``title`` (a WebVTT's, an
    ASS's ``Title``, an LRC's ``[ti:]``); ``language`` and ``model``, a whisper JSON's;
    ``comments``; ``header``, the rest as written -- a WebVTT's lines under its signature, first
    (empty for none), then its ``STYLE`` and ``REGION`` blocks; an ASS's lines but its events;
    an LRC's ID tags.
    """

    source: str
    has_words: bool
    cues: tuple[Cue, ...]
    markup: Markup  # stated by every reader: none is plain by omission
    words: tuple[Timing, ...] = ()
    notes: tuple[str, ...] = ()
    title: str = ""
    language: str = ""
    model: str = ""
    header: tuple[str, ...] = ()
    comments: tuple[Comment, ...] = ()
    is_marked: bool = False  # its words timed by marks in its texts (``readers.words``)
    is_open: bool = False  # its last cue's end its reader's own, no line stating it (an LRC's)
