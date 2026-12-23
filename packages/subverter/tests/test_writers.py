r"""The writers: each format's text, whole, and the notes of what it leaves out."""

import json
import re
from dataclasses import replace
from typing import cast

import pytest
import subverter
from subverter import By, Comment, Cue, Event, Markup, Reading, Timing, Written

_WJ = "\u2060"
_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3.75,0,2,38,38,38,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _reading(*texts: str, markup: Markup = Markup.PLAIN) -> Reading:
    """A reading of ``texts``, a second each."""
    cues = tuple(Cue(k * 1000, k * 1000 + 1000, text) for k, text in enumerate(texts))
    return Reading("test", has_words=False, cues=cues, markup=markup)


def _one(fmt: str, text: str, markup: Markup = Markup.ASS) -> str:
    """The one text ``fmt`` holds for ``text``."""
    written = subverter.write(fmt, _reading(text, markup=markup)).text
    if fmt == "ass":
        return written.removesuffix("\n").rpartition(",Default,,0,0,0,,")[2]
    return written.removesuffix("\n").partition(" --> ")[2].partition("\n")[2]


def test_a_format_without_a_writer_is_refused() -> None:
    message = "unsupported subtitle format to write 'ssa' (srt, vtt, ass, lrc, csv, tsv, txt, json, json-full, whisperx)"
    with pytest.raises(subverter.Error, match=f"^{re.escape(message)}$"):
        _ = subverter.write("ssa", _reading("a"))


@pytest.mark.parametrize(
    ("fmt", "text"),
    [
        ("srt", "1\n00:00:00,000 --> 00:00:01,000\na\nb\n\n2\n00:00:01,000 --> 00:00:02,000\nc\n"),
        (
            "vtt",
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\na\nb\n\n00:00:01.000 --> 00:00:02.000\nc\n",
        ),
        (
            "ass",
            (
                f"{_HEADER}Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,a\\Nb\n"
                "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,c\n"
            ),
        ),
        ("csv", 'start,end,text\n0,1000,"a\nb"\n1000,2000,"c"\n'),
        ("tsv", "start\tend\ttext\n0\t1000\ta b\n1000\t2000\tc\n"),
        ("txt", "a b\nc\n"),
    ],
)
def test_a_format_is_written_whole(fmt: str, text: str) -> None:
    assert subverter.write(fmt, _reading("a\nb", "c")).text == text


@pytest.mark.parametrize(
    ("fmt", "text"),
    [
        ("srt", ""),
        ("vtt", "WEBVTT\n"),
        ("ass", _HEADER),
        ("csv", "start,end,text\n"),
        ("tsv", "start\tend\ttext\n"),
        ("txt", ""),
    ],
)
def test_a_reading_of_no_cue_is_an_empty_file_of_its_format(fmt: str, text: str) -> None:
    assert subverter.write(fmt, _reading()) == Written(text, ())


# --- times

_TIMES = Reading(
    "test",
    has_words=False,
    cues=(
        Cue(None, 1000, "none"),
        Cue(0, None, "none"),
        Cue(2000, 1999, "back"),
        Cue(-5, -1, "before"),
        Cue(-5, 1000, "clamped"),
        Cue(3_600_000, 3_600_000, "still"),
        Cue(363_540_005, 363_540_014, "long"),
        Cue(5, 9, "early"),
    ),
    markup=Markup.PLAIN,
)


@pytest.mark.parametrize(
    ("fmt", "times"),
    [
        (
            "srt",
            [
                "00:00:00,000 --> 00:00:01,000",
                "01:00:00,000 --> 01:00:00,000",
                "100:59:00,005 --> 100:59:00,014",
                "00:00:00,005 --> 00:00:00,009",
            ],
        ),
        # each to the nearest hundredth, a half up
        (
            "ass",
            [
                "0:00:00.00,0:00:01.00",
                "1:00:00.00,1:00:00.00",
                "100:59:00.01,100:59:00.01",
                "0:00:00.01,0:00:00.01",
            ],
        ),
        ("csv", ["0,1000", "3600000,3600000", "363540005,363540014", "5,9"]),
    ],
)
def test_a_cue_is_kept_in_its_place_but_one_of_no_time(fmt: str, times: list[str]) -> None:
    text, notes = subverter.write(fmt, _TIMES)
    pattern = (
        r"[\d:,]+ --> [\d:,]+"
        if fmt == "srt"
        else r"\d+:[\d:.]+,\d+:[\d:.]+"
        if fmt == "ass"
        else r"^\d+,\d+"
    )
    assert re.findall(pattern, text, re.MULTILINE) == times
    assert notes == (
        "2 cues left out: no time read for their start or end: the first, none",
        "2 cues left out: ending before they begin, or by 0: the first, back",
        "1 cues begun before 0 written from 0: the first, clamped",
    )


@pytest.mark.parametrize("fmt", ["srt", "vtt", "csv", "lrc"])
def test_a_cue_over_by_0_is_none_one_begun_at_0_is(fmt: str) -> None:
    cues = (Cue(-1, 0, "over"), Cue(0, 0, "still"))
    reading = Reading("t", has_words=False, cues=cues, markup=Markup.PLAIN)
    text, notes = subverter.write(fmt, reading)
    assert ("over" in text, "still" in text) == (False, True)
    assert notes[0] == "1 cues left out: ending before they begin, or by 0: the first, over"


def test_a_format_of_no_times_keeps_every_cue() -> None:
    text, notes = subverter.write("txt", _TIMES)
    assert text == "none\nnone\nback\nbefore\nclamped\nstill\nlong\nearly\n"
    assert notes == ("times left out, plain text holding none",)


