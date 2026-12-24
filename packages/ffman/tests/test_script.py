r"""An ASS read as libass draws it, written so that ffmpeg reads the same (``subs/script.py``).

Each expectation is worked from libass's rules (``ass.c``) and ffmpeg's (``assdec.c``,
``ass_split.c``), and held to both by their pixels (``test_attached_is_drawn_as_burned``).
"""

import time
from fractions import Fraction
from pathlib import Path
from typing import Final

import pytest

from ffman.media.probe import read as probed
from ffman.media.run import Runner
from ffman.subs.script import Script, attached, burned, converted, crowded, read, shows
from tests.support.media import ff, raw, tool

HEAD: Final = "[Script Info]\nScriptType: v4.00+\n"
ORDER: Final = "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
FORMAT: Final = f"Format: {ORDER}\n"
STYLE_ORDER: Final = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, Encoding"
)
SSA_ORDER: Final = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, Bold, "
    "Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, "
    "Encoding"
)
OWN: Final = (
    "Style: Default,Arial,18,&H00FFFFFF,&H0000FFFF,0,&H80000000,0,0,0,0,100,100,0,0,1,2,3,2,"
    "20,20,20,1\n"
)


def script(*lines: str, order: str = FORMAT) -> bytes:
    return (HEAD + "[Events]\n" + order + "".join(f"{line}\n" for line in lines)).encode()


def event(text: str, start: str = "0:00:01.00", end: str = "0:00:02.00") -> str:
    return f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}"


def made(data: bytes, until: Fraction | None, codec: str, *, muxed: bool = False) -> bytes:
    """``data`` converted, all of it."""
    written, left = converted(data, until, codec, muxed=muxed)
    assert left == ()
    return written


def lines_of(data: bytes) -> list[str]:
    """The lines after [Events] and its Format."""
    return data.decode().split("[Events]\n")[1].removesuffix("\n").split("\n")[1:]


def test_an_ordinary_script_is_kept_to_the_byte() -> None:
    lines = [
        event("a, b"),
        "Comment: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,x",
        "; a note",
        "Dialogue: Marked=0,0:00:01.00,0:00:02.00,Default,Bob,0,0,0,,c ",
        "Dialogue: 0,0:00:01.5,00:00:002.0000,Default,,0,0,0,,widths",
        "",
    ]
    data = b"\xef\xbb\xbf" + script(*lines).replace(b"\n", b"\r\n")
    assert burned(data) == data
    assert attached(data, None) == data
    assert attached(data, Fraction(2)) == data
    assert read(data) == Script(drawn=True, commas=(), reversed=(), stray=())


@pytest.mark.parametrize(
    ("line", "text"),
    [
        (event("t", "0:00:01,50", "0:00:02,5"), "Dialogue: 0,0:00:01.50,0:00:02.5,"),
        (event("t", "0:00:01,500"), "Dialogue: 0,0:00:01.500,0:00:02.00,"),
        (event("t", "0:00:01.50", "0:00:02,00"), "Dialogue: 0,0:00:01.50,0:00:02.00,"),
    ],
)
def test_a_comma_before_a_fraction_is_its_point(line: str, text: str) -> None:
    fixed = f"{text}Default,,0,0,0,,t"
    data = script(line)
    assert lines_of(burned(data)) == [fixed]
    assert read(data).commas == ("t",)
    assert read(data).drawn is (fixed.count("0:00:01.500") == 0)  # 500 centiseconds: 6 s


@pytest.mark.parametrize(
    "line",
    [
        event("t", "0:00:01", "0:00:02.00"),  # no fraction, a time after it
        event("t", "0:00:01,5000", "0:00:02.00"),
        event("t", "0:00,50", "0:00:02.00"),
    ],
)
def test_no_other_comma_is_moved(line: str) -> None:
    assert lines_of(burned(script(line))) == [line]
    assert read(script(line)).commas == ()


