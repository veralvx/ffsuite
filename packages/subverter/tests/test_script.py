r"""An ASS or SSA script's lines, as libass 0.17.5 reads them (``ass.c``): ``subverter.script``."""

import pytest
from subverter.script import (
    EVENT_NAMES,
    Line,
    centiseconds,
    declared,
    header,
    lines,
    names,
    number,
    pieces,
    sought,
    stamp,
    style_name,
    tags,
    typed,
    whole,
)

_FIELDS: dict[str, str] = dict(
    zip(EVENT_NAMES, ("0", "0:00:01.00", "0:00:02.00", "S", "", *"000", "", "a, b"), strict=True)
)


def _lines(text: str, *, muxed: bool = False) -> list[Line]:
    """Each line, but what is after the last: always one, empty."""
    *found, last = lines(text, muxed=muxed)
    assert (last.text, last.end) == ("", "")
    return found


def test_each_line_is_its_sections_word_and_fields() -> None:
    script = (
        "﻿ [Script Info]\r\nScriptType: v4.00+\r[Aegisub Garbage]\nx: y\n"
        "[v4+ STYLES]\nFormat: Name , Fontsize\nStyle: S, 20,z\n\tStyle:T\nDialogue: no\n"
        "[Events]\nStyle: S\n Dialogue:  0,0:00:01.00,0:00:02.00,S,,0,0,0,,a, b \t\nDialogue: 0,"
    )
    assert _lines(script) == [
        Line("﻿ [Script Info]", "\r\n", "script info", "["),
        Line("ScriptType: v4.00+", "\r", "script info"),
        Line("[Aegisub Garbage]", "\n", "script info"),  # no section of libass's: the last goes on
        Line("x: y", "\n", "script info"),
        Line("[v4+ STYLES]", "\n", "v4+ styles", "["),
        Line("Format: Name , Fontsize", "\n", "v4+ styles", "Format"),
        Line("Style: S, 20,z", "\n", "v4+ styles", "Style", {"name": "S", "fontsize": "20"}),
        Line("\tStyle:T", "\n", "v4+ styles", "Style", {"name": "T"}),
        Line("Dialogue: no", "\n", "v4+ styles", "Dialogue"),
        Line("[Events]", "\n", "events", "["),
        Line("Style: S", "\n", "events"),
        Line(
            " Dialogue:  0,0:00:01.00,0:00:02.00,S,,0,0,0,,a, b \t",
            "\n",
            "events",
            "Dialogue",
            _FIELDS,
        ),
        Line("Dialogue: 0,", "", "events", "Dialogue"),  # cut before its text: no event
    ]


@pytest.mark.parametrize(
    ("rest", "fields"),
    [
        ("1,", None),  # its second value none: cut
        ("1,\t", None),
        ("1,,", {"layer": "1", "style": "", "text": ""}),
        ("1,S", {"layer": "1", "style": "S", "text": ""}),
    ],
)
def test_an_event_cut_before_a_value_is_none(rest: str, fields: dict[str, str] | None) -> None:
    script = f"[Events]\nFormat: Layer, Style, Text\nDialogue: {rest}"
    assert _lines(script)[-1].fields == fields


def test_before_any_section_a_line_is_none_of_its_own() -> None:
    assert _lines("Format: Text\nx\n") == [
        Line("Format: Text", "\n", ""),
        Line("x", "\n", ""),
    ]


@pytest.mark.parametrize(
    ("section", "order"),
    [
        ("V4+ Styles", {"name": "a", "outlinecolour": "f", "underline": "j"}),
        ("V4 Styles", {"name": "a", "tertiarycolour": "f", "borderstyle": "j"}),
    ],
)
def test_a_style_of_no_format_is_in_its_types_order(section: str, order: dict[str, str]) -> None:
    (_, style) = _lines(f"[{section}]\nStyle: a,,,,,f,,,,j")
    assert style.fields == order


