r"""What is written reads back: into its own format whole; into another's, the form it was drawn by.

The texts are what a reader's grammar turns on, at random -- tags whole and cut, escapes, braces,
references, arrows -- so what a writer must keep from a reader is met.
"""

from dataclasses import replace
from itertools import product

import pytest
import subverter
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from subverter import Cue, Markup, Reading
from subverter.styled import Look, Run, Styled, styler
from subverter.styled.form import PLAIN, tidy

_WJ = "\u2060"
_COMMON = (
    "a",
    "Bo",
    " ",
    "\n",
    "<",
    ">",
    "{",
    "}",
    "\\",
    "&",
    "&amp;",
    "&lt;",
    "N",
    "n",
    "h",
    "-->",
)
_TAGS = (
    "<b>",
    "</b>",
    "<i>",
    "</i>",
    "<u>",
    "</u>",
    "<c>",
    "/",
    "\u00e9",
    "1",
    "00:00:01,000 --> 00:00:02,000",
)
_SUBRIP = (
    *("<s>", "</s>", '<font color="#00ff80" size=24>', "<font face='x y'>", '<font face="A B">'),
    *(
        "<font size=8>",
        "</font>",
        "{\\an8}",
        "{\\an1}",
        "{\\i1}",
        "\\N",
        "\\h",
        "<br>",
        "{Y:i}",
        "< b>",
    ),
)
_ASS = (
    *(
        "{\\b1}",
        "{\\b0}",
        "{\\i1\\u1}",
        "{\\s1}",
        "{\\r}",
        "{\\rSign}",
        "{\\an5}",
        "{\\a5}",
        "{\\fs30}",
    ),
    *(
        "{\\fs75\\fnA B}",
        "{\\c&H80FF&}",
        "{\\c}",
        "{\\q2}",
        "\\N",
        "\\n",
        "\\h",
        "\\{",
        "\\}",
        "{x}",
    ),
)
_WEBVTT = (
    *("<c.red>", "<c.big>", "</c>", "<v Al &amp; Bo>", "</v>", "<ruby>", "<rt>", "</ruby>", "<x>"),
    *("<00:00.500>", "&gt;", "&nbsp;", "&#x41;", "</>", "</c >"),
)
_FILES = {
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
_SETTINGS = ("", " line:0", " line:50% align:left", " align:end size:50%")


@st.composite
def _file(draw: st.DrawFn, fmt: str) -> str:
    """A file of three cues, its texts of one line each where its format's events are lines."""
    own = {"srt": _SUBRIP, "vtt": _WEBVTT, "ass": _ASS}[fmt]
    pieces = [piece for piece in (*_COMMON, *_TAGS, *own) if fmt != "ass" or piece != "\n"]
    cue, header = _FILES[fmt]
    texts = draw(st.lists(st.lists(st.sampled_from(pieces), max_size=9).map("".join), max_size=3))
    return header + "".join(
        cue.replace("{n}", str(n))
        .replace("{settings}", draw(st.sampled_from(_SETTINGS)))
        .replace("{text}", text)
        for n, text in enumerate(texts, 1)
    )


def _read(fmt: str, text: str) -> Reading:
    return subverter.read(fmt, text.encode(), f"a.{fmt}")


def _drawn(reading: Reading, *, said: bool = True) -> Reading:
    """``reading`` but its cues a writer leaves out, noted: ended before they begin.

    And, not ``said``, but its speakers, which a format may hold as texts alone.
    """
    cues = [cue for cue in reading.cues if cue.start is not None and cue.end is not None]
    cues = [cue for cue in cues if (cue.start or 0) <= (cue.end or 0)]
    return replace(reading, cues=tuple(cue if said else replace(cue, speaker="") for cue in cues))


def _voices(reading: Reading) -> list[set[str]]:
    """Each cue's speakers."""
    return [{run.look.voice for run in form.runs} for _, _, form in _forms(reading)]


@settings(max_examples=150)
@pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
@given(st.data())
def test_a_file_written_in_its_own_format_reads_the_same(fmt: str, data: st.DataObject) -> None:
    read = _drawn(_read(fmt, data.draw(_file(fmt))))
    if fmt == "srt":  # a cue of no text is none in a SubRip, noted
        read = replace(read, cues=tuple(cue for cue in read.cues if cue.text.strip()))
    again = _read(fmt, subverter.write(fmt, read).text)
    # a cue left out may leave each one with a word underlined: whisper's highlighting to a reader
    _ = assume(again.has_words == read.has_words)
    assert replace(again, notes=()) == replace(read, notes=())


def _forms(reading: Reading) -> list[tuple[int | None, int | None, Styled]]:
    """Each cue of a text: its times, its runs without a joiner, its place."""
    styled = styler(reading)
    found = [(cue.start, cue.end, styled(cue)) for cue in reading.cues]
    return [
        (
            start,
            end,
            Styled(tidy(Run(run.text.replace(_WJ, ""), run.look) for run in form.runs), form.place),
        )
        for start, end, form in found
        if form.runs
    ]


@settings(max_examples=150)
@pytest.mark.parametrize("target", ["srt", "vtt", "ass"])
@pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
@given(st.data())
def test_a_file_written_in_another_format_is_drawn_the_same(
    fmt: str, target: str, data: st.DataObject
) -> None:
    read = _drawn(_read(fmt, data.draw(_file(fmt))), said=target != "srt")
    if target == "srt":  # a speaker is a text there
        _ = assume(all(voices == {""} for voices in _voices(read)))
    elif target == "ass":  # and there one a cue
        _ = assume(all(len(voices) == 1 for voices in _voices(read)))
    again = _read(target, subverter.write(target, read).text)
    # a word underlined in every cue: whisper's highlighting to a reader
    _ = assume(again.has_words == read.has_words)
    assert _forms(again) == _forms(read)


@settings(max_examples=60)
@pytest.mark.parametrize("target", ["csv", "tsv", "txt", "json", "whisperx"])
@pytest.mark.parametrize("fmt", ["srt", "vtt", "ass"])
@given(st.data())
def test_a_plain_format_holds_each_cues_characters(
    fmt: str, target: str, data: st.DataObject
) -> None:
    read = _drawn(_read(fmt, data.draw(_file(fmt))), said=False)
    styled = styler(read)
    forms = [(cue.start, cue.end, styled(cue).runs) for cue in read.cues]
    _ = assume(all(run.look.voice == "" for *_, runs in forms for run in runs))
    said = [(a, z, "".join(run.text for run in runs)) for a, z, runs in forms]
    text = subverter.write(target, read).text
    if target in {"tsv", "txt"}:
        said = [(a, z, line.replace("\n", " ")) for a, z, line in said]
    if target == "txt":
        assert text.split("\n") == [*(line for *_, line in said), ""]
    else:
        cues = _read(target if target in {"csv", "tsv"} else "json", text).cues
        assert [(cue.start, cue.end, cue.text) for cue in cues] == said


@pytest.mark.parametrize("target", ["srt", "vtt", "ass"])
def test_every_short_text_of_a_readers_characters_is_read_as_written(target: str) -> None:
    pieces = ("{", "}", "\\", "<", ">", "b", "N", "Y:", "&lt;")
    texts = ["".join(parts) for n in range(1, 5) for parts in product(pieces, repeat=n)]
    cues = tuple(Cue(0, 1000, text) for text in texts)
    for look, tag in ((PLAIN, ""), (Look(bold=True), "<b>")):  # alone, and tags after it
        source = (
            Reading("", has_words=False, cues=cues, markup=Markup.PLAIN)
            if look == PLAIN
            else replace(
                _read("vtt", "WEBVTT\n"),
                cues=tuple(
                    Cue(0, 1000, tag + text.replace("&", "&amp;").replace("<", "&lt;"))
                    for text in texts
                ),
            )
        )
        read = _read(target, subverter.write(target, source).text)
        styled = styler(read)
        said = [
            tidy(Run(r.text.replace(_WJ, ""), r.look) for r in styled(c).runs) for c in read.cues
        ]
        assert said == [(Run(text, look),) for text in texts]