def test_fields_in_an_order_of_their_own_are_put_in_ffmpegs() -> None:
    order = "Format: Start, End ,STYLE, Actor, marginl, Other, Text\n"
    lines = [
        "Dialogue: 0:00:01.00, 0:00:02.00,Sign,Bob, 5,x,a, b",
        "Comment: 0:00:01.00,0:00:02.00,Sign,,0,x,note",
        "Comment: by hand",
        "Dialogue: 0:00:01,5,0:00:02.00,,,,,c ",
    ]
    data = script(*lines, order=order)
    assert attached(data, None).decode() == (
        f"{HEAD}[Events]\n{FORMAT}"
        "Dialogue: 0,0:00:01.00,0:00:02.00,Sign,Bob,5,0,0,,a, b\n"
        "Comment: 0,0:00:01.00,0:00:02.00,Sign,,0,0,0,,note\n"
        "Comment: by hand\n"
        "Dialogue: 0,0:00:01.05,0:00:02.00,Default,,0,0,0,,c\n"
        "\n[Script Info]\nScaledBorderAndShadow: yes\n"  # libass's default for such an order
    )
    assert lines_of(burned(data)) == [
        *lines[:3],
        "Dialogue: 0:00:01.5,0:00:02.00,,,,,c ",
    ]
    stated = data.replace(b"[Events]", b" scaledborderandshadow: no\n[Events]")
    assert b"yes" in attached(stated, None)  # libass's by its case: unread, its default
    assert b"yes" not in attached(stated.replace(b"scaledborderands", b"ScaledBorderAndS"), None)


@pytest.mark.parametrize("space", ["X", "\v"])  # no space of libass's: a tab, a space
def test_no_other_character_is_skipped(space: str) -> None:
    kept = [f"{space}{event('a')}", event("").replace(",,0,0,0,,", f",,0,0,0,{space},")]
    kept.append(f"{event('').removesuffix(',')}{space}")  # its effect, and an empty text
    assert lines_of(attached(script(*kept), None)) == kept
    comma = f"Dialogue: {space}0,0:00:01,00,0:00:02.00,Default,,0,0,0,,a"
    assert lines_of(burned(script(comma))) == [comma.replace("01,00", "01.00")]
    named = f" {event(f'a{space}')}".replace("Default,,", f"Default,{space}Bob,")
    assert lines_of(attached(script(named), None)) == [named[1:]]
    order = FORMAT.replace("Name", f"{space}Name")
    data = script(event("a").replace("Default,,", "Default,Bob,"), order=order)
    assert attached(data, None).decode().startswith(f"{script(event('a')).decode()}")
    said = script(event("a"), order="Format: Start, End, Text\n")
    said = said.replace(b"[Events]", f"{space}ScaledBorderAndShadow: no\n[Events]".encode())
    assert b"ScaledBorderAndShadow: yes" in attached(said, None)
    style = f"[V4+ Styles]\nFormat: Name, Fontname\nStyle: Default,{space}Noto\n[Events]"
    out = made(script(event("a")).replace(b"[Events]", style.encode()), None, "webvtt")
    assert f"Style: Default,{space}Noto,".encode() in out


def test_a_bom_before_a_line_is_skipped() -> None:
    data = script("Dialogue: 0:00:01.00,0:00:02.00,a", order="Format: Start, End, Text\n")
    said = data.replace(b"[Events]", "\ufeffScaledBorderAndShadow: no\n[Events]".encode())
    assert b"yes" not in attached(said, None)


def test_a_line_of_another_section_or_word_is_kept() -> None:
    line = "Foo: 0,0:00:01,00,0:00:02.00,Default,,0,0,0,,a"
    data = f"{HEAD}Style: Default,Arial\n[V4+ Styles]\nStyle: Default,Arial\n[Events]\n{line}\n"
    assert burned(data.encode()).decode() == data
    assert attached(data.encode(), None).decode() == data


def test_events_of_no_format_are_in_the_standard_order() -> None:
    short = "0,0:00:01.5,0:00:02.0,Default,,0,0,0,,a"
    lines = [f"Dialogue: {short}", f"Comment: {short}"]
    for order in ("", FORMAT):
        data = script(*lines, order=order)
        assert attached(data, None) == data