# --- the looks


_LOOKS = r"{\b1}a{\i1}b{\u1\s1}c{\r\c&H0080FF&}d{\fs27}e{\fnA B}f"  # libass's default size: 18


@pytest.mark.parametrize(
    ("fmt", "text"),
    [
        (
            "srt",
            (
                "<b>a</b><b><i>b</i></b><b><i><u><s>c</s></u></i></b>"
                '<font color="#ff8000">d</font><font color="#ff8000" size="24">e</font>'
                '<font color="#ff8000" face="A B" size="24">f</font>'
            ),
        ),
        (
            "vtt",
            (
                "<b>a</b><b><i>b</i></b><b><i><u><c.strike>c</c></u></i></b><c.cff8000>d</c>"
                "<c.cff8000.size150>e</c><c.cff8000.font1.size150>f</c>"
            ),
        ),
        ("ass", r"{\b1}a{\i1}b{\u1\s1}c{\b0\i0\u0\s0\c&H0080FF&}d{\fs90}e{\fnA B}f"),
        ("tsv", "abcdef"),
    ],
)
def test_a_look_is_each_formats_tags(fmt: str, text: str) -> None:
    if fmt == "tsv":
        assert subverter.write(fmt, _reading(_LOOKS, markup=Markup.ASS)) == Written(
            f"start\tend\ttext\n0\t1000\t{text}\n",
            (
                "1 texts' bold, colours, fonts or the like left out, TSV holding none: the first, abcdef",
            ),
        )
    else:
        read = subverter.read(
            "ass",
            f"[V4+ Styles]\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,,,,,,,{_LOOKS}".encode(),
            "a.ass",
        )
        assert _last(subverter.write(fmt, read).text if fmt != "ass" else _as_ass(read)) == text


def _as_ass(reading: Reading) -> str:
    """An ASS's by way of a WebVTT: into its own format its text is as written."""
    vtt = subverter.write("vtt", reading).text
    return subverter.write("ass", subverter.read("vtt", vtt.encode(), "a.vtt")).text


def _last(text: str) -> str:
    return text.removesuffix("\n").rpartition("\n")[2].rpartition(",,0,0,0,,")[2]


def test_a_webvtts_classes_are_ruled_once_each() -> None:
    a = "<font color=red face='x;,y' size=18>a</font><s>b</s>"
    read = _reading(
        a, '<font color=red face="Y">c</font><font face="Y" size=17>d', markup=Markup.SUBRIP
    )
    assert subverter.write("vtt", read).text == (
        "WEBVTT\n\nSTYLE\n"
        "::cue(.cff0000) { color: #ff0000 }\n"
        """::cue(.font1) { font-family: "'xy'" }\n"""
        "::cue(.size112-5) { font-size: 112.5% }\n"
        "::cue(.strike) { text-decoration: line-through }\n"
        '::cue(.font2) { font-family: "Y" }\n'
        "::cue(.size106-25) { font-size: 106.25% }\n\n"
        "00:00:00.000 --> 00:00:01.000\n"
        "<c.cff0000.font1.size112-5>a</c><c.strike>b</c>\n\n"
        "00:00:01.000 --> 00:00:02.000\n"
        "<c.cff0000.font2>c</c><c.font2.size106-25>d</c>\n"
    )


def test_an_ass_name_in_a_tag_ends_no_tag() -> None:
    vtt = 'WEBVTT\n\nSTYLE\n::cue { font-family: "A\\(b)c" }\n\n00:01.000 --> 00:02.000\nx\n'
    read = subverter.read("vtt", vtt.encode(), "a.vtt")
    assert _last(subverter.write("ass", read).text) == r"{\fnAbc}x"


def test_a_subrips_face_ends_no_quote() -> None:
    assert _one("srt", '{\\fnA"b}x') == '<font face="Ab">x</font>'


_PLACES = {
    1: "align:left",
    2: "",
    3: "align:right",
    4: "line:50% align:left",
    5: "line:50%",
    6: "line:50% align:right",
    7: "line:0 align:left",
    8: "line:0",
    9: "line:0 align:right",
}


@pytest.mark.parametrize(("place", "settings"), list(_PLACES.items()))
def test_a_place_is_each_formats_own(place: int, settings: str) -> None:
    read = _reading(f"{{\\an{place}}}a", markup=Markup.ASS)
    tag = "" if place == 2 else f"{{\\an{place}}}"
    assert _one("srt", read.cues[0].text) == f"{tag}a"
    vtt = subverter.write("vtt", read).text
    assert vtt.split("\n")[2] == f"00:00:00.000 --> 00:00:01.000 {settings}".rstrip()
    assert _last(_as_ass(read)) == f"{tag}a"
    assert subverter.write("csv", read).notes == (
        ("1 cues' places left out, CSV holding none: the first, a",) if tag else ()
    )


# --- what a reader would take for markup


