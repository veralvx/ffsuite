"""Subtitles and transcripts read into one model, and written from it: cues, words, notes.

Read (``FORMATS``): SubRip, WebVTT, ASS and SSA, LRC, CSV and TSV, and whisper-cli's, OpenAI
whisper's, WhisperX's and ffmpeg's whisper filter's JSON.
Written (``WRITTEN``): SubRip, WebVTT, ASS, LRC, CSV, TSV, plain text, and whisper-cli's and
WhisperX's JSON.
"""

from subverter._errors import Error
from subverter.markup import Drawn, Markup, decoded, drawn, unclosed, unstamped, untagged
from subverter.readers import FORMATS, read
from subverter.transcript import Chunk, Comment, Cue, Event, Reading, Timing, Transcript, Word
from subverter.writers import WRITTEN, By, Written, write

__all__ = [
    "FORMATS",
    "WRITTEN",
    "By",
    "Chunk",
    "Comment",
    "Cue",
    "Drawn",
    "Error",
    "Event",
    "Markup",
    "Reading",
    "Timing",
    "Transcript",
    "Word",
    "Written",
    "decoded",
    "drawn",
    "read",
    "unclosed",
    "unstamped",
    "untagged",
    "write",
]

Error.__module__ = "subverter"  # tracebacks name the public subverter.Error, not its private module