def test_an_event_cut_off_ends_no_reading() -> None:
    data = script("Dialogue: 0,0:00:01.00", event("a"))
    assert read(data) == Script(drawn=True, commas=(), reversed=(), stray=())


def test_an_order_without_times_or_style() -> None:
    assert not read(script("Dialogue: a", order="Format: Text\n")).drawn
    styles = b"[V4+ Styles]\nFormat: Name\nStyle: XXXX\n[Events]"
    data = script("Dialogue: 0:00:01.00,0:00:02.00,a", order="Format: Start, End, Text\n")
    out = made(data.replace(b"[Events]", styles), None, "webvtt")
    assert lines_of(out) == [event("a")]


def test_a_styles_name_is_whole() -> None:
    styles = b"[V4+ Styles]\nFormat: Name, Bold\nStyle: XSign,1\n[Events]"
    text = "{\\rXSign}a{\\r\vXSign}b"
    data = script(event(text).replace("Default", "XSign")).replace(b"[Events]", styles)
    drawn = event("{\\rXSign}a{\\r}b").replace("Default", "XSign")
    assert lines_of(made(data, None, "webvtt")) == [drawn]


def test_an_event_not_cut_keeps_its_tags() -> None:
    line = event(r"{\fad(1,2)}a")
    assert lines_of(attached(script(f" {line}"), Fraction(9))) == [line]
    first = event("a", "0:00:00.00")
    cut = event("a", "0:00:00.00", "0:00:00.01")
    assert lines_of(attached(script(first), Fraction("0.01"))) == [cut]


def test_an_order_that_names_no_text_reads_no_event() -> None:
    data = script("Dialogue: 0:00:01.00,0:00:02.00", order="Format: Start, End\n")
    assert not read(data).drawn
    assert "Comment: 0:00:01.00,0:00:02.00\n" in attached(data, None).decode()


def test_the_standard_order_by_other_names_is_kept() -> None:
    order = "Format: Marked, start, END, Style, Actor, MarginL, MarginR, MarginV, Effect, Text\n"
    data = script(event("a"), order=order)
    assert attached(data, None) == data


@pytest.mark.parametrize(
    ("line", "to"),
    [
        (f"\ufeff \t{event('a')}", event("a")),  # ffmpeg reads one first on its line
        (event("a").replace(" 0,", "7,", 1), event("a").replace(" 0,", " 7,", 1)),  # its layer
        (event("a").replace(" 0,", " ,", 1), event("a")),
        (event("a", " 0:00:01.00"), event("a")),
        (event("a", "0:00:01"), event("a", "0:00:00.00")),  # libass's "Bad timestamp"
        (event("a", "-1:00:00.00"), event("a", "0:00:00.00")),
        (event("a", "-0:00:01.00", "+0:00:02.00"), event("a", "0:00:01.00")),  # sscanf's signs
        (event("a", "0:0:1.0", "11:59:59.99"), event("a", "0:0:1.0", "11:59:59.99")),
        (event("a", "1:02:03.04 x", "2:00:00.00"), event("a", "1:02:03.04", "2:00:00.00")),
        ("Dialogue: 0,0:00:01.00,0:00:02.00,Default", None),  # no text: no event
        ("Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,", None),
        (event("a", "0:00:02.00", "0:00:01.00"), None),
        (event("a", "0:00:02.00", "0:00:02.00"), None),
    ],
)
def test_each_line_as_libass_reads_it(line: str, to: str | None) -> None:
    text = line.lstrip("\ufeff \t")
    kept = to if to is not None else text.replace("Dialogue:", "Comment:")
    assert lines_of(attached(script(line), None)) == [kept]


def test_lines_ended_by_cr_alone_end_by_lf() -> None:
    data = script(event("a"), event("b\t"))
    old = data.replace(b"\n", b"\r")
    assert burned(old) == old  # libass's line end
    assert attached(old, None) == data
    assert read(old).drawn


