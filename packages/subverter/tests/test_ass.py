"""The ASS and SSA reader: its events cues, its comments, its header (``subverter.readers.ass``)."""

import re

import pytest
import subverter
from subverter import Comment, Cue, Event, Markup, Reading
from subverter.script import STYLES

_EVENT = "Dialogue: 0,0:00:01.00,0:00:02.50,S,,0,0,0,,"
_TYPED = "[Script Info]\nScriptType: v4.00+\n"


def _read(text: str, fmt: str = "ass") -> Reading:
    return subverter.read(fmt, text.encode(), f"a.{fmt}")


def test_a_scripts_events_are_cues_its_other_lines_its_header() -> None:
    script = (
        "﻿[Script Info]\r\nTitle: Old\r\ntitle:  The title \r\nScriptType: v4.00+\r\n\r\n"
        "[V4+ Styles]\r\nStyle: S,Arial\r\n\r\n[Events]\r\n; a remark\r\n"
        "Comment: 0,0:00:00.50,0:00:01.00,S,,0,0,0,,check\r\n"
        "Dialogue: 3,0:00:01.00,0:00:02.50, S,Bob ,1,2,3,Banner;1,{\\i1}Hi,\\Nyou \r\n"
        "Dialogue: ,0:00:03.00,0:00:04.00,,,,,,,b\r\n"
        "Comment: 0,0:00:05.00,0:00:06.00,S,,0,0,0,,last\r\n"
    )
    assert _read(script) == Reading(
        ".ass",
        has_words=False,
        cues=(
            Cue(
                1000,
                2500,
                "{\\i1}Hi,\\Nyou",
                speaker="Bob",
                event=Event("3", "S", ("1", "2", "3"), "Banner;1"),
            ),
            Cue(3000, 4000, "b", event=Event("0", "Default", ("0", "0", "0"), "")),
        ),
        markup=Markup.ASS,
        title="The title",
        header=(
            "[Script Info]",
            "Title: Old",
            "title:  The title ",
            "ScriptType: v4.00+",
            "",
            "[V4+ Styles]",
            "Style: S,Arial",
            "",
            "; a remark",
        ),
        comments=(
            Comment(0, Cue(500, 1000, "check", event=Event("0", "S", ("0", "0", "0"), ""))),
            Comment(2, Cue(5000, 6000, "last", event=Event("0", "S", ("0", "0", "0"), ""))),
        ),
    )


def test_an_ssa_is_named_so_and_read_by_its_own_order() -> None:
    found = _read(f"[V4 Styles]\n[Events]\n{_EVENT}x", "ssa")
    assert (found.source, found.markup, found.cues[0].text) == (".ssa", Markup.ASS, "x")


def test_an_order_of_its_own_gives_the_fields_it_names() -> None:
    # libass takes ScaledBorderAndShadow for yes where a script of such an order says none: said,
    # as a writer's order is the standard one
    script = f"{_TYPED}[Events]\nFormat: End, Text\nDialogue: 0:00:01.00,x\n"
    found = _read(script)
    own = "libass Default"  # its Style named by none
    assert found.cues == (Cue(0, 1000, "x", event=Event("0", own, ("0", "0", "0"), "")),)
    info = ("[Script Info]", "ScaledBorderAndShadow: yes", "ScriptType: v4.00+")
    assert found.header[:-3] == info
    no = script.replace("[Events]", " ScaledBorderAndShadow: no\n[Events]")
    assert _read(no).header[1:-3] == ("ScriptType: v4.00+", " ScaledBorderAndShadow: no")
    # with no [Script Info] there is nowhere to say it
    assert _read(script.replace("[Script Info]", "[V4+ Styles]")).header[0] == "[V4+ Styles]"


@pytest.mark.parametrize(("fmt", "article"), [("ass", "an ASS"), ("ssa", "an SSA")])
def test_a_file_of_no_type_is_refused(fmt: str, article: str) -> None:
    message = (
        f"not {article} file: a.{fmt} (no [V4+ Styles] or [V4 Styles] section, nor ScriptType"
        " v4.00+ or v4.00)"
    )
    with pytest.raises(subverter.Error, match=f"^{re.escape(message)}$"):
        _ = _read(f"[Events]\n{_EVENT}x", fmt)


def test_what_libass_reads_otherwise_is_noted() -> None:
    script = (
        f"{_EVENT}none\n{_TYPED}[Events]\nDialogue: 0,0:00:01,00,0:00:02,00,S,,0,0,0,,a\n"
        f"{_EVENT}\\N\0b\nDialogue: 0,0:00:01.00\n"
    )
    found = _read(script)
    assert [(cue.start, cue.end, cue.text) for cue in found.cues] == [
        (1000, 2000, "a"),
        (1000, 2500, "\\N\ufffdb"),
    ]
    assert found.notes == (
        "1 events timed with a comma, read as its point (libass reads none): the first, a on line 5",
        "2 event lines dropped, of no text or outside [Events]: the first, "
        + _EVENT
        + "none on line 1",
        "1 NULs read as U+FFFD, as the W3C reads them: the first in line 6",
    )


def test_a_byte_not_utf8_is_refused_by_its_line_utf16_read_by_its_bom() -> None:
    script = f"{_TYPED}[Events]\n{_EVENT}é"
    with pytest.raises(subverter.Error, match=r"^not UTF-8: a\.ass \(line 4\)$"):
        _ = subverter.read("ass", script.encode("latin-1"), "a.ass")
    assert subverter.read("ass", script.encode("utf-16"), "a.ass").cues[0].text == "é"