@pytest.mark.parametrize(
    ("text", "srt"),
    [
        ("a < b > c", f"a <{_WJ} b > c"),  # `b`, past a space, a tag
        ("1 < 2", "1 < 2"),
        ("<x>", f"<{_WJ}x>"),
        (r"a\N\\n", f"a\\{_WJ}N\\\\{_WJ}n"),
        (r"C:\dir", r"C:\dir"),
        (r"\{\}", f"\\{_WJ}\\{{{_WJ}\\{_WJ}}}"),
        ("{a}{b", r"\{a}{b"),  # past the last "}", a character
        (r"{\an8}a", f"\\{{{_WJ}\\an8}}a"),
        ("{Y:i}a", f"\\{{{_WJ}Y:i}}a"),
        ("{{}", f"\\{{{_WJ}\\{{}}"),  # the second's own backslash no tag's after the first
        ("{x:i}a", r"\{x:i}a"),
        ("a\n00:00:01,000 --> 00:00:02,000", f"a\n{_WJ}00:00:01,000 --> 00:00:02,000"),
        ("-1 -->\na -->", f"{_WJ}-1 -->\na -->"),
        ("&amp;", "&amp;"),
    ],
)
def test_a_subrips_characters_are_none_of_a_readers(text: str, srt: str) -> None:
    assert _one("srt", text, Markup.PLAIN) == srt


def test_a_subrips_characters_before_a_tag_open_none() -> None:
    # a tag is a block to libass: a "{" before it would open one, a "\\" escape its "{"
    text = _one("srt", "<b>{</b>\\<i>a\\</i>", Markup.WEBVTT)
    assert text == f"<b>\\{{</b>\\{_WJ}<i>a\\{_WJ}</i>"


@pytest.mark.parametrize(
    ("text", "ass"),
    [
        (r"a\Nb\d{c}", f"a\\{_WJ}Nb\\d\\{{c\\}}"),
        ("a\\", "a\\"),
        ("<b>&amp;", "<b>&amp;"),
        (r"\{", f"\\{_WJ}\\{{"),
    ],
)
def test_an_asss_characters_are_none_of_libasss(text: str, ass: str) -> None:
    assert _one("ass", text, Markup.PLAIN) == ass
    assert _one("ass", "a\\<b>b\\</b>", Markup.WEBVTT) == f"a\\{_WJ}{{\\b1}}b\\"


def test_a_webvtts_characters_are_references() -> None:
    assert _one("vtt", "a & <b> --> c", Markup.PLAIN) == "a &amp; &lt;b&gt; --&gt; c"


# --- the speakers


_SAID = Reading(
    "test",
    has_words=False,
    cues=(
        Cue(0, 1000, "[A, B]: hi", lead="[A, B]: ", speaker="A, B"),
        Cue(1000, 2000, "yes", speaker="C &\n<D>"),
        Cue(2000, 3000, "no"),
    ),
    markup=Markup.PLAIN,
)


@pytest.mark.parametrize(
    ("fmt", "texts"),
    [
        ("srt", ["[A, B]: hi", f"[C & <{_WJ}D>]: yes", "no"]),
        ("vtt", ["<v A, B>hi</v>", "<v C &amp; &lt;D&gt;>yes</v>", "no"]),
        ("ass", ["Default,A; B,0,0,0,,hi", "Default,C & <D>,0,0,0,,yes", "Default,,0,0,0,,no"]),
        (
            "csv",
            [
                "start,end,speaker,text\n0",
                '0,1000,"A, B","hi"',
                '1000,2000,"C &\n<D>","yes"',
                '2000,3000,"","no"',
            ],
        ),
        ("txt", ["[A, B]: hi", "[C & <D>]: yes", "no"]),
        ("json", ['"speaker": "A, B"', '"speaker": "C &\\n<D>"']),
        ("whisperx", ['"speaker": "A, B"', '"speaker": "C &\\n<D>"']),
    ],
)
def test_a_speaker_is_a_formats_own_or_before_their_words(fmt: str, texts: list[str]) -> None:
    text, notes = subverter.write(fmt, _SAID)
    at = [text.find(said) for said in texts]
    assert -1 not in at
    assert at == sorted(at)
    assert text.count('"speaker"') == (2 if fmt in {"json", "whisperx"} else 0)
    assert "speaker" not in " ".join(notes)


def test_several_voices_in_a_cue_are_each_before_their_words() -> None:
    read = _reading("<v Al>a <b>b</b></v> <v Bo>c</v>\nd", markup=Markup.WEBVTT)
    assert subverter.write("srt", read).text.split("\n")[2:4] == ["[Al]: a <b>b</b> [Bo]: c", "d"]
    assert '"[Al]: a b [Bo]: c\nd"' in subverter.write("csv", read).text
    assert "speaker" not in subverter.write("csv", read).text
    ass = subverter.write("ass", read).text
    assert ass.endswith(",Default,,0,0,0,,[Al]: a {\\b1}b{\\b0} [Bo]: c\\Nd\n")


# --- its own format


def test_a_subrip_into_its_own_is_as_written_renumbered() -> None:
    srt = "7\n00:00:01,000 --> 00:00:02,000  X1:1 X2:2\n<x>{\\an8}a\\Nb\n\n9\n00:00:03,000 --> 00:00:04,000\n  \n"
    read = subverter.read("srt", srt.encode(), "a.srt")
    assert subverter.write("srt", read) == Written(
        "1\n00:00:01,000 --> 00:00:02,000  X1:1 X2:2\n<x>{\\an8}a\\Nb\n",
        ("1 cues left out: of no text, which SubRip ends",),
    )


