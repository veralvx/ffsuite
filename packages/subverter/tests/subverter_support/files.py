r"""Files of every source, at random: texts of what a reader's grammar turns on, times that cross.

The pieces are tags whole and cut, escapes, braces, references, arrows, speakers' forms and word
marks, so what a writer must keep from a reader is met.
"""

import csv
import io
import json
from collections.abc import Callable
from typing import Final

from hypothesis import strategies as st

__all__ = ["SOURCES", "files"]

# a source: its reader's format; `json`'s are five writers'
SOURCES: Final = {
    "srt": "srt",
    "vtt": "vtt",
    "ass": "ass",
    "ssa": "ssa",
    "lrc": "lrc",
    "csv": "csv",
    "tsv": "tsv",
    "whisper-cli": "json",
    "whisper-cli-full": "json",
    "openai": "json",
    "whisperx": "json",
    "whisper-filter": "json",
}

_COMMON: Final = (
    *("a", "Bo", "<", ">", "{", "}", "\\", "&", "&amp;", "&lt;", "N", "n", "h", "-->"),
    *("/", "1", "[", "]", ":", "'", ",", "--", "!"),
)
_TAGS: Final = (
    *("<b>", "</b>", "<i>", "</i>", "<u>", "</u>", "<c>"),
    *(" ", " ", "\n", "\t", "\r", "\u00a0", "\u3000", "\u2028", "\u200e", "\u00e9", "\u65e5", '"'),
    *("00:00:01,000 --> 00:00:02,000", "(speaker 0)", "[Bob]: ", "&#10;"),
    *("<00:01.50>", "[00:09.00]", "{\\k10}"),
)
_OWN: Final = {
    "srt": (
        *("<s>", "</s>", '<font color="#00ff80" size=24>', "<font face='x y'>", "</font>"),
        *('<font face="A B">', "<font size=8>", "<br>", "< b>"),
        *("{\\an8}", "{\\an1}", "{\\i1}", "\\N", "\\h", "{Y:i}"),
    ),
    "vtt": (
        *("<c.red>", "<c.big>", "</c>", "<v Al &amp; Bo>", "<v Cy>", "</v>", "</>", "</c >", "<x>"),
        *("<ruby>", "<rt>", "</ruby>", "&gt;", "&nbsp;", "&#x41;"),
        *("<00:00.500>", "<00:00:01.200>", "<00:00:01.300>", "<00:00:02.100>"),
    ),
    "ass": (
        *("{\\b1}", "{\\b0}", "{\\i1\\u1}", "{\\s1}", "{\\r}", "{\\rSign}", "{\\an5}", "{\\a5}"),
        *("{\\fs30}", "{\\fs75\\fnA B}", "{\\c&H80FF&}", "{\\c}", "{\\q2}", "{x}"),
        *("\\N", "\\n", "\\h", "\\{", "\\}", "{\\k20}", "{\\kf5}", "{\\kt5}"),
    ),
}
_SETTINGS: Final = ("", " line:0", " line:50% align:left", " align:end size:50%")
_CUES: Final = {
    "srt": ("{n}\n00:00:0{n},000 --> 00:00:0{n},500\n{text}\n\n", ""),
    "vtt": (
        "x{n}\n00:00:0{n}.000 --> 00:00:0{n}.500{settings}\n{text}\n\n",
        "WEBVTT - T\n\nSTYLE\n::cue(.big) { font-size: 150%; color: lime; font-family: A B }\n\n",
    ),
    "ass": (
        "Dialogue: 0,0:00:0{n}.00,0:00:0{n}.50,Main,Al,0,0,0,,{text}\n",
        (
            "[Script Info]\nTitle: T\n[V4+ Styles]\n"
            "Style: Main,Arial,60,&H00FFFFFF,0,0,0,0,0,0,0,100,100,0,0,1,2,2,2,9,9,9,1\n"
            "Style: Sign,A B,90,&H8000FFFF,0,0,0,-1,1,1,1,100,100,0,0,1,2,2,8,9,9,9,1\n[Events]\n"
        ),
    ),
}
# an SSA's alignments: Main at the top left (5), Sign at the bottom right (3)
_SSA: Final = (
    "[Script Info]\nScriptType: v4.00\nTitle: T\n\n[V4 Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, Bold, Italic, Alignment\n"
    "Style: Main,Arial,60,16777215,0,0,5\nStyle: Sign,A B,90,65535,-1,0,3\n\n[Events]\n"
    "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
)
_WORDS: Final = ("a", "ab", "Bo", "a.b", "\u00e9", "\u65e5", "<b>", "{x}", "--")
_SPEAKERS: Final = ("", " ", "0", "Al", "A,B", "S\tT", "<b>", "{\\b1}", "[x]:")
_LANGUAGES: Final = ("en", "ja", "th", None)
_NEAR: Final = (
    0,
    5,
    10,
    995,
    999,
    1000,
    1005,
    1500,
    3000,
)  # ms: a hundredth's and a second's edges

_times = st.tuples(st.sampled_from(_NEAR), st.sampled_from((-5, 0, 1, 4, 5, 500, 1500))).map(
    lambda at: (at[0], at[0] + at[1])
)


def _texts(source: str = "", *, breaks: bool = True) -> st.SearchStrategy[str]:
    own = _OWN.get(source, ())
    pieces = [p for p in (*_COMMON, *_TAGS, *own) if breaks or not {"\n", "\r"} & set(p)]
    return st.lists(st.sampled_from(pieces), max_size=9).map("".join)