def test_an_order_of_its_own_names_the_fields_but_muxed() -> None:
    script = "[Events]\nFormat: Start, Actor, Text\nDialogue: 0:00:01.00,Bob,0,S,x,1,2,3,e,hi"
    (_, form, event) = _lines(script)
    assert (form.word, form.section, form.alike) == ("Format", "events", False)
    assert event.fields == {"start": "0:00:01.00", "name": "Bob", "text": "0,S,x,1,2,3,e,hi"}
    assert not event.alike
    # ffmpeg writes a Matroska track's events in the standard order, whatever its header says
    (_, form, event) = _lines(script, muxed=True)
    assert (form.alike, event.alike) == (True, True)
    assert event.fields == dict(
        zip(EVENT_NAMES, ("0:00:01.00", "Bob", "0", "S", *"x123", "e", "hi"), strict=True)
    )


def test_an_order_of_another_first_name_is_the_standard() -> None:
    form = "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    assert [line.alike for line in _lines(f"[Events]\n{form}")] == [True, True]


def test_an_order_that_names_no_text_reads_no_event() -> None:
    (_, _, event) = _lines("[Events]\nFormat: Start, End\nDialogue: 0:00:01.00,0:00:02.00,hi")
    assert (event.word, event.fields) == ("Dialogue", None)


@pytest.mark.parametrize(
    ("times", "point"),
    [
        ("0:00:01,00,0:00:02,00", "0:00:01.00,0:00:02.00"),
        ("0:00:01.00, 0:00:02,5", "0:00:01.00, 0:00:02.5"),
        ("0:00:01,123,0:00:02.00", "0:00:01.123,0:00:02.00"),
    ],
)
def test_a_comma_before_a_fraction_is_made_its_point(times: str, point: str) -> None:
    (_, event) = _lines(f"[Events]\nComment: 0,{times},S,,0,0,0,,a")
    assert event.text == f"Comment: 0,{point},S,,0,0,0,,a"
    assert event.comma
    assert event.fields is not None
    assert [event.fields[key] for key in ("start", "end", "style", "text")] == [
        *(time.strip() for time in point.split(",")),
        "S",
        "a",
    ]


@pytest.mark.parametrize("times", ["0:00:01,1234,0:00:02.00", "1:00,00,0:00:02.00"])
def test_no_other_comma_is_moved(times: str) -> None:
    line = f"Dialogue: 0,{times},S,,0,0,0,,a"
    (_, event) = _lines(f"[Events]\n{line}")
    assert (event.text, event.comma) == (line, False)


def test_a_comma_in_a_field_of_no_time_is_not_moved() -> None:
    (_, _, event) = _lines("[Events]\nFormat: Name, Text\nDialogue: 0:00:01,00,hi")
    assert event.fields == {"name": "0:00:01", "text": "00,hi"}


@pytest.mark.parametrize(
    ("text", "taken"),
    [
        ("[V4 Styles]", True),
        ("[Script Info]\nScriptType: v4.00+ ", True),
        ("[Script Info]\n ScriptType:v4.00", True),
        ("[Script Info]\nScriptType: v5.00", False),
        ("[Script Info]\nScriptType: v4.00++", False),
        ("[Events]\nScriptType: v4.00+", False),
        ("ScriptType: v4.00+", False),
        ("", False),
    ],
)
def test_a_script_is_one_of_a_type_libass_knows(text: str, taken: bool) -> None:
    assert typed(text) is taken


def test_a_formats_names_are_any_cases() -> None:
    assert names(" Start,\tACTOR , x y") == ("start", "name", "x y")


@pytest.mark.parametrize(
    ("value", "cs"),
    [
        ("1:02:03.04", 372304),
        (" +1:2:3.4xyz", 372304),  # sscanf's %d: a sign, what follows past it
        ("0:00:01.123", 223),  # its last part hundredths, whatever its digits
        ("-0:00:01.00", 100),
        ("0:-1:00.00", 0),  # below 0: 0
        ("0:01.00", 0),
        ("x", 0),
    ],
)
def test_a_time_is_libasss_centiseconds(value: str, cs: int) -> None:
    assert centiseconds(value) == cs


@pytest.mark.parametrize(
    ("cs", "text"),
    [
        (0, "0:00:00.00"),
        (372304, "1:02:03.04"),
        (3_600_000, "10:00:00.00"),
        (3_600_000 * 10 + 5999, "100:00:59.99"),
    ],
)
def test_a_time_is_written_as_it_is_read(cs: int, text: str) -> None:
    assert (stamp(cs), centiseconds(text)) == (text, cs)