def test_a_webvtt_into_its_own_is_as_written() -> None:
    vtt = (
        "WEBVTT - A title\nKind: captions\nLanguage: en\n\nSTYLE\n::cue { color: red }\n\n"
        "NOTE first\n\nREGION\nid:r\n\nx 1\n00:00:01.000 --> 00:00:02.000 region:r align:left\n"
        "<c.x>a &nbsp;\n<00:01.500>b\n\nNOTE\ntwo\nlines\n\nNOTE\n\n"
        "00:00:03.000 --> 00:00:04.000\nc\n\nNOTE last\n"
    )
    read = subverter.read("vtt", vtt.encode(), "a.vtt")
    # its blocks before its first NOTE: neither says which came first
    said = vtt.replace("NOTE first\n\nREGION\nid:r\n\n", "REGION\nid:r\n\nNOTE first\n\n")
    assert subverter.write("vtt", read) == Written(said, ())


def test_a_webvtts_blocks_without_a_header_line() -> None:
    vtt = "WEBVTT\n\nSTYLE\n::cue { color: red }\n\n00:00:01.000 --> 00:00:02.000\n\n"
    read = subverter.read("vtt", vtt.encode(), "a.vtt")
    assert subverter.write("vtt", read).text == vtt.removesuffix("\n")


_SCRIPT = (
    "[Script Info]\nTitle: T\nScriptType: v4.00+\n\n[V4+ Styles]\nStyle: S,Arial,20,&HFFFFFF\n\n[Events]\n"
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    "Comment: 1,0:00:00.50,0:00:01.00,S,,1,2,3,x,{\\i1}one\n"
    "Dialogue: 0,0:00:01.00,0:00:02.00,S,Bob,0,0,0,Banner;1,{\\pos(1,2)}a\\N&amp;\n"
    "Comment: 0,0:00:01.00,0:00:02.00,S,,0,0,0,,two\n"
)


def test_an_ass_into_its_own_is_as_written() -> None:
    read = subverter.read("ass", _SCRIPT.encode(), "a.ass")
    assert subverter.write("ass", read) == Written(_SCRIPT, ())


def test_an_ssa_into_an_ass_is_its_styles_by_libass() -> None:
    ssa = (
        "[Script Info]\nScriptType: v4.00 \nx: v4 styles\n[V4 Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding\n"
        "Style: S,Verdana,30,255,&H00FF00,0,65280,-1,0,1,2,3,6,4,5,6,128,0\n"
        "Style: T,Arial\nStyle: U,Arial,9,0,0,0,0,0,0,1,1,1,0,0,0,0,300\n; a remark \n"
        "[Events]\nDialogue: Marked=1,0:00:01.00,0:00:02.00,S,,0,0,0,,a\n"
    )
    read = subverter.read("ssa", ssa.encode(), "a.ssa")
    text, notes = subverter.write("ass", read)
    assert notes == ()
    names = _HEADER.split("\n")[9]
    assert text == (
        f"[Script Info]\nScriptType: v4.00+\nx: v4 styles\n[V4+ Styles]\n{names}\n"
        # its outline its back's, both of its alpha; its back half clear
        "Style: S,Verdana,30,&H800000FF,&H8000FF00,&H8000FF00,&H8000FF00,-1,0,0,0,100,100,0,0,1,2,3,8,4,5,6,0\n"
        # what its line does not say, none
        "Style: T,Arial,0,&H00000000,&H00000000,&H00000000,&H80000000,0,0,0,0,100,100,0,0,0,0,0,1,0,0,0,0\n"
        # an alpha past a byte its most; a place of none the bottom left
        "Style: U,Arial,9,&HFF000000,&HFF000000,&HFF000000,&H80000000,0,0,0,0,100,100,0,0,1,1,1,1,0,0,0,0\n"
        "; a remark \n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,S,,0,0,0,,a\n"
    )


# --- what stands beside the cues


def _beside(markup: Markup) -> Reading:
    return Reading(
        "test",
        has_words=True,
        cues=(
            Cue(1000, 2000, "a", identifier="x"),
            Cue(None, 0, "lost"),
            Cue(3000, 4000, "b"),
        ),
        words=(Timing("", 0, 1, "a"),),
        markup=markup,
        title="The\ntitle",
        language="en",
        model="tiny",
        header=("one", "two"),
        comments=(
            Comment(0, Cue(None, None, "to \\N --> {b}\n x")),
            Comment(1, Cue(None, None, "for the lost")),
            Comment(3, Cue(None, None, "")),
        ),
    )


_LOST = "1 cues left out: no time read for their start or end: the first, lost"


def test_a_webvtt_holds_a_title_and_comments() -> None:
    assert subverter.write("vtt", _beside(Markup.PLAIN)) == Written(
        "WEBVTT - The title\n\nNOTE\nto \\N --\u2060> {b}\n x\n\nx\n00:00:01.000 --> 00:00:02.000\na\n\n"
        + "NOTE for the lost\n\n00:00:03.000 --> 00:00:04.000\nb\n\nNOTE\n",
        (
            _LOST,
            "2 header lines or blocks not copied, another format's: the first, one",
            "language left out, WebVTT holding none: en",
            "model left out, WebVTT holding none: tiny",
            "1 word timings left out: written by chunk",
        ),
    )


def test_an_ass_holds_a_title_and_comments_at_the_next_events_start() -> None:
    header = _HEADER.replace("[Script Info]\n", "[Script Info]\nTitle: The title\n")
    comment = "Comment: 0,0:00:0{0}.00,0:00:0{0}.00,Default,,0,0,0,,{1}\n".format
    assert subverter.write("ass", _beside(Markup.LRC)) == Written(
        header
        + comment(1, f"to \\{_WJ}N --> \\{{b\\}}\\Nx")
        + "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,a\n"
        + comment(3, "for the lost")
        + "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,b\n"
        + comment(4, ""),
        (
            _LOST,
            "1 identifiers left out, ASS holding none: the first, x",
            "2 header lines or blocks not copied, another format's: the first, one",
            "language left out, ASS holding none: en",
            "model left out, ASS holding none: tiny",
            "1 word timings left out: written by chunk",
        ),
    )
    alone = Reading(
        "t",
        has_words=False,
        cues=(),
        markup=Markup.PLAIN,
        comments=(Comment(0, Cue(None, None, "c")),),
    )
    assert subverter.write("ass", alone).text == _HEADER + comment(0, "c")