def test_what_stands_outside_events_is_no_event() -> None:
    line = event("a")
    data = f"{HEAD}{line}\n[V4+ Styles]\n {line}\n[Fonts]\n{line}\n[EVENTS] x\n[Else]\n{line}\n"
    found = read(data.encode())
    assert found == Script(drawn=True, commas=(), reversed=(), stray=(line,) * 3)
    out = attached(data.encode(), None).decode()
    comment = line.replace("Dialogue:", "Comment:")
    assert out == (
        f"{HEAD}{comment}\n[V4+ Styles]\n{comment}\n[Fonts]\n{comment}\n[EVENTS] x\n[Else]\n{line}\n"
    )


def test_what_is_not_drawn_is_told() -> None:
    back = event(r"{\b1}b\Nk{x} {", "0:00:02.00", "0:00:01.00")
    found = read(script(back, event("none", "0:00:01.00", "0:00:01.00"), event("")))
    assert found == Script(drawn=False, commas=(), reversed=(r"b\Nk {",), stray=())


def test_no_event_outlasts_the_media() -> None:
    lines = [
        event("in", "0:00:01.00", "0:00:03.00"),
        event("past", "0:00:02.50", "0:00:30.00"),
        event("after", "0:00:03.00", "0:00:30.00"),
    ]
    clipped = [
        lines[0],
        event("past", "0:00:02.50", "0:00:03.00"),
        lines[2].replace("Dialogue:", "Comment:"),
    ]
    data = script(*lines)
    assert lines_of(attached(data, Fraction("3.009"))) == clipped  # the centisecond before
    assert lines_of(attached(data, Fraction(0))) == lines  # no end known
    assert lines_of(made(data, Fraction("3.009"), "webvtt")) == clipped[:2]


@pytest.mark.parametrize(
    ("tags", "timed"),
    [  # an event of 4 s, cut to 2 s
        (r"\fad(100,500)", r"\fade(255,0,255,0,100,3500,4000)"),
        (r"\fade(100, 500)", r"\fade(255,0,255,0,100,3500,4000)"),
        (r"\fade(9,8,7,-1,1,2,-1)", r"\fade(9,8,7,0,1,3998,4000)"),
        (r"\fade(9,8,7,0,1,2,3)", r"\fade(9,8,7,0,1,2,3)"),
        (r"\fade(9,8,7,-1,1,2,3)", r"\fade(9,8,7,-1,1,2,3)"),
        (r"\fad(1)", r"\fade(1)"),  # neither's arguments: none read
        (r"\move(1,2,3,4)", r"\move(1,2,3,4,0,4000)"),
        (r"\move(1,2,3,4,0,-1)", r"\move(1,2,3,4,0,4000)"),
        (r"\move(1,2,3,4,0,5)", r"\move(1,2,3,4,0,5)"),
        (r"\move(1,2,3)", r"\move(1,2,3)"),
        (r"\move(1,2)", r"\move(1,2)"),
        (r"\move(1,2,3,4,0,1)", r"\move(1,2,3,4,0,1)"),
        (r"\t(\fs40)", r"\t(0,4000,\fs40)"),
        (r"\t(1.5,\fs40\clip(1,2,3,4))", r"\t(0,4000,1.5,\fs40\clip(1,2,3,4))"),
        (r"\t(5,0,\fs40)", r"\t(5,4000,\fs40)"),
        (r"\t(5,60,2,\fs40)", r"\t(5,60,2,\fs40)"),
        (r"\t(5,60,\fs40)", r"\t(5,60,\fs40)"),
        (r"\pos(1,2)\k50", r"\pos(1,2)\k50"),
    ],
)
def test_a_cut_events_tags_keep_its_length(tags: str, timed: str) -> None:
    data = script(event(f"{{{tags}}}a\\N{{{tags}", end="0:00:05.00"))
    assert lines_of(attached(data, Fraction(3))) == [
        event(f"{{{timed}}}a\\N{{{tags}", end="0:00:03.00")
    ]
    assert lines_of(attached(data, Fraction(5))) == lines_of(data)