def test_blanks_are_libasss_two_alone() -> None:
    # a no-break space and a form feed are characters to it
    script = (
        "\u00a0[Events]\n[Script Info]\nX: \u00a0\nTitle: \u00a0XX\u00a0 \t\n[V4+ Styles]\n[Events]\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,S,\u00a0X\u00a0\t,0,0,0,,X a\u00a0 \t\n"
    )
    found = _read(script)
    assert found.title == "\u00a0XX\u00a0"
    assert (found.cues[0].speaker, found.cues[0].text) == ("\u00a0X\u00a0", "X a\u00a0")


def test_a_header_is_its_lines_but_the_empty_ones_at_its_ends() -> None:
    found = _read("\n\nXa: 1\n[V4+ Styles]\nX: aX \n\n[Fonts]\n\n")
    assert found == Reading(
        ".ass",
        has_words=False,
        cues=(),
        markup=Markup.ASS,
        header=("Xa: 1", "[V4+ Styles]", "X: aX ", "", "[Fonts]"),
    )
    assert _read("[V4+ Styles]\nX: \u00a0\n").header == ("[V4+ Styles]", "X: \u00a0")


def test_any_order_of_its_own_says_its_border_scales() -> None:
    standard = "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    script = f"{_TYPED}[Events]\nFormat: End, Text\nDialogue: 0:00:01.00,x\n{standard}\n"
    assert _read(script).header[1] == "ScaledBorderAndShadow: yes"


def test_a_comment_of_no_text_is_noted_too() -> None:
    assert _read(f"{_TYPED}[Events]\nComment: 0,0:00:01.00\n").notes == (
        "1 event lines dropped, of no text or outside [Events]: the first, "
        + "Comment: 0,0:00:01.00 on line 4",
    )


def test_a_utf16_unit_that_is_none_is_refused_by_its_line() -> None:
    data = "\ufeffa\r\nb\n".encode("utf-16-le") + b"\x00\xd8"
    with pytest.raises(subverter.Error, match=r"^not UTF-16: a\.ass \(line 3\)$"):
        _ = subverter.read("ass", data, "a.ass")


def test_an_event_of_no_style_field_is_libasss_own() -> None:
    # not the script's Default, which its name would say
    script = (
        "[Script Info]\nScriptType: v4.00+\n[V4+ Styles]\nStyle: Default,Impact,40,255\n"
        "[Events]\nFormat: Start, End, Text\nDialogue: 0:00:01.00,0:00:02.00,a\n"
    )
    read = subverter.read("ass", script.encode(), "a.ass")
    event = read.cues[0].event
    assert event is not None
    assert event.style == "libass Default"
    section, order, style = read.header[-3:]
    assert (section, order) == ("[V4+ Styles]", f"Format: {STYLES['V4+ Styles']}")
    assert style.startswith("Style: libass Default,Arial,18,&H00FFFFFF,&H0000FFFF,0,&H80000000,")
    assert style.endswith(",0,0,0,0,100,100,0,0,1,2,3,2,20,20,20,1")
    # one such order is enough
    more = "Format: Start, End, Style, Text\nDialogue: 0:00:01.00,0:00:02.00,Default,b\n"
    read = subverter.read("ass", (script + more).encode(), "a.ass")
    assert (read.header[-1], len(read.cues)) == (style, 2)
    # one empty is the script's
    empty = script.replace("Start, End", "Start, End, Style").replace("2.00,", "2.00,,")
    read = subverter.read("ass", empty.encode(), "a.ass")
    assert read.cues[0].event == Event("0", "Default", ("0", "0", "0"), "")
    assert read.header[-1] == "Style: Default,Impact,40,255"


@pytest.mark.parametrize(
    ("before", "line", "is_lost"),
    [
        ("[V4+ Styles]\nStyle: A,Arial\n", "Style: Default,Arial,40", True),
        ("[V4+ Styles]\nStyle: A,Arial\n", "PlayResX: 9", False),
        ("", "PlayResX: 9", True),
        ("", "title: x", True),
        ("", "Style: Default,Arial,40", False),
        ("", "; x", False),
        ("[Fonts]\nfontname: a.ttf\n", "; x", True),  # a font's data
        ("[Fonts]\nfontname: a.ttf\n", "", False),
        ("[Events]\n; x\n", "PlayResX: 9", True),  # past a line of theirs that is none
    ],
)
def test_a_line_events_reads_none_of_is_read_nowhere_else(
    before: str, line: str, *, is_lost: bool
) -> None:
    head = "[Script Info]\nScriptType: v4.00+\n"
    data = f"{head}{before}[Events]\n{line}\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,a\n"
    read = _read(data)
    at = data.split("\n").index(line) + 1
    why = "another section's under [Events], where libass reads none"
    assert read.notes == (
        (f"1 lines dropped, {why}: the first, {line} on line {at}",) if is_lost else ()
    )
    assert read.title == ""


@pytest.mark.parametrize("line", ["PlayResX: 9", "Style: Default,Impact"])
def test_a_line_of_events_before_any_section_is_kept(line: str) -> None:
    data = f"[Events]\n{line}\n[V4+ Styles]\nStyle: A,Arial\n"
    assert _read(data).header == (line, "[V4+ Styles]", "Style: A,Arial")


def test_a_time_is_of_ascii_digits() -> None:
    """libass: "Bad timestamp", 0."""
    event = "Dialogue: 0,0:00:0\u0661.00,0:00:02.00,Default,,0,0,0,,a\n"
    assert _read(f"[V4+ Styles]\n[Events]\n{event}").cues[0].start == 0