def test_a_subrip_holds_neither() -> None:
    assert subverter.write("srt", _beside(Markup.PLAIN)).notes == (
        _LOST,
        "1 identifiers left out, SubRip holding none: the first, x",
        "2 header lines or blocks not copied, another format's: the first, one",
        "3 comments left out, SubRip holding none: the first, to \\N --> {b}\\n x",
        "title left out, SubRip holding none: The\\ntitle",
        "language left out, SubRip holding none: en",
        "model left out, SubRip holding none: tiny",
        "1 word timings left out: written by chunk",
    )


def test_an_asss_comment_is_a_webvtts_drawn() -> None:
    read = subverter.read("ass", _SCRIPT.replace("one", "o\\N\\{ne").encode(), "a.ass")
    text, notes = subverter.write("vtt", read)
    assert text == (
        "WEBVTT - T\n\nNOTE\no\n{ne\n\n00:00:01.000 --> 00:00:02.000 align:left\n<v Bob>a\n&amp;amp;</v>\n\nNOTE two\n"
    )
    assert notes == (
        "markup left out, WebVTT holding none (\\pos, effect): the first, a\\n&amp;",
        "4 header lines or blocks not copied, another format's: the first, [Script Info]",
        "2 comments' times and speakers left out, WebVTT holding none: the first, {\\i1}o\\N\\{ne",
    )


def test_what_a_format_does_not_hold_is_noted_by_its_count() -> None:
    read = _reading("a\nb", "<b>c", "<i>d\ne</i>", "{\\an8}f\ng", "<x>h", markup=Markup.SUBRIP)
    assert subverter.write("tsv", read).notes == (
        "3 line breaks written as spaces, TSV holding none: the first, a\\nb",
        "2 texts' bold, colours, fonts or the like left out, TSV holding none: the first, c",
        "1 cues' places left out, TSV holding none: the first, f\\ng",
    )
    assert subverter.write("ass", read).notes == ()


# --- whisper's JSON


def _whisper(*, language: str = "en") -> Reading:
    return Reading(
        "test",
        has_words=True,
        cues=(
            Cue(500, 1250, "S1: Hi there", "0", "S1: ", "S1"),
            Cue(2000, 3000, "é", "1"),
        ),
        words=(
            Timing("0", 500, 800, "Hi"),
            Timing("0", None, None, "there"),
            Timing("0", 800, 900, " "),
        ),
        markup=Markup.PLAIN,
        language=language,
        model="tiny",
    )


def _times(start: int, end: int) -> dict[str, object]:
    return {
        "timestamps": {"from": f"00:00:00,{start}", "to": f"00:00:0{end // 1000},{end % 1000:03d}"},
        "offsets": {"from": start, "to": end},
    }


def test_whisper_clis_json_is_its_own_structure() -> None:
    text, notes = subverter.write("json", _whisper())
    assert text.startswith('{\n\t"model": {\n\t\t"type": "tiny"\n')
    assert text.endswith("\n}\n")
    assert '"text": "é"' in text
    second = {
        "timestamps": {"from": "00:00:02,000", "to": "00:00:03,000"},
        "offsets": {"from": 2000, "to": 3000},
        "text": "é",
    }
    assert json.loads(text) == {
        "model": {"type": "tiny"},
        "result": {"language": "en"},
        "transcription": [{**_times(500, 1250), "text": "Hi there", "speaker": "S1"}, second],
    }
    assert notes == ("2 word timings left out: written by chunk",)
    text, notes = subverter.write("json-full", _whisper())
    tokens = [{"text": " Hi", **_times(500, 800), "t_dtw": -1}, {"text": " there", "t_dtw": -1}]
    assert json.loads(text)["transcription"] == [
        {**_times(500, 1250), "text": "Hi there", "tokens": tokens, "speaker": "S1"},
        {**second, "tokens": []},
    ]
    assert notes == ()


def test_a_token_of_a_script_of_no_spaces_has_none_before_it() -> None:
    text = subverter.write("json-full", _whisper(language="ja")).text
    root = cast("dict[str, list[dict[str, list[dict[str, str]]]]]", json.loads(text))
    tokens = root["transcription"][0]["tokens"]
    assert [token["text"] for token in tokens] == ["Hi", "there"]


def test_what_a_reading_does_not_say_is_left_out() -> None:
    assert json.loads(subverter.write("json", _reading()).text) == {
        "result": {"language": None},
        "transcription": [],
    }
    assert json.loads(subverter.write("whisperx", _reading("a")).text) == {
        "segments": [{"start": 0.0, "end": 1.0, "text": "a"}],
        "language": None,
    }


def test_whisperxs_json_is_its_own_structure() -> None:
    text, notes = subverter.write("whisperx", _whisper())
    assert json.loads(text) == {
        "segments": [
            {
                "start": 0.5,
                "end": 1.25,
                "text": "Hi there",
                "words": [{"word": "Hi", "start": 0.5, "end": 0.8}, {"word": "there"}],
                "speaker": "S1",
            },
            {"start": 2.0, "end": 3.0, "text": "é", "words": []},
        ],
        "word_segments": [{"word": "Hi", "start": 0.5, "end": 0.8}, {"word": "there"}],
        "language": "en",
    }
    assert notes == ("model left out, WhisperX JSON holding none: tiny",)