def test_an_mp4s_events_are_one_at_a_time() -> None:
    lines = [
        event("b", "0:00:02.00", "0:00:03.00"),
        event("a", "0:00:01.00", "0:00:05.00"),
        event("a", "0:00:01.00", "0:00:05.00"),  # a layer's: once
        event("c", "0:00:05.00", "0:00:06.00"),
        event("d", "0:00:07.00", "0:00:08.00"),
    ]
    data = script(*lines)
    assert lines_of(made(data, None, "mov_text")) == [
        event("a", "0:00:01.00", "0:00:02.00"),
        event(r"a\N{\rDefault\b0\i0\u0}b", "0:00:02.00", "0:00:03.00"),
        event("a", "0:00:03.00", "0:00:05.00"),
        *lines[3:],
    ]
    assert lines_of(made(data, None, "webvtt")) == lines


def test_the_same_words_at_once_are_shown_once() -> None:
    glow = [event(r"{\bord4}Sign"), event("Sign"), event("other")]
    once = r"{\bord4}Sign\N{\rDefault\b0\i0\u0}other"
    assert lines_of(made(script(*glow), None, "mov_text")) == [event(once)]


def test_a_styles_own_switches() -> None:
    styles = "[V4+ Styles]\nFormat: Name, Bold, Underline\nStyle: Sign,-1,1\nStyle: Default,0,0\n"
    lines = [
        event(r"{\b100}a{\b5}b{\b0}x{\rDefault}c{\b1}d{\b}e").replace("Default,,", "Sign,,"),
        event("f"),
        event("g").replace("Default,,", "Sign,,"),
    ]
    data = script(*lines).replace(b"[Events]", styles.encode() + b"[Events]")
    first = r"{\b0}a{\b1}b{\b0}x{\rDefault\b0\i0\u0}c{\b1}d{\b0}e"
    rest = r"\N{\rDefault\b0\i0\u0}f\N{\rSign\b1\i0\u1}g"
    joined = event(first + rest).replace("Default,,", "Sign,,")
    assert lines_of(made(data, None, "mov_text")) == [joined]


def test_an_mp4s_text_of_too_many_bytes_leaves_the_rest() -> None:
    texts = ["é" * 32000, "x" * 1534, "y", "z" * 1535]  # 64000, 65535 with its line, past it
    data, left = converted(script(*map(event, texts)), None, "mov_text", muxed=False)
    joined = texts[0] + "\\N{\\rDefault\\b0\\i0\\u0}" + texts[1]
    assert (lines_of(data), left) == ([event(joined)], ("y", "z" * 1535))
    why = "an MP4 shows one text at a time, of 65535 bytes at most: left out: the first, y"
    assert crowded(left) == f"2 texts shown with others past that: {why}"


@pytest.mark.heavy
def test_a_look_ends_with_its_event_in_an_mp4(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, film: str, tmp_path: Path
) -> None:
    """ffmpeg's ``\\r`` clears no italic there: said."""
    source, subs, out = tmp_path / "s.mp4", tmp_path / "s.ass", tmp_path / "o.mp4"
    assert ff(capsys, "-i", film, "--video-codec", "h264", "-o", str(source))[0] == 0
    _ = subs.write_bytes(script(event(r"{\i1}A"), event("B")))
    assert ff(capsys, "-i", str(source), "--add-subs", str(subs), "-o", str(out))[0] == 0
    text = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s", "-f", "ass", "-")
    assert text.splitlines()[-1].endswith(r"{\i1}A\N{\r}B")


def test_a_track_copied_out_is_in_the_standard_order() -> None:
    data = script(event("a, b"), order="Format: Layer, Start, End, Style, Text\n")
    assert lines_of(made(data, None, "webvtt", muxed=True)) == [event("a, b")]
    assert lines_of(made(data, None, "webvtt")) == [event(",0,0,0,,a, b")]


def test_whether_a_script_shows_any() -> None:
    assert shows(attached(script(event("a")), None))
    assert not shows(attached(script(event("a")), Fraction(1)))