@st.composite
def _cued(draw: st.DrawFn, source: str) -> str:
    """Three cues at most, its texts of one line each where its format's events are lines."""
    cue, header = _CUES["ass" if source == "ssa" else source]
    own = _texts("ass", breaks=False) if source in {"ass", "ssa"} else _texts(source)
    texts = draw(st.lists(own, max_size=3))
    return (_SSA if source == "ssa" else header) + "".join(
        cue.replace("{n}", str(n))
        .replace("{settings}", draw(st.sampled_from(_SETTINGS)))
        .replace("{text}", text)
        for n, text in enumerate(texts, 1)
    )


@st.composite
def _lrc(draw: st.DrawFn) -> str:
    """Lines of a stamp or more, some of timed words, under tags or none."""
    stamps = st.integers(0, 599).map(lambda at: f"[00:0{at // 100}.{at % 100:02d}]")
    sung = ("", "", "<00:01.10>a <00:03.00>b", "<00:02.00>b", "<00:01.10>[<00:01.20>")
    line = st.tuples(
        st.lists(stamps, min_size=1, max_size=2).map("".join),
        _texts(breaks=False),
        st.sampled_from(sung),
    ).map("".join)
    tags = draw(st.sampled_from(("", "[ti:T <b>]\n", "[ar:x]\n[offset:+100]\n", "[offset:-100]\n")))
    return tags + "".join(f"{one}\n" for one in draw(st.lists(line, max_size=3)))


@st.composite
def _table(draw: st.DrawFn, source: str) -> str:
    """whisper-cli's CSV, diarized or not; OpenAI whisper's TSV."""
    is_said = source == "csv" and draw(st.booleans())
    rows = draw(st.lists(st.tuples(_times, st.sampled_from(_SPEAKERS), _texts()), max_size=3))
    out = io.StringIO()
    if source == "tsv":
        for (start, end), _, text in rows:
            _ = out.write(f"{start}\t{end}\t{' '.join(text.split())}\n")
        return f"start\tend\ttext\n{out.getvalue()}"
    table = csv.writer(out, lineterminator="\n")
    table.writerow(["start", "end", *(["speaker"] if is_said else []), "text"])
    for times, speaker, text in rows:
        table.writerow([*times, *([speaker] if is_said else []), text])
    return out.getvalue()


type _Sentence = tuple[tuple[int, int], str, str, list[tuple[int, int, str]]]


@st.composite
def _sentence(draw: st.DrawFn) -> _Sentence:
    """A sentence's times, its speaker, its text -- its words' or another's -- and its words."""
    start, end = times = draw(_times)
    at, words = start, list[tuple[int, int, str]]()
    for word in draw(st.lists(st.sampled_from(_WORDS), min_size=1, max_size=3)):
        until = at + draw(st.integers(0, max(end - start, 1)))
        words.append((at, until, word))
        at = until + draw(st.sampled_from((0, 10)))
    spoken = " ".join(word for *_, word in words)
    text = draw(st.one_of(st.just(spoken), st.just(f" {spoken}"), _texts()))
    return times, draw(st.sampled_from(_SPEAKERS)), text, words


def _whisper_cli(draw: st.DrawFn, sentences: list[_Sentence], *, full: bool) -> str:
    entries = [
        {
            "offsets": {"from": start, "to": end},
            "text": text,
            **({"speaker": speaker} if speaker else {}),
            **(
                {
                    "tokens": [
                        {"text": f" {word}", "offsets": {"from": a, "to": z}, "t_dtw": -1}
                        for a, z, word in words
                    ]
                }
                if full
                else {}
            ),
        }
        for (start, end), speaker, text, words in sentences
    ]
    head = {"model": {"type": "base"}, "result": {"language": draw(st.sampled_from(_LANGUAGES))}}
    return json.dumps({**head, "transcription": entries})


def _segmented(draw: st.DrawFn, sentences: list[_Sentence], *, said: bool) -> str:
    """OpenAI whisper's or, ``said``, WhisperX's: its speakers, and words it left untimed."""
    segments = [
        {
            "start": start / 1000,
            "end": end / 1000,
            "text": text,
            **({"speaker": speaker} if said and speaker else {}),
            "words": [
                {"word": word}
                if said and draw(st.integers(0, 4)) == 0
                else {"word": word, "start": a / 1000, "end": z / 1000}
                for a, z, word in words
            ],
        }
        for (start, end), speaker, text, words in sentences
    ]
    whole = {} if said else {"text": "".join(text for *_, text, _ in sentences)}
    return json.dumps(
        {**whole, "segments": segments, "language": draw(st.sampled_from(_LANGUAGES))}
    )


@st.composite
def _json(draw: st.DrawFn, source: str) -> str:
    sentences = draw(st.lists(_sentence(), min_size=source == "whisper-filter", max_size=3))
    match source:
        case "whisper-filter":  # a line each, its text as it is
            lines = [
                f'{{"start":{start},"end":{end},"text":"{" ".join(text.split())}"}}\n'
                for (start, end), _, text, _ in sentences
            ]
            return "".join(lines)
        case "openai" | "whisperx":
            return _segmented(draw, sentences, said=source == "whisperx")
        case _:
            return _whisper_cli(draw, sentences, full=source == "whisper-cli-full")


_FILES: Final[dict[str, Callable[[str], st.SearchStrategy[str]]]] = {
    **dict.fromkeys(("srt", "vtt", "ass", "ssa"), _cued),
    "lrc": lambda _source: _lrc(),
    **dict.fromkeys(("csv", "tsv"), _table),
}


def files(source: str) -> st.SearchStrategy[str]:
    """Files of ``source`` (``SOURCES``)."""
    return _FILES.get(source, _json)(source)