def test_a_full_json_without_words_is_refused() -> None:
    message = "no word timings to write as whisper-cli -ojf JSON: test times none"
    with pytest.raises(subverter.Error, match=f"^{re.escape(message)}$"):
        _ = subverter.write("json-full", _reading("a"))


def test_a_words_markup_is_off_its_text() -> None:
    read = Reading(
        "test",
        has_words=True,
        cues=(Cue(0, 1000, "<i>a</i>", "0"),),
        words=(Timing("0", 0, 1000, "<i>a</i>"), Timing("9", 0, 1, "b")),
        markup=Markup.SUBRIP,
    )
    assert json.loads(subverter.write("whisperx", read).text)["segments"][0]["words"] == [
        {"word": "a", "start": 0.0, "end": 1.0}
    ]


# --- the edges of each


def _from(fmt: str, text: str) -> Reading:
    return subverter.read(fmt, text.encode(), f"a.{fmt}")


def test_a_look_ended_is_the_styles_own() -> None:
    read = _reading("<font color=red size=24>a</font>b", markup=Markup.SUBRIP)
    assert _last(subverter.write("ass", read).text) == r"{\c&H0000FF&\fs90}a{\c\fs}b"


def test_a_webvtts_settings_are_not_a_subrips() -> None:
    read = _from("vtt", "WEBVTT\n\n00:01.000 --> 00:02.000 size:9%\na\n")
    assert subverter.write("srt", read).text == "1\n00:00:01,000 --> 00:00:02,000\na\n"


def test_every_brace_before_the_last_that_closes_is_escaped() -> None:
    assert _one("srt", "{a}{b}{", Markup.PLAIN) == r"\{a}\{b}{"


def test_a_cue_of_no_text_is_none_in_a_subrip() -> None:
    blank = "{\\an8}"
    assert subverter.write("srt", _reading(blank, "a", blank, markup=Markup.ASS)) == Written(
        "1\n00:00:01,000 --> 00:00:02,000\na\n",
        ("2 cues left out: of no text, which SubRip ends: the first, {\\an8}",),
    )
    # its own is one while a line of it stands
    own = "1\n00:00:00,000 --> 00:00:01,000\n<b></b>\n"
    assert subverter.write("srt", _from("srt", own)) == Written(own, ())


@pytest.mark.parametrize(
    ("text", "fmt", "said"),
    [
        ("<v Al>a", "ass", "Default,Al,0,0,0,,a"),
        ("<v Al>a", "vtt", "<v Al>a"),
        ("<v Al>a</v> <v Bo>b", "ass", "Default,,0,0,0,,[Al]: a [Bo]: b"),
        ("<v Al>a</v> b", "ass", "Default,,0,0,0,,[Al]: a b"),
        ("<v Al>{", "srt", "[Al]: {"),
        ("<v Al>a</v><v Bo>", "ass", "Default,Al,0,0,0,,a"),
    ],
)
def test_a_webvtts_voice_is_a_cues_speaker_if_it_says_it_all(
    text: str, fmt: str, said: str
) -> None:
    assert subverter.write(fmt, _reading(text, markup=Markup.WEBVTT)).text.endswith(f"{said}\n")


def test_a_cue_of_no_text_keeps_its_speaker() -> None:
    read = Reading("t", has_words=False, cues=(Cue(0, 9, "", speaker="A \n B"),), markup=Markup.LRC)
    assert ",Default,A B,0,0,0,,\n" in subverter.write("ass", read).text
    vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:00.009\n"
    assert subverter.write("vtt", read).text == vtt


def test_an_ass_name_is_as_written_into_its_own() -> None:
    script = _SCRIPT.replace(",Bob,", ",A  B,")
    assert subverter.write("ass", _from("ass", script)).text == script


def test_comments_before_one_cue_keep_their_order() -> None:
    script = _SCRIPT.replace("Dialogue", "Comment: 0,0:00:00.00,0:00:00.00,S,,0,0,0,,a\nDialogue")
    assert subverter.write("ass", _from("ass", script)).text == script
    vtt = "WEBVTT\n\nNOTE b\n\nNOTE a\n\n00:00:01.000 --> 00:00:02.000\nx\n"
    assert subverter.write("vtt", _from("vtt", vtt)).text == vtt


def test_comments_alone_are_at_no_time() -> None:
    read = replace(_reading(), comments=(Comment(0, Cue(None, None, "a")),))
    comment = "Comment: 0,0:00:00.00,0:00:00.00,Default,,0,0,0,,a\n"
    assert subverter.write("ass", read).text == _HEADER + comment
    own = replace(read, markup=Markup.ASS, header=("[Script Info]",))
    assert subverter.write("ass", own).text.endswith(comment)


def test_a_word_of_one_time_alone_has_none() -> None:
    read = replace(_whisper(), words=(Timing("0", 500, None, "Hi"), Timing("0", None, 9, "you")))
    assert (
        "timestamps"
        not in subverter.write("json-full", read).text.partition('"tokens"')[2].partition("]")[0]
    )


_DIARIZED = 'start,end,speaker,text\n0,1000,"0"," hello"\n1000,2000,"1","yes"\n'