def test_a_line_of_wrap_style_2_breaks_at_a_small_n() -> None:
    text = r"a\nb{\q0}\nc{\q}\nd{\q1}\ne{\q9}\nf{\q3}\ng"
    data = script(event(text)).replace(b"[Events]", b" WrapStyle: 2\n[Events]")
    drawn = r"a\Nb{\q0} c{\q}\Nd{\q1} e{\q9}\Nf{\q3} g"
    assert lines_of(made(data, None, "webvtt")) == [event(drawn)]


KEPT: Final = r"{\p1}{\p}a{\p1}{\pos(1,1)\pbo5}{\p-1}b"  # a drawing, until no scale


def into(text: str, codec: str) -> list[str]:
    """An event's text converted, by its line's tenth field."""
    data = made(script(event(text)), None, codec)
    return [line.split(",", 9)[9] for line in lines_of(data)]


@pytest.mark.parametrize(
    ("text", "mov_text", "webvtt"),
    [
        (r"a\Nb\nc{\q2}d\ne{\q0}\nf{\q2\q}\ng", *[r"a\Nb c{\q2}d\Ne{\q0} f{\q2\q} g"] * 2),
        ("a {x}b", "a b", "a b"),
        (r"{note\i1}b{}", r"{\i1}b", r"{\i1}b"),
        (r"a {\b1 b", "a {\u2060\\b1 b", "a {\u2060\\b1 b"),  # no "}": no block
        (r"\{a\}\hb\x", "{\u2060a}\u00a0b\\x", "{\u2060a}\u00a0b\\x"),
        (r"{\p(1)}m 0 0 l 9 0{\p0}hey", r"{\p(1)}{\p0}hey", r"{\p(1)}{\p0}hey"),
        (r"{\p+1}m 0 0{\p0}hey", r"{\p+1}{\p0}hey", r"{\p+1}{\p0}hey"),
        (r"{\q(2)}a\nb", r"{\q(2)}a\Nb", r"{\q(2)}a\Nb"),
        (r"{\b(1) x\i+1}a", r"{\b1\i1}a", r"{\b1\i1}a"),
        (r"\{a\hb", "{\u2060a\u00a0b", "{\u2060a\u00a0b"),
        ("1 < 2 & 3 > 2", "1 < 2 & 3 > 2", "1 &lt; 2 &amp; 3 &gt; 2"),
        (r"{\p1}m 0 0\Nl 9 9{\p0}t", r"{\p1}{\p0}t", r"{\p1}{\p0}t"),
        (r"{\pos(1,1)}t", r"{\pos(1,1)}t", r"{\pos(1,1)}t"),
        (r"{\b100}a{\b600}b{\b1 x\i 1}c{\u2\s0 }d", *[r"a{\b1}b{\i1}cd"] * 2),
        (r"{\b99\i1}a{\b700}b{\b}c{\b1\i100}d{\b2}e", *[r"{\i1}a{\b1}b{\b0}c{\b1\i0}d{\b0}e"] * 2),
        (r"{\p1}m 0 0{\p}a{\p1}m{\pos(1,1)\pbo5}m{\p-1}b", *[KEPT] * 2),
        (r"{\bord2\be1}a", r"{\bord2\be1}a", r"{\bord2\be1}a"),
        (r"n{\i1}h", r"n{\i1}h", r"n{\i1}h"),
        (r"{\i1\r Default \u1}a", r"{\i1\rDefault\b0\i0\u0\u1}a", r"{\i1\rDefault\u1}a"),
        (r"{\rNone}b{\r}c", r"{\r\b0\i0\u0}b{\r\b0\i0\u0}c", r"{\r}b{\r}c"),
    ],
)
def test_a_text_converted_is_as_drawn(text: str, mov_text: str, webvtt: str) -> None:
    assert into(text, "mov_text") == [mov_text]
    assert into(text, "webvtt") == [webvtt]


@pytest.mark.parametrize("text", ["{x}", r"\h", r"\N", r"{\p1}m 0 0 l 9 9", " "])
def test_a_text_of_nothing_drawn_is_no_cue(text: str) -> None:
    assert into(text, "mov_text") == []


