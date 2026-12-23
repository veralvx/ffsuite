"""Every conversion, whole: a file of each source into each target, held by test_conversions.

A text and its notes, ``recorded/SOURCE.txt``: what a test of one rule leaves out. Each source is
its writer's form -- the whisper tools', a script's -- of one talk: two speakers where it holds any,
a character of markup, words of a time where it times them, and what it holds beside: a place, a
line break, a comment.
A deliberate change re-records them -- ``python -m subverter_support``, from this folder's parent
-- its diff read as the change, against the row of docs/decisions.md that states it.
"""

import json
from pathlib import Path
from typing import Final

import subverter

__all__ = ["FILES", "TEXTS", "converted"]

TEXTS: Final = Path(__file__).parent.parent / "recorded"
_HIGHLIGHTED: Final = "".join(
    f"{n}\n00:00:0{start} --> 00:00:0{end}\n{text}\n\n"
    for n, (start, end, text) in enumerate(
        (
            ("1,000", "1,400", "[Ann]: <u>Salt</u> & pepper"),
            ("1,400", "1,500", "[Ann]: Salt & pepper"),
            ("1,500", "2,000", "[Ann]: Salt <u>&</u> pepper"),
            ("2,000", "2,500", "[Ann]: Salt & <u>pepper</u>"),
            ("3,000", "3,500", "[Bob]: <u>x<3</u>"),
            ("3,500", "4,000", "[Bob]: x<3"),
        ),
        1,
    )
)


def _json(document: object) -> str:
    return json.dumps(document, ensure_ascii=False)


def _token(start: int, end: int, text: str) -> dict[str, object]:
    return {"text": text, "offsets": {"from": start, "to": end}, "t_dtw": -1}