@pytest.mark.parametrize(
    ("fmt", "said"),
    [
        ("srt", "(speaker 0) hello\n\n2\n00:00:01,000 --> 00:00:02,000\n(speaker 1)yes\n"),
        ("tsv", "0\t1000\t(speaker 0) hello\n1000\t2000\t(speaker 1)yes\n"),
        ("txt", "(speaker 0) hello\n(speaker 1)yes\n"),
    ],
)
def test_a_whisper_cli_speaker_is_before_its_text_as_its_subrip_has_it(fmt: str, said: str) -> None:
    assert subverter.write(fmt, _from("csv", _DIARIZED)).text.endswith(said)


@pytest.mark.parametrize("wide", ["\u3000", "\u00a0", "\u2028"])
def test_a_text_that_begins_with_a_wide_blank_has_no_other_before_it(wide: str) -> None:
    """Drawn, it is its text's: no blank of the speaker's."""
    csv = f'start,end,speaker,text\n0,1000,"0","{wide}a"\n'
    assert subverter.write("txt", _from("csv", csv)).text == f"(speaker 0){wide}a\n"


_ODD = "  a\n\nb\tc \r"


def test_a_plain_text_into_a_plain_format_is_as_written() -> None:
    csv = f'start,end,speaker,text\n0,1000,"A  B","{_ODD}"\n1000,2000,"","x"\n'
    assert subverter.write("csv", _from("csv", csv)) == Written(csv, ())
    for fmt in ("json", "whisperx"):
        again = _from("json", subverter.write(fmt, _from("csv", csv)).text)
        said = (
            _ODD if fmt == "json" else _ODD.strip()
        )  # past a speaker, as WhisperX's writers have it
        assert [(cue.speaker, cue.text[len(cue.lead) :]) for cue in again.cues] == [
            ("A  B", said),
            ("", "x"),
        ]


def test_a_title_kept_is_no_header_line_lost() -> None:
    lrc = "[ti:T]\n[ar:x]\n[00:01.00]a\n"
    note = "1 header lines or blocks not copied, another format's: the first, [ar:x]"
    assert subverter.write("vtt", _from("lrc", lrc)).notes == (note,)
    assert subverter.write("srt", _from("lrc", lrc)).notes == (
        note,
        "title left out, SubRip holding none: T",
    )
    # of no title, a line like one is a line
    empty = subverter.write("vtt", _from("lrc", "[ti:]\n[00:01.00]a\n")).notes
    assert empty == ("1 header lines or blocks not copied, another format's: the first, [ti:]",)


def test_an_lrcs_word_stamps_are_noted() -> None:
    lrc = "[00:01.00]<00:01.00>Hello <00:01.50>there\n"
    note = "2 word timings left out: written by chunk"
    assert subverter.write("srt", _from("lrc", lrc)).notes == (note,)


def test_a_webvtts_signature_lines_stay_its_own() -> None:
    vtt = (
        "WEBVTT\nSTYLE\n::cue { color: red }\n\nREGION\nid:r\n\n00:00:01.000 --> 00:00:02.000\na\n"
    )
    assert subverter.write("vtt", _from("vtt", vtt)) == Written(vtt, ())
    later = vtt.replace("STYLE\n::cue { color: red }\n", "")
    assert _from("vtt", later).header == ("", "REGION\nid:r")


def test_a_comments_arrow_is_no_timing_line() -> None:
    script = (
        "[Script Info]\nScriptType: v4.00+\n[Events]\n"
        "Comment: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,00:05.000 ---> 00:06.000\\Nsecret\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,hi\n"
    )
    text = subverter.write("vtt", _from("ass", script)).text
    assert "NOTE\n00:05.000 ---\u2060> 00:06.000\nsecret\n" in text
    assert [cue.text for cue in _from("vtt", text).cues] == ["hi"]


def test_a_titles_arrow_is_a_title() -> None:
    vtt = "WEBVTT - a --> b\n\n00:00:01.000 --> 00:00:02.000\nx\n"
    assert subverter.write("vtt", _from("vtt", vtt)) == Written(vtt, ())


def test_an_ass_built_without_a_header_is_given_one() -> None:
    cue = Cue(0, 1000, "a", event=Event("0", "Default", ("0", "0", "0"), ""))
    built = Reading("", has_words=False, cues=(cue,), markup=Markup.ASS, title="T")
    text = subverter.write("ass", built).text
    assert text.startswith("[Script Info]\nTitle: T\nScriptType: v4.00+\n")
    assert [cue.text for cue in _from("ass", text).cues] == ["a"]


def test_a_subrip_cue_of_a_space_not_blank_to_its_readers_is_kept() -> None:
    srt = "1\n00:00:01,000 --> 00:00:02,000\n\u00a0\n"
    assert subverter.write("srt", _from("srt", srt)) == Written(srt, ())


def test_a_subrips_least_size_is_1() -> None:
    script = "[Script Info]\nScriptType: v4.00+\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,"
    text = subverter.write("srt", _from("ass", f"{script}Default,,0,0,0,,{{\\fs0.1}}a")).text
    assert '<font size="1">a</font>' in text