def test_each_style_is_one_ffmpeg_finds() -> None:
    data = (
        "[Script Info]\nTitle: T\n playresx: 640\nPlayResY: 360\n"
        "[v4+ styles]\n Format: name, fontsize, FontName, Bold\n"
        " Style: *Sign, 30.5,Old\n Style: Sign,30.5,Noto Sans,-1,9\nStyle: \n"
        f"[Events]\n{FORMAT}"
        "Dialogue: 2,0:00:01.00,0:00:02.00,*Sign,Bob,1,2,3,Fx,a\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,None,,0,0,0,,b\n"
        "Dialogue: 0,0:00:01.00\n"
    )
    assert made(data.encode(), None, "webvtt").decode() == (
        "[Script Info]\nPlayResY: 360\n\n"  # libass's by its case
        f"[V4+ Styles]\nFormat: {STYLE_ORDER}\n"
        # a line of no name Default's; what a line does not say none, as libass has it, not its own
        # style's (0.17.5)
        "Style: Default,Arial,0,0,0,0,0,0,0,0,0,100,100,0,0,0,0,0,1,0,0,0,0\n"
        "Style: Sign,Noto Sans,30.5,0,0,0,0,-1,0,0,0,100,100,0,0,0,0,0,1,0,0,0,0\n\n"
        f"[Events]\n{FORMAT}"
        "Dialogue: 2,0:00:01.00,0:00:02.00,Sign,Bob,1,2,3,Fx,a\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,b\n"
    )


def test_a_style_is_the_one_libass_finds() -> None:
    """``ass_lookup_style``: ``default``, in any case, is Default; so is a style of no name."""
    head = f"{HEAD}[V4+ Styles]\nFormat: Name, Bold\nStyle: Default,0\n"
    told = "Dialogue: 0,0:00:01.00,0:00:02.00,default,,0,0,0,,x"
    for style, bold in (("default", "0"), ("", "-1"), ("*Default", "-1")):
        data = f"{head}Style: {style},-1\n[Events]\n{FORMAT}{told}\n".encode()
        text = made(data, None, "mov_text").decode()
        assert lines_of(text.encode()) == [told.replace("default", "Default")]
        (one,) = (line for line in text.split("\n") if line.startswith("Style: Default,"))
        assert one.split(",")[STYLE_ORDER.split(", ").index("Bold")] == bold


def test_an_ssas_styles_are_its_own() -> None:
    values = "Default,Arial,20,1,2,3,4,-1,0,1,2,3,6,7,8,9,0,1"
    data = f"[Script Info]\n[V4 Styles]\nStyle: {values}\n[Events]\n{event('a')}\n"
    assert made(data.encode(), None, "mov_text").decode() == (
        f"[Script Info]\n\n[V4 Styles]\nFormat: {SSA_ORDER}\nStyle: {values}\n\n"
        f"[Events]\n{FORMAT}{event('a')}\n"
    )
    plus = data.replace("[V4 S", "[V4+ S").replace(values, "Default" + ",5" * 22)
    assert f"Style: Default{',5' * 22}\n" in made(plus.encode(), None, "mov_text").decode()


@pytest.mark.parametrize(
    "text", ["{" * 200_000, "\\" * 200_000, "{\\b1" * 50_000 + "}", "," * 200_000]
)
def test_a_long_text_is_read_in_a_time_of_its_length(text: str) -> None:
    data = script(event(text))
    began = time.process_time()
    _ = read(data), attached(data, None), converted(data, None, "webvtt", muxed=False)
    assert time.process_time() - began < 5  # quadratic: minutes


ORDERED: Final = (
    "Format: Start, End, Style, Text\nDialogue: 0:00:01.00,0:00:02.00,Default,{\\b1}Hello"
)
CUT: Final = r"{\fad(0,2500)\move(100,100,200,200)\t(\fscx300)}Hello"
DRAWN: Final = {
    "ordinary": f"{FORMAT}{event('Hello')}\n",
    "ordered": f"{ORDERED}\n",
    "cr": f"{FORMAT}{event('Hello')}\n".replace("\n", "\r"),
    "comma": f"{FORMAT}{event('Hello', '0:00:01,00', '0:00:02,00')}\n",
    "indented": f"{FORMAT}  {event('Hello')}\n",
    "cut": f"{FORMAT}{event(CUT, '0:00:01.00', '0:00:05.00')}\n",
    "untimed": f"{FORMAT}{event('Hello', '0:00:00')}\n",
}