# a source: its reader's format, its file
FILES: Final[dict[str, tuple[str, str]]] = {
    "srt": (
        "srt",
        '1\n00:00:01,005 --> 00:00:02,500\n<i>Salt</i> & <font color="#ff8000">pepper</font>\n\n'
        + "2\n00:00:03,000 --> 00:00:04,000  X1:10 X2:20 Y1:1 Y2:2\n{\\an8}1 < 2\n{note}\n",
    ),
    "srt-highlighted": ("srt", _HIGHLIGHTED),
    "vtt": (
        "vtt",
        (
            "WEBVTT - Dinner\n\nSTYLE\n::cue(.hot) { color: #ff8000 }\n\nNOTE\nto check\n\n"
            "one\n00:01.005 --> 00:02.500 line:0\n<v Ann><i>Salt</i> &amp; <c.hot>pepper</c></v>\n\n"
            "00:03.000 --> 00:04.000\n<v Ann>1 &lt; 2</v>\n<v Bob>{note}</v>\n"
        ),
    ),
    "vtt-timed": (
        "vtt",
        (
            "WEBVTT\n\n00:01.000 --> 00:02.500 line:0\nSalt <00:01.500>&amp; <00:01.700>pepper\n\n"
            "00:03.000 --> 00:04.000\n<00:03.200>x&lt;3<00:03.800>\n"
        ),
    ),
    "ass": (
        "ass",
        (
            "[Script Info]\nTitle: Dinner\nScriptType: v4.00+\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, Bold, Italic, Alignment\n"
            "Style: Default,Arial,60,&H00FFFFFF,0,0,2\nStyle: Sign,Georgia,90,&H000080FF,-1,0,8\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Comment: 0,0:00:00.00,0:00:01.00,Default,Ann,0,0,0,,to check\n"
            "Dialogue: 0,0:00:01.01,0:00:02.50,Default,Ann,0,0,0,,{\\i1}Salt{\\i0} & {\\c&H0080FF&}pepper\n"
            "Dialogue: 1,0:00:03.00,0:00:04.00,Sign,Bob,0,0,0,,{\\fad(200,0)}1 < 2\\N\\{note\\}\n"
        ),
    ),
    "ass-sung": (
        "ass",
        (
            "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\\k50}Salt {\\k20}& {\\kf80}pep{\\k0}per\n"
            "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,x<3\n"
        ),
    ),
    "ssa": (
        "ssa",
        (
            "[Script Info]\nTitle: Dinner\nScriptType: v4.00\n\n[V4 Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, Bold, Italic, Alignment\n"
            "Style: Default,Arial,60,16777215,0,0,2\nStyle: Sign,Georgia,90,33023,-1,0,6\n\n[Events]\n"
            "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: Marked=0,0:00:01.01,0:00:02.50,Default,Ann,0,0,0,,Salt & {\\b1}pepper\n"
            "Dialogue: Marked=0,0:00:03.00,0:00:04.00,Sign,Bob,0,0,0,,1 < 2\\N\\{note\\}\n"
        ),
    ),
    "lrc": (
        "lrc",
        "[ti:Dinner]\n[by:whisper.cpp]\n[00:01.01](speaker 0) Salt & pepper\n[00:02.50]\n"
        + "[00:03.00][00:05.00]x<3\n[00:04.00]\n",
    ),
    "lrc-enhanced": (
        "lrc",
        "[00:01.00]<00:01.00>Salt <00:01.50>& <00:01.70>pepper<00:02.20>\n[00:02.50]\n"
        + "[00:03.00]<00:03.20>x<3\n[00:04.00]\n",
    ),
    "csv": (
        "csv",
        'start,end,speaker,text\n1005,2500,0," Salt & ""pepper"""\n'
        + '3000,4000,1," 1 < 2, {note}"\n',
    ),
    "tsv": ("tsv", "start\tend\ttext\n1005\t2500\tSalt & pepper\n3000\t4000\t1 < 2\n{note}\n"),
    "whisper-cli": (
        "json",
        _json(
            {
                "model": {"type": "base"},
                "result": {"language": "en"},
                "transcription": [
                    {
                        "offsets": {"from": 1005, "to": 2500},
                        "text": " Salt & pepper",
                        "speaker": "0",
                    },
                    {"offsets": {"from": 3000, "to": 4000}, "text": " x<3", "speaker": "1"},
                ],
            }
        ),
    ),
    "whisper-cli-full": (
        "json",
        _json(
            {
                "model": {"type": "base"},
                "result": {"language": "en"},
                "transcription": [
                    {
                        "offsets": {"from": 1000, "to": 2500},
                        "text": " Salt & pepper",
                        "tokens": [
                            _token(1000, 1000, "[_BEG_]"),
                            _token(1000, 1500, " Salt"),
                            _token(1500, 1700, " &"),
                            _token(1700, 1900, " pe"),
                            _token(1900, 2200, "pper"),
                        ],
                    },
                    {
                        "offsets": {"from": 3000, "to": 4000},
                        "text": " x<3",
                        "tokens": [_token(3200, 4000, " x<3")],
                    },
                ],
            }
        ),
    ),
    "openai": (
        "json",
        _json(
            {
                "text": " Salt & pepper x<3",
                "segments": [
                    {
                        "id": 0,
                        "start": 1.0,
                        "end": 2.5,
                        "text": " Salt & pepper",
                        "words": [
                            {"word": " Salt", "start": 1.0, "end": 1.5, "probability": 0.9},
                            {"word": " &", "start": 1.5, "end": 1.7, "probability": 0.9},
                            {"word": " pepper", "start": 1.7, "end": 2.2, "probability": 0.9},
                        ],
                    },
                    {
                        "id": 1,
                        "start": 3.0,
                        "end": 4.0,
                        "text": " x<3",
                        "words": [{"word": " x<3", "start": 3.2, "end": 4.0, "probability": 0.9}],
                    },
                ],
                "language": "en",
            }
        ),
    ),
    "whisperx": (
        "json",
        _json(
            {
                "segments": [
                    {
                        "start": 1.0,
                        "end": 2.5,
                        "text": " Salt & pepper",
                        "words": [
                            {"word": "Salt", "start": 1.0, "end": 1.5, "score": 0.9},
                            {"word": "&"},  # no time aligned
                            {"word": "pepper", "start": 1.7, "end": 2.2, "score": 0.9},
                        ],
                        "speaker": "SPEAKER_00",
                    },
                    {
                        "start": 3.0,
                        "end": 4.0,
                        "text": "x<3",
                        "words": [{"word": "x<3", "start": 3.2, "end": 4.0, "score": 0.9}],
                        "speaker": "SPEAKER_01",
                    },
                ],
                "language": "en",
            }
        ),
    ),
    "whisper-filter": (
        "json",
        '{"start":1005,"end":2500,"text":"Salt & "pepper""}\n{"start":3000,"end":4000,"text":"x<3"}\n',
    ),
}


def converted(source: str) -> str:
    """``FILES``' ``source`` into every target by chunk and by word: each its text and notes.

    One as another's before is named as it.
    """
    fmt, data = FILES[source]
    reading = subverter.read(fmt, data.encode(), f"{source}.{fmt}")
    found = [f"=== read\n{_noted(reading.notes)}"]
    first: dict[str, str] = {}
    for target in subverter.WRITTEN:
        for by in ("chunk", "word"):
            head = f"{target}, by {by}"
            try:
                text, notes = subverter.write(target, reading, by)
            except subverter.Error as error:
                said = f"refused: {error}\n"
            else:
                whole = text + _noted(notes)
                before = first.setdefault(whole, head)
                said = whole if before == head else f"as {before}\n"
            found.append(f"=== {head}\n{said}")
    return "".join(found)


def _noted(notes: tuple[str, ...]) -> str:
    return "".join(f"note: {note}\n" for note in notes)