def test_a_words_times_are_from_0_and_in_order() -> None:
    words = [
        {"word": "a", "start": -0.5, "end": 0.2},
        {"word": "b", "start": 0.6, "end": 0.5},
        {"word": "c", "start": 0.7, "end": 0.7},
        {"word": "d", "end": 0.9},
    ]
    doc = {"segments": [{"start": 0, "end": 1, "text": "a b c d", "words": words}]}
    written = subverter.write("whisperx", _from("json", json.dumps(doc)))
    said = [
        {"word": "a", "start": 0.0, "end": 0.2},
        {"word": "b"},
        {"word": "c", "start": 0.7, "end": 0.7},
        {"word": "d", "end": 0.9},
    ]
    again = cast("dict[str, list[dict[str, object]]]", json.loads(written.text))
    assert (again["segments"][0]["words"], again["word_segments"]) == (said, said)
    note = "1 words' times left out: ending before they begin: the first, b"
    assert written.notes == (note,)
    # a format of no words says that alone
    said = subverter.write("csv", _from("json", json.dumps(doc))).notes
    assert said == ("4 word timings left out: written by chunk",)


def test_a_texts_own_format_has_it_whole() -> None:
    # a speaker's lead a part of a SubRip's text, not of a JSON's
    cue = Cue(1000, 2000, "[S]: X", lead="[S]: ", speaker="S")
    cues = (cue, replace(cue, text="X", lead=""))
    own = Reading("t", has_words=False, cues=cues, markup=Markup.SUBRIP)
    text = subverter.write("srt", own).text
    assert re.findall("^.*X$", text, re.MULTILINE) == ["[S]: X", "X"]
    text = subverter.write("json", replace(own, markup=Markup.PLAIN)).text
    written = cast("dict[str, list[dict[str, object]]]", json.loads(text))
    assert [entry["text"] for entry in written["transcription"]] == ["X", "X"]


def test_a_voice_alone_is_no_look_lost() -> None:
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n<v Bob>a\n"
    assert subverter.write("csv", _from("vtt", vtt)).notes == ()


def test_a_note_under_the_signature_is_its_header() -> None:
    vtt = "WEBVTT\nNOTE x\n\n00:01.000 --> 00:02.000\na\n"
    read = _from("vtt", vtt)
    assert (read.header, read.comments) == (("NOTE x",), ())
    read = _from("vtt", vtt.replace("NOTE x\n", "\nNOTE x\n"))
    assert (read.header, [comment.cue.text for comment in read.comments]) == ((), ["x"])


def test_a_second_title_is_a_header_line_lost() -> None:
    lrc = "[ti: A  b]\n[ti:B]\n[00:01.00]x\n"
    note = "1 header lines or blocks not copied, another format's: the first, [ti:B]"
    assert subverter.write("vtt", _from("lrc", lrc)).notes == (note,)


_LINE = "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,"


def test_a_title_said_by_its_line_is_its_line() -> None:
    """Up to an ID tag's first ``]``, and past a script's own."""
    lrc = subverter.write("srt", _from("lrc", "[ti:A] x]\n[00:01.00]x\n")).notes
    assert lrc == ("title left out, SubRip holding none: A",)
    ass = _HEADER.replace("[Script Info]\n", "[Script Info]\nTitle: a]b\n") + f"{_LINE}x\n"
    lines = sum(bool(line) for line in _HEADER.partition("[Events]")[0].splitlines())
    assert subverter.write("srt", _from("ass", ass)).notes == (
        f"{lines} header lines or blocks not copied, another format's: the first, [Script Info]",
        "title left out, SubRip holding none: a]b",
    )


def test_another_formats_block_is_no_webvtts_style() -> None:
    ass = (
        _HEADER.replace("[Script Info]\n", "[Script Info]\nSTYLE\n") + rf"{_LINE}{{\k10}}a{{\k10}}b"
    )
    notes = subverter.write("vtt", _from("ass", ass), "word").notes
    assert not any("STYLE blocks" in note for note in notes)


def test_a_highlighted_webvtt_by_word_keeps_its_settings_and_blocks() -> None:
    region, style = "REGION\nid:r", "STYLE\n::cue(b) { color: red }"
    head = f"WEBVTT\nKind: captions\n\n{region}\n\n{style}\n\n"
    place = "region:r position:10%"
    cues = "".join(
        f"00:0{k}.000 --> 00:0{k + 1}.000 {place}\n{text}\n\n"
        for k, text in enumerate(("<u><b>a</b></u> b", "<b>a</b> <u>b</u>"), 1)
    )
    written = subverter.write("vtt", _from("vtt", head + cues), "word")
    assert written.text == (
        f"WEBVTT\nKind: captions\n\n{region}\n\nSTYLE\n::cue(.cff0000) {{ color: #ff0000 }}\n"
        "::cue(:future) { color: gray }\n\n"
        f"00:00:01.000 --> 00:00:03.000 {place}\n"
        "<c><b><c.cff0000>a</c></b></c> <00:00:02.000><c>b</c>\n"
    )
    assert written.notes == (
        (
            "1 STYLE blocks not copied, their texts' looks written as classes: the first, "
            "STYLE\\n::cue(b) { color: red }"
        ),
    )


def test_a_highlighted_subrip_by_word_keeps_its_box() -> None:
    box = "X1:1 X2:2 Y1:3 Y2:4"
    srt = "\n".join(
        f"{k}\n00:00:0{k},000 --> 00:00:0{k + 1},000  {box}\n{text}\n"
        for k, text in enumerate(("<u>a</u> b", "a <u>b</u>"), 1)
    )
    assert subverter.write("srt", _from("srt", srt), "word") == Written(srt, ())


def test_timings_by_another_name_are_refused() -> None:
    by = cast("By", cast("object", "words"))
    with pytest.raises(subverter.Error, match=r"^timings by 'words': by word or by chunk$"):
        _ = subverter.write("srt", Reading("s", has_words=False, cues=(), markup=Markup.PLAIN), by)