@pytest.fixture(scope="module")
def film(ffmpeg: str, tmp_path_factory: pytest.TempPathFactory) -> str:
    """Three seconds of grey, lossless."""
    path = str(tmp_path_factory.mktemp("film") / "film.mkv")
    source = ("-f", "lavfi", "-i", "color=c=gray:s=320x240:d=3:r=2,format=yuv444p")
    _ = tool(ffmpeg, "-v", "error", *source, "-c:v", "ffv1", path)
    return path


@pytest.mark.heavy
@pytest.mark.parametrize("name", DRAWN)
def test_attached_is_drawn_as_burned(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, film: str, tmp_path: Path, name: str
) -> None:
    """The burn's frames are the attached track's, as ffmpeg reads and libass draws it (mpv's way)."""
    subs, burn, attach = tmp_path / "s.ass", tmp_path / "burn.mkv", tmp_path / "attach.mkv"
    style = f"[V4+ Styles]\nFormat: {STYLE_ORDER}\n{OWN.replace('Arial,18', 'Arial,40')}"
    _ = subs.write_bytes(f"{HEAD}{style}[Events]\n{DRAWN[name]}".encode())
    assert ff(capsys, "-i", film, "--burn-subs", str(subs), "-o", str(burn))[0] == 0
    assert ff(capsys, "-i", film, "--add-subs", str(subs), "-o", str(attach))[0] == 0
    out = ("-f", "rawvideo", "-pix_fmt", "yuv444p", "-")
    fonts = Path(__file__).resolve().parents[1] / "src" / "ffman" / "fonts"
    drawn = raw(ffmpeg, "-v", "error", "-i", str(burn), *out)
    shown = f"subtitles={attach}:fontsdir={fonts}"
    assert drawn == raw(ffmpeg, "-v", "error", "-i", film, "-vf", shown, *out)
    assert drawn != raw(ffmpeg, "-v", "error", "-i", film, *out)  # something drawn


@pytest.mark.heavy
@pytest.mark.parametrize("ext", ["mkv", "mp4"])
def test_an_attached_ass_lengthens_no_media(
    capsys: pytest.CaptureFixture[str], film: str, tmp_path: Path, ext: str
) -> None:
    source, subs, out = tmp_path / f"s.{ext}", tmp_path / "s.ass", tmp_path / f"o.{ext}"
    codec = ("--video-codec", "h264")
    assert ff(capsys, "-i", film, *codec, "-o", str(source))[0] == 0
    _ = subs.write_bytes(script(event("a", "0:00:01.00", "0:00:30.00")))
    assert ff(capsys, "-i", str(source), "--add-subs", str(subs), "-o", str(out))[0] == 0
    assert probed(str(out), Runner(dry_run=True)).duration == 3


@pytest.mark.heavy
@pytest.mark.parametrize("style", ["None", "Default"])
def test_a_text_in_an_mp4_is_seen(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, film: str, tmp_path: Path, style: str
) -> None:
    """Of no style ffmpeg finds, it was written at size 0, transparent."""
    source, subs, out = tmp_path / "s.mp4", tmp_path / "s.ass", tmp_path / "o.mp4"
    assert ff(capsys, "-i", film, "--video-codec", "h264", "-o", str(source))[0] == 0
    _ = subs.write_bytes(script(event("Hello").replace("Default", style)))
    status, said = ff(capsys, "-i", str(source), "--add-subs", str(subs), "-o", str(out))
    left = "converted to mov_text, which holds no layout or effect of it: left out"
    assert (status, f"ffman: {subs}: {left}" in said) == (0, True)
    text = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s", "-f", "ass", "-")
    assert text.splitlines()[-1].endswith(",,Hello")