@pytest.mark.parametrize(
    ("value", "number"),
    [("12px", 12), (" -3", -3), ("+4", 4), ("", 0), ("x1", 0), ("1234567890", 123456789)],
)
def test_a_number_is_its_first_digits(value: str, number: int) -> None:
    assert whole(value) == number


def test_a_line_is_matched_past_a_bom_and_blanks() -> None:
    assert header("﻿ \tx ﻿") == "x ﻿"


def test_an_events_text_is_its_escapes_blocks_and_characters() -> None:
    assert list(pieces(r"a\N\x{\b1}\{b\}{}c{d\h")) == [
        ("", "a"),
        ("\\", "N"),
        ("", "\\"),
        ("", "x"),
        ("{", r"\b1"),
        ("\\", "{"),
        ("", "b"),
        ("\\", "}"),
        ("{", ""),
        ("", "c{d"),  # no "}" after it: a character
        ("\\", "h"),
    ]
    assert list(pieces("a\nb")) == [("", "a\nb")]


def test_blanks_are_a_space_and_a_tab_alone() -> None:
    # each other one -- a form feed, a no-break space -- a character of what it stands in
    assert _lines("\f[Events]\nX") == [Line("\f[Events]", "\n", ""), Line("X", "", "")]
    assert header("X\ufeff") == "X\ufeff"
    assert names("X, \fText") == ("x", "\ftext")
    script = "[Events]\nFormat: Name, Text\nDialogue: \t\fX, \u00a0a\f \t"
    assert _lines(script)[-1].fields == {"name": "\fX", "text": " \u00a0a\f"}
    cut = _lines("[Events]\nFormat: Name, Text\nDialogue: \f")[-1]
    assert cut.fields == {"name": "\f", "text": ""}
    style = _lines("[V4+ Styles]\nStyle: \fX, \u00a0")[-1]
    assert style.fields == {"name": "\fX", "fontname": "\u00a0"}


@pytest.mark.parametrize(
    ("value", "said"),
    [
        *(("", 0), ("x", 0), ("12x", 12), (" -5", -5), ("+5", 5), ("&HFF&", 255), ("0x1f", 31)),
        *(("&h 0x10", 16), ("&H-1", -1), ("4294967295", -1), ("4294902015", -65281)),
        *(
            ("\t7", 7),
            ("&h\t7", 7),
            ("2147483647", 2**31 - 1),
            ("2147483648", -(2**31)),
            ("&HF00000001", 1),
            ("&Hx", 0),
        ),
    ],
)
def test_a_styles_number_is_of_32_bits(value: str, said: int) -> None:
    assert number(value) == said


def test_a_styles_number_of_any_length_is_read() -> None:
    assert number("9" * 9999) == number("9" * 4300)


@pytest.mark.parametrize(
    ("name", "found"),
    [
        *(("A", "A"), ("**A", "A"), ("a", "Default"), ("", "Default")),
        *(("Default", "Default"), ("DEFAULT", "Default"), ("default", "Default")),
    ],
)
def test_a_style_is_sought_by_its_name(name: str, found: str) -> None:
    # "default", a style's name as written, is found by none
    assert sought(name, {"A", "Default", "default"}) == found


def test_a_style_kept_by_its_name() -> None:
    assert [style_name(name) for name in ("*A", "", "*", "default")] == [
        "A",
        "Default",
        "Default",
        "default",
    ]


def test_a_tags_span_is_to_the_next_or_the_blocks_end() -> None:
    block = r"x\b1 \i0"
    assert [(tag.name, tag.start, tag.end) for tag in tags(block)] == [("b", 1, 5), ("i", 5, 8)]


def test_a_styles_fields_unsaid_are_libasss() -> None:
    """``process_style`` (ass.c): a name and a face of its own, a scale whole; any other, 0."""
    said = declared({})
    told = {k: v for k, v in said.items() if v != "0"}
    assert told == {
        "name": "Default", "fontname": "Arial", "scalex": "100", "scaley": "100", "alignment": "1",
    }  # fmt: skip
    assert said["fontsize"] == said["outline"] == "0"
    assert declared({"fontname": "B"})["fontname"] == "B"
