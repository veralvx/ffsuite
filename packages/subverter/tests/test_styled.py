r"""A text of each markup in the one form every writer takes: ``subverter.styled``.

An ASS's as libass 0.17.5 draws it (``ass_parse.c``), a SubRip's as ffmpeg 9.0's decoder and libass
do (``htmlsubtitles.c``), a WebVTT's as the W3C parses it. ``test_proofs.py`` holds them to pixels.
"""

from dataclasses import replace
from fractions import Fraction

import pytest
import subverter
from subverter import drawn, script
from subverter.styled import Look, Run, Styled, styler

_ASS = (
    "[Script Info]\nWrapStyle: {wrap}\n[V4+ Styles]\n"
    "Style: Main,Verdana,40,&H00FFFFFF,0,0,0,0,0,0,0,100,100,0,0,1,2,2,2,9,9,9,1\n"
    "Style: Sign,@Arial,60,&H8000FFFF,0,0,0,-1,1,1,1,100,100,0,0,1,2,2,8,9,9,9,1\n"
    "Style: odd,Verdana,0,255,0,0,0,0,0,0,0,100,100,0,0,1,2,2,12,9,9,9,1\n"
    "Style: *Default,Impact\n"
    "[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,a\n"
    "Dialogue: 0,0:00:01.00,0:00:02.00,Main,,0,0,0,,b\n"
    "Dialogue: {event},{text}\n"
)
_B = Look(bold=True)
_BI = Look(bold=True, italic=True)
_RED = Look(colour="#ff0000")
_BOB = Look(voice="Bob")
_SIGN = Look(
    bold=True,
    italic=True,
    underline=True,
    strike=True,
    colour="#ffff00",
    font="Arial",
    size=Fraction(3, 2),
)


def _styled(fmt: str, text: str) -> Styled:
    """The form of a file's last cue."""
    reading = subverter.read(fmt, text.encode(), f"a.{fmt}")
    return styler(reading)(reading.cues[-1])


def _ass(text: str, style: str = "Main", wrap: int = 0) -> Styled:
    event = f"0,0:00:01.00,0:00:02.00,{style},,0,0,0,"
    return _styled("ass", _ASS.format(event=event, text=text, wrap=wrap))


def _srt(text: str) -> Styled:
    return _styled("srt", f"1\n00:00:01,000 --> 00:00:02,000\n{text}\n")


def _vtt(text: str, settings: str = "", header: str = "") -> Styled:
    return _styled("vtt", f"WEBVTT\n\n{header}00:01.000 --> 00:02.000 {settings}\n{text}\n")


@pytest.mark.parametrize(
    ("tags", "look"),
    [
        (r"\b1\i1\u1\s1", Look(bold=True, italic=True, underline=True, strike=True)),
        (r"\b1\b0\i1\i\u1\u2", Look()),  # none, or one libass takes for none: the style's
        (r"\b599", Look()),
        (r"\b600", Look(bold=True)),
        (r"\b1\b99", Look()),  # below 100, no weight: the style's
        (r"\b1\b100", Look()),
        (r"\c&H0000FF&", Look(colour="#ff0000")),
        (r"\1c&HFF00&", Look(colour="#00ff00")),
        (r"\c&H0000FF&\c", Look()),
        (r"\c&H0000FF&\c&HFFFFFF&", Look()),  # white, none
        (r"\cjunk", Look(colour="#000000")),
        (r"\c&H7F0000FF&", Look(colour="#ff0000")),
        (r"\c&H800000FF&", Look()),  # past an int's 32 bits: 7FFFFFFF, white (measured)
        (r"\fnImpact", Look(font="Impact")),
        (r"\fn@Impact", Look(font="Impact")),
        (r"\fnVerdana", Look()),
        (r"\fnImpact\fn", Look()),
        (r"\fnImpact\fn0", Look()),
        (r"\fs60", Look(size=Fraction(3, 2))),
        (r"\fs(60)", Look(size=Fraction(3, 2))),
        (r"\fs42.5", Look(size=Fraction(17, 16))),
        (r"\fs60\fs+5", Look(size=Fraction(9, 4))),
        (r"\fs60\fs-5", Look(size=Fraction(3, 4))),
        (r"\fs60\fs-10", Look()),  # none left: the style's
        (r"\fs60\fs0", Look()),
        (r"\fs60\fs", Look()),
        (r"\fs60\fs.", Look()),
        (r"\rSign", _SIGN),
        (r"\rnope\i1", Look(italic=True)),
        (r"\rSign\b0", replace(_SIGN, bold=False)),
        (r"\rSign\b100", replace(_SIGN, bold=False)),  # a weight of its own, light
        (r"\fnXaX", Look(font="XaX")),
        ("\\fn \tA\u00a0B \t", Look(font="A\u00a0B")),  # a blank is a space or a tab
        (r"\r Sign", Look()),  # but none is skipped before a style's name, nor a colour's "&"
        (r"\c &HFF&", Look(colour="#000000")),
        (r"\c FF", Look(colour="#ff0000")),
        (r"\c0x0000FF", Look(colour="#ff0000")),
        (r"\c&HFF&\c-1", Look()),
        (r"\c-FFFF01", Look(colour="#ff0000")),
        (r"\fs4e1\fs8E+1", Look(size=Fraction(2))),
        (r"\fs800e-1", Look(size=Fraction(2))),
        (r"\fs80\fs +5", Look(size=Fraction(1, 8))),  # its sign first, or no tenths
        (r"\fs80\fs -5", Look()),
        (r"\fs(80,1)", Look(size=Fraction(2))),
        (r"\fs80\fs( )80", Look()),  # past its parentheses, nothing
        ("\\fn\u00a0A\u00a0", Look(font="\u00a0A\u00a0")),
        ("\\fn( \u00a0A\u00a0 )", Look(font="\u00a0A\u00a0")),
        (r"\fn(A,B)", Look(font="A")),
        (r"\fnA\fn 0", Look()),
        ("\\fnA\\fn\u00a00", Look(font="\u00a00")),
        (r"\foo(\b1)\xyz", Look()),  # an unknown tag's parentheses are its own
        (r"\(\b1)", Look(bold=True)),  # but none's
        (r"\b1\\", Look(bold=True)),
        (r"\fs9e999", Look(size=Fraction(1000))),  # its bounds
        (r"\fs1e-99", Look(size=Fraction(1, 1000))),
        (r"\rSign\b0\b", _SIGN),  # the style's: the one \r went to
        (r"\rSign\fs10\fs\fnX\fn\c&H1&\c", _SIGN),
        (r"\rSign\r", Look()),
        (r"junk \ i1 junk", Look(italic=True)),  # blanks before a name; what is no tag passed
        (r"\i1junk", Look(italic=True)),
        (r"\i1(0)", Look()),  # its value the parentheses'
    ],
)
def test_an_asss_tags_are_the_look_of_what_follows(tags: str, look: Look) -> None:
    assert _ass(f"a{{{tags}}}b").runs == (
        (Run("ab"),) if look == Look() else (Run("a"), Run("b", look))
    )


@pytest.mark.parametrize(
    ("style", "look", "place"),
    [
        ("Main", Look(), 2),
        ("Sign", _SIGN, 8),
        ("*Sign", _SIGN, 8),
        ("odd", Look(colour="#ff0000"), 9),  # no size of its own; a place past 9, the top's
        # each field its own, or none: black, and bottom left
        ("DEFAULT", Look(colour="#000000", font="Impact"), 1),
        ("nope", Look(colour="#000000", font="Impact"), 1),
    ],
)
def test_an_events_look_is_its_styles_against_the_one_most_have(
    style: str, look: Look, place: int
) -> None:
    left = ("\\1a",) if look == _SIGN else ()  # its colour's transparency
    assert _ass("a", style) == Styled((Run("a", look),), place, left)


@pytest.mark.parametrize(
    ("colour", "alpha", "left"),
    [("&H80FFFFFF", "0", ()), ("16777215", "128", ("\\1a",)), ("255", "-1", ())],
)
def test_an_ssa_styles_transparency_is_its_alpha_level(
    colour: str, alpha: str, left: tuple[str, ...]
) -> None:
    head = f"[V4 Styles]\nStyle: Main,Arial,20,{colour},0,0,0,0,0,1,1,1,2,0,0,0,{alpha},0\n"
    event = "Dialogue: Marked=0,0:00:01.00,0:00:02.00,Main,,0,0,0,,a\n"
    reading = subverter.read("ssa", f"{head}[Events]\n{event}".encode(), "a.ssa")
    assert styler(reading)(reading.cues[0]).left == left


@pytest.mark.parametrize(
    ("text", "place"),
    [
        (r"{\an8}{\an5}a", 8),  # the first alone
        (r"{\a6}{\an5}a", 8),
        (r"{\an0}a{\an5}", 2),
        (r"{\a5}a", 7),
        (r"{\a10}a", 5),
        (r"{\a4}a", 7),
        (r"{\a12}a", 2),
        (r"{\an}a", 2),
    ],
)
def test_an_asss_place_is_its_first_tags(text: str, place: int) -> None:
    assert _ass(text) == Styled((Run("a"),), place)


def test_a_place_libass_knows_not_is_the_styles() -> None:
    assert _ass(r"{\an12}a", "Sign").place == 8


@pytest.mark.parametrize(
    ("text", "wrap", "said"),
    [
        (r"a\Nb\nc\hd\{\}\x", 0, "a\nb c\u00a0d{}\\x"),
        (r"a\nb", 2, "a\nb"),
        (r"a\nb", 1, "a b"),
        (r"{\q2}a\nb{\q0}\nc", 0, "a\nb c"),
        (r"{\q0}a\nb{\q}\nc{\q0\q4}\nd", 2, "a b\nc\nd"),  # none, the script's
        (r"a{\p1}m 0 0{\p0}b", 0, "ab"),
        (r"{\b1}h{\b0}n", 0, "hn"),  # letters, no escapes'
        ("a\u00a0", 0, "a\u00a0"),
        ("a \t b \\N  \\N c ", 0, "a   b\nc"),  # a line's ends, and an empty line, not laid out
        (r"\N \N", 0, ""),
    ],
)
def test_an_asss_text_is_its_characters_drawn(text: str, wrap: int, said: str) -> None:
    found = _ass(text, wrap=wrap)
    assert "".join(run.text for run in found.runs) == said
    assert "\\q" not in found.left


def test_what_the_form_does_not_hold_is_named_once() -> None:
    text = r"{\pos(1,2)\p1\k20\t(0,9,\fs9\i1)}m 0 0{\p0\k30\bord2\fscx90\1a&H1&}a{\p1\p0}"
    assert _ass(text) == Styled(
        (Run("a", Look(italic=True)),),
        2,
        (r"\pos", r"\p", r"\k", r"\t", r"\bord", r"\fscx", r"\1a"),
    )


def test_a_tags_value_is_to_the_next_tag() -> None:
    # a ")" is of a name, as libass has it, but the one that ends a \t
    plain, big = _ass(r"{\rSign)}a{\t(\rSign)}b").runs
    assert (plain, big.text, big.look.underline) == (Run("a"), "b", True)


@pytest.mark.parametrize(
    ("text", "runs"),
    [
        # libass moves no such tag: at once; a colour or a size it does, named alone
        (r"{\t(0,9,\b1\c&HFF&\fs9)}a", (Run("a", Look(bold=True)),)),
        (r"{\t(\p1)}m 0 0{\t(\p0)}a", (Run("a"),)),
        # a \t's own end is the first ")", what follows none of it
        (r"{\t(\clip(1,2)\c&HFF&)}a", (Run("a", Look(colour="#ff0000")),)),
        (r"{\t(\frz9)\c&HFF&}a", (Run("a", Look(colour="#ff0000")),)),
        (r"{\t(\t(\i1)\c&HFF&)}a", (Run("a", Look(italic=True, colour="#ff0000")),)),
        (r"{\t(0,9)\c&HFF&}a", (Run("a", Look(colour="#ff0000")),)),
    ],
)
def test_a_move_has_at_once_what_none_moves(text: str, runs: tuple[Run, ...]) -> None:
    found = _ass(text)
    assert (found.runs, "\\t" in found.left) == (runs, True)


@pytest.mark.parametrize(
    ("event", "left"),
    [
        ("0,0:00:01.00,0:00:02.00,Main,,0,0,0,", ()),
        ("3,0:00:01.00,0:00:02.00,Main,,0,0,0,", ("layer",)),
        ("0,0:00:01.00,0:00:02.00,Main,,0,4,0,Banner;5", ("margins", "effect")),
    ],
)
def test_an_events_own_fields_are_named(event: str, left: tuple[str, ...]) -> None:
    assert _styled("ass", _ASS.format(event=event, text="a", wrap=0)).left == left


@pytest.mark.parametrize(
    ("place", "keypad"),
    [
        (1, 1),
        (2, 2),
        (3, 3),
        (5, 7),
        (6, 8),
        (7, 9),
        (9, 4),
        (10, 5),
        (11, 6),
        (4, 6),
        (8, 3),
        (0, 1),
        (12, 1),
        (15, 3),
        (-1, 3),
        (-5, 6),
    ],
)
def test_an_ssas_place_is_its_own_numbers(place: int, keypad: int) -> None:
    script = (
        f"[V4 Styles]\nStyle: Main,Arial,20,255,0,0,0,0,0,1,1,1,{place}\n"
        "[Events]\nDialogue: Marked=0,0:00:01.00,0:00:02.00,Main,,0,0,0,,a"
    )
    assert _styled("ssa", script) == Styled((Run("a", Look(colour="#ff0000")),), keypad)


def test_a_script_without_styles_or_events_is_libasss_default() -> None:
    script = "[Script Info]\nScriptType: v4.00+\n[Events]\nFormat: Text\nDialogue: {\\fs36}a"
    assert _styled("ass", script).runs == (Run("a", Look(size=Fraction(2))),)
    comment = script.replace("Dialogue", "Comment")
    assert styler(subverter.read("ass", comment.encode(), "a.ass"))(
        subverter.Cue(0, 1, "b")
    ) == Styled((Run("b"),))


def test_a_subrips_look_is_against_ffmpegs_own_size() -> None:
    text = '{\\an8}<b>a</b>\n<font color="#ffffff" size=24>b\\hc</font> <u>d'
    assert _srt(text) == Styled(
        (
            Run("a", Look(bold=True)),
            Run("\n"),
            Run("b\u00a0c", Look(size=Fraction(3, 2))),
            Run(" "),
            Run("d", Look(underline=True)),
        ),
        8,
    )


def test_a_subrips_coordinates_are_named() -> None:
    found = _styled("srt", "1\n00:00:01,000 --> 00:00:02,000  X1:1 X2:2\na\n")
    assert found == Styled((Run("a"),), 2, ("X1:",))


@pytest.mark.parametrize(
    ("text", "runs"),
    [
        ("a <b>b <i>c</i></b> d", (Run("a "), Run("b ", _B), Run("c", _BI), Run(" d"))),
        ("<u>a", (Run("a", Look(underline=True)),)),
        ("<b>a</i>b</b>c", (Run("ab", _B), Run("c"))),  # an end tag of another: passed
        ("<b>a</>b</b >c", (Run("abc", _B),)),  # an end tag's name, to its >
        ("</>a", (Run("a"),)),  # nor of none
        ("<v.loud  Bob &amp;\tAl>a</v>b", (Run("a", Look(voice="Bob & Al")), Run("b"))),
        ("<ruby>a<rt>b</ruby>c", (Run("abc"),)),  # its rt ended with it
        ("<ruby><rt>a</rt>b</ruby>c</rt>", (Run("abc"),)),
        ("<rt.red>a</rt>b", (Run("ab"),)),  # outside a ruby, no tag
        ("<ruby>a<rt.red>b</rt>c</ruby>", (Run("a"), Run("b", _RED), Run("c"))),
        (
            "<b><ruby.red>a<rt>b</ruby>c</b>d",
            (Run("ab", replace(_RED, bold=True)), Run("c", _B), Run("d")),
        ),
        ("<ruby.red>a</b></ruby>b", (Run("a", _RED), Run("b"))),
        ("<ruby.red>a<rt></ruby>b", (Run("a", _RED), Run("b"))),
        ("a<v>b", (Run("ab"),)),  # said by none
        ("a &lt;b> <x>c</x> <", (Run("a <b> c"),)),
        (
            "<c.red.x>a<c.blue>b</c></c>c",
            (Run("a", Look(colour="#ff0000")), Run("b", Look(colour="#0000ff")), Run("c")),
        ),
        ("<c.white>a</c>", (Run("a"),)),
        ("<b.lime>a", (Run("a", Look(bold=True, colour="#00ff00")),)),
        ("a\t<i\nx>b", (Run("a "), Run("b", Look(italic=True)))),
    ],
)
def test_a_webvtts_tags_are_the_w3cs_nodes(text: str, runs: tuple[Run, ...]) -> None:
    assert _vtt(text).runs == runs


_SHEET = """STYLE
/* ::cue(.a) { color: red } */
::cue { font-style: italic; color: }
::cue(.a), ::cue( c.b ) { COLOR : Yellow; font-weight: 600 }
::cue(.b){font-size:150%;text-decoration:underline line-through;font-family:"A B", serif}
::cue(.d) { font-size: 2em; font-weight: normal; font-style: normal; font-size: 12px }
::cue(.e) { text-decoration-line: none }
::cue(.red) { font-weight: bold }
::cue(b), video::cue(.a) { color: blue }

"""


@pytest.mark.parametrize(
    ("text", "look"),
    [
        ("a", Look(italic=True)),
        ("<c.a>a", Look(italic=True, bold=True, colour="#ffff00")),
        (
            "<c.b>a",
            Look(
                bold=True,
                italic=True,
                underline=True,
                strike=True,
                colour="#ffff00",
                font="A B",
                size=Fraction(3, 2),
            ),
        ),
        ("<b><c.d>a", Look(size=Fraction(2), colour="#0000ff")),
        ("<c.d><c.d>a", Look(size=Fraction(4))),  # a size of its parent's
        ("<u><c.e>a", Look(italic=True, underline=True)),  # a parent's line goes on under it
        ("<c.red>a", Look(italic=True, bold=True, colour="#ff0000")),
        (
            "<c.b.e>a",  # a tag's own line is the later rule's
            Look(
                bold=True,
                italic=True,
                colour="#ffff00",
                font="A B",
                size=Fraction(3, 2),
            ),
        ),
    ],
)
def test_a_webvtts_classes_are_drawn_by_its_rules(text: str, look: Look) -> None:
    assert _vtt(text, header=_SHEET) == Styled((Run("a", look),))


def test_a_sheet_in_the_signatures_block_is_none() -> None:
    # "collect a WebVTT block", its "in header" flag set
    sheet = "STYLE\n::cue { color: red }\n\n"
    text = f"WEBVTT\n{sheet}00:01.000 --> 00:02.000\na\n"
    assert _styled("vtt", text) == Styled((Run("a"),))
    assert _styled("vtt", text.replace("\n", "\nx\n", 1)) == Styled((Run("a"),))


def test_a_webvtts_other_blocks_rule_nothing() -> None:
    region = "REGION\n::cue { color: red }\n\n"
    assert _vtt("a", header=region) == Styled((Run("a"),))
    # nor do they stop the sheets after them
    lime = "STYLE\n::cue { color: lime }\n\n"
    assert _vtt("a", header=region + lime) == Styled((Run("a", Look(colour="#00ff00")),))


@pytest.mark.parametrize(
    ("rule", "look"),
    [
        ('font-family: "A:B"', Look(font="A:B")),
        ("font-style: Oblique", Look(italic=True)),
        ("text-decoration-line: underline line-through", Look(underline=True, strike=True)),
        ("top: 1px; color: red", Look(colour="#ff0000")),
        ("color: red !important; color: lime", Look(colour="#ff0000")),
        ("color: red ! IMPORTANT; color: lime!important", Look(colour="#00ff00")),
        ("color: red; color: lime !x; color: foo", Look(colour="#ff0000")),
        ("font-weight: bold; font-weight: foo; font-weight: 1001", Look(bold=True)),
        ("font-weight: 600", Look(bold=True)),
        ("font-weight: 599", Look()),
        ("font-weight: 1000", Look(bold=True)),
        ("font-weight: bold; font-weight: lighter", Look()),
        ("font-weight: bolder", Look(bold=True)),
        ("font-style: italic; font-style: foo", Look(italic=True)),
        ("font-style: italic; font-style: normal", Look()),
        ("font-size: 0%", Look(size=Fraction(1, 1000))),
        (f"font-family: {'A' * 80}", Look(font="A" * 80)),
        (f"font-family: {'A' * 81}", Look()),  # no tag could hold it
    ],
)
def test_a_webvtts_rules_declarations(rule: str, look: Look) -> None:
    assert _vtt("a", header=f"STYLE\n::cue {{ {rule} }}\n\n") == Styled((Run("a", look),))


@pytest.mark.parametrize(
    ("settings", "place", "left"),
    [
        ("", 2, ()),
        ("align:start", 1, ()),
        ("align:left", 1, ()),
        ("align:end", 3, ()),
        ("align:right", 3, ()),
        ("align:center", 2, ()),
        ("line:0", 8, ()),
        ("line:50%", 5, ()),
        ("line:0 align:left", 7, ()),
        ("line:4", 8, ("line:",)),
        ("line:4.9", 8, ("line:",)),
        ("line:5", 5, ("line:",)),  # a third of the frame's fifteen lines
        ("line:10", 2, ("line:",)),
        ("line:-1", 2, ()),
        ("line:-6", 5, ("line:",)),
        ("line:-11", 8, ("line:",)),
        ("line:33%", 8, ("line:",)),
        ("line:50%,center", 5, ("line:",)),
        ("line:66.7% align:end", 3, ("line:",)),
        ("line:x", 2, ("line:",)),
        ("line:0 line:-5% line:101%", 8, ()),  # no percentage: the setting ignored (W3C)
        ("line:-5% align:left", 1, ()),
        ("line:0%", 8, ()),
        ("line:0.5%", 8, ("line:",)),
        ("line:100%", 2, ("line:",)),
        ("position:9% line:0", 8, ("position:",)),
        ("position:9% line:1", 8, ("position:", "line:")),
        ("align:left align:bogus", 1, ()),
        ("region:a:b", 2, ("region:",)),
        (
            "vertical:rl position:10% size:50% region:r",
            2,
            ("vertical:", "position:", "size:", "region:"),
        ),
    ],
)
def test_a_webvtts_settings_are_its_place(settings: str, place: int, left: tuple[str, ...]) -> None:
    assert _vtt("a", settings) == Styled((Run("a"),), place, left)


def test_a_webvtts_markup_left_is_named_once() -> None:
    assert _vtt("<x>a").left == ()
    assert _vtt("a<1:00:00.000>b").left == ("<time>",)
    text = "<lang en>a</lang><ruby>b</ruby><00:01.500><00:01.700><c.x.x>c</c>"
    assert _vtt(text, "size:9%") == Styled(
        (Run("abc"),), 2, ("<lang>", "<ruby>", "<time>", ".x", "size:")
    )


def test_the_other_markups_are_plain() -> None:
    assert _styled("lrc", "[00:01.00]<00:01.00>a <b>{\\N\n") == Styled(
        (Run("a <b>{\\N"),), 2, ("<mm:ss.xx>",)
    )
    assert _styled("lrc", "[00:01.00]a\n") == Styled((Run("a"),))
    assert _styled("csv", "0,1,<b>&amp;\\N") == Styled((Run("<b>&amp;\\N"),))


def test_a_speaker_is_its_cues_voice_its_lead_off_the_text() -> None:
    assert _styled("csv", "start,end,speaker,text\n0,1,S1, hi\n") == Styled(
        (Run("hi", Look(voice="S1")),), lead="(speaker S1)"
    )


def test_an_events_name_is_no_markup() -> None:
    script = "[Script Info]\nScriptType: v4.00+\n[Events]\nFormat: Start, End, Name, Text\n"
    script += "Dialogue: 0:00:01.00,0:00:02.00,{x}Al,a\n"
    read = subverter.read("ass", script.encode(), "a.ass")
    assert styler(read)(read.cues[0]).runs == (Run("a", Look(voice="{x}Al")),)


def test_a_drawing_ended_with_none_begun_is_not_named() -> None:
    assert _ass(r"{\p0}a") == Styled((Run("a"),))


def test_the_style_most_events_have_is_the_files_own() -> None:
    # by their count, not their names nor their order; one of no size, libass's
    head = "[V4+ Styles]\nStyle: B,Impact,40\nStyle: Xa,Verdana,0\nStyle: C,Arial,9\n[Events]\n"
    event = "Dialogue: 0,0:00:01.00,0:00:02.00,{},,0,0,0,,a\n"
    script = head + "".join(event.format(name) for name in ("B", "*Xa", "Xa", "C"))
    read = subverter.read("ass", script.encode(), "a.ass")
    assert [styler(read)(cue).runs[0].look for cue in read.cues] == [
        Look(colour="#000000", font="Impact", size=Fraction(40, 18)),
        Look(colour="#000000"),
        Look(colour="#000000"),
        Look(colour="#000000", font="Arial", size=Fraction(1, 2)),
    ]


def test_a_style_of_no_name_is_the_default() -> None:
    script = (
        "[V4+ Styles]\nFormat: Fontname, Italic\nStyle: Impact,1\nFormat: Name, Fontname\n"
        "Style: X,Verdana\nStyle: Y,Verdana\n"
        "[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,X,,0,0,0,,{\\r}a{\\rnone}b\n"
        "Dialogue: 0,0:00:01.00,0:00:02.00,X,,0,0,0,,a\nDialogue: 0,0:00:01.00,0:00:02.00,,,0,0,0,,a"
    )
    assert _styled("ass", script).runs == (
        Run("a", Look(colour="#000000", font="Impact", italic=True)),
    )


def test_a_carriage_return_is_a_line_break_one_before_an_lf_none() -> None:
    read = subverter.Reading("t", has_words=False, cues=(), markup=subverter.Markup.PLAIN)
    assert styler(read)(subverter.Cue(0, 1, "a\rb\r\nc")).runs == (Run("a\nb\nc"),)


@pytest.mark.parametrize(
    ("sheet", "text", "colour"),
    [
        # the later rule's, whatever the order of a tag's classes and whichever selector is longer
        ("::cue(.b){color:red} ::cue(.a){color:lime}", "<c.a.b>", "#00ff00"),
        ("::cue(c.a){color:red} ::cue(*){color:lime}", "<c.a>", "#00ff00"),
        ("::cue(.a){color:red}", "<c.a.yellow>", "#ff0000"),  # above the W3C's own
        ("::cue(b){color:red}", "<b>", "#ff0000"),
        ("::cue(b){color:red}", "<i>", ""),
        ("::cue(b.a){color:red}", "<i.a>", ""),
        ("::cue(b.a){color:red}", "<b.a>", "#ff0000"),
        ("::cue(*.a){color:red}", "<i.a>", "#ff0000"),
        ("::cue(*){color:red}", "<i>", "#ff0000"),
        ("::cue(*){color:red}", "", ""),  # the text itself no tag's
        ("::cue(i, .a), ::cue( .b ){color:red}", "<c.a>", "#ff0000"),
        ("::cue(i, .a), ::cue( .b ){color:red}", "<c.b>", "#ff0000"),
        ("::cue(i, .a), ::cue( .b ){color:red}", "<i>", "#ff0000"),
        ("x, ::cue(.a){color:red}", "<c.a>", "#ff0000"),
        ("::cue(.a){color:lime} ::cue, ::cue(.a){color:red}", "<c.a>", "#ff0000"),
        ("::CUE(.a){color:red", "<c.a>", "#ff0000"),  # its sheet's end ends it
        ("::cue(){color:red}", "<c>", ""),
        ("::cue(.a.b), ::cue(v[voice=A]){color:red}", "<c.a.b>", ""),  # not read
        ("@media x { ::cue(.a){color:red} }", "<c.a>", "#ff0000"),
    ],
)
def test_a_webvtts_rules_cascade(sheet: str, text: str, colour: str) -> None:
    ((_, look),) = _vtt(f"{text}a", header=f"STYLE\n{sheet}\n\n").runs
    assert look.colour == colour


def test_a_class_no_rule_is_of_is_named() -> None:
    header = "STYLE\n::cue(b.x), ::cue(.y) { color: red }\n\n"
    assert _vtt("<b.x>a<i.x.y>b", header=header).left == (".x",)


def test_a_size_nested_without_end_is_bounded() -> None:
    header = "STYLE\n::cue(.a) { font-size: 999999999% }\n\n"
    ((_, look),) = _vtt("<c.a>" * 2000 + "x", header=header).runs
    assert look.size == 1000
    ((_, look),) = _ass("{" + r"\fs+9" * 2000 + "}x").runs
    assert look.size == 1000
    # as near as a part in a million
    ((_, look),) = _ass(r"{\fs13.3333333}x").runs
    assert look.size == Fraction(1, 3)


def test_a_font_no_format_could_name_is_named_left() -> None:
    long = "\u00e9" * 41  # 82 bytes
    assert _ass(f"{{\\fn{long}}}x") == Styled((Run("x"),), 2, ("\\fn",))
    assert _ass(f"{{\\pos(1,2)\\fn{long}}}x").left == ("\\pos", "\\fn")
    assert _ass(r"{\fnA<B>;C}x") == Styled((Run("x", Look(font="ABC")),))


@pytest.mark.parametrize(
    ("text", "runs"),
    [
        ("<v Bob>Hi</v>\n<v Bob>there</v>", (Run("Hi\nthere", _BOB),)),
        ("<v Bob>Hi</v> <v Ann>yo</v>", (Run("Hi ", _BOB), Run("yo", Look(voice="Ann")))),
        ("<v Bob>Hi</v> all", (Run("Hi", _BOB), Run(" all"))),
        ("\u00a0<v Bob>Hi</v>", (Run("\u00a0"), Run("Hi", _BOB))),  # none before it
    ],
)
def test_a_blank_between_a_speakers_words_is_theirs(text: str, runs: tuple[Run, ...]) -> None:
    assert _vtt(text).runs == runs


@pytest.mark.parametrize(
    ("align", "text", "place"),
    [
        ("start", "Hello {hebrew}", 1),
        ("end", "Hello", 3),
        ("start", "123 {hebrew} Hello", 3),  # a digit is not strong
        ("end", "مرحبا", 1),
        ("left", "{hebrew}", 1),
        ("right", "{hebrew}", 3),
        ("center", "{hebrew}", 2),
        ("start", "\u2067{hebrew}\u2069 Hello", 1),  # an isolate gives its line no direction
        ("start", "\u2067{hebrew}", 1),
        ("start", "\u2067\u2066a\u2069 {hebrew}\u2069 Hello", 1),  # nested, each to its own end
        ("start", "\u2067\u2066a\u2069\u2069 {hebrew}", 3),
        ("start", "\u2068a\u2069 {hebrew}", 3),
        ("start", "<b>1</b>{hebrew}", 3),
        ("start", "\u2066a\u2069\u2069 {hebrew}", 3),  # an end of none
        ("start", "\u2067a\n{hebrew}", 3),  # one unended ends with its line
        ("start", "\u2067a\u2066b\n\u2069{hebrew}", 3),
        ("start", "123", 1),
    ],
)
def test_a_start_is_where_its_text_begins(align: str, text: str, place: int) -> None:
    """W3C: "left for English, right for Hebrew"."""
    assert _vtt(text.format(hebrew="שלום"), f"align:{align}").place == place


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # ffmpeg's decoder drops a block its tag begins, {\p0}: not one with a text before it
        (r"a{x\p1}m 0 0 l 9 0{x\p0}b", "ab"),
        (r"a{x\p1}m 0 0 l 9 0{\p0}b", "a"),
        (r"a{x\p(1)}m 0 0{x\p(0)}b", "ab"),
        (r"{x\q2}a\nb", "a\nb"),
        (r"{x\q2\q}a\nb", "a b"),
        (r"{x\q(2)}a\nb{x\q9}\nc", "a\nb c"),  # of no such style: the script's own
    ],
)
def test_a_subrips_text_is_what_libass_draws_of_it(text: str, said: str) -> None:
    assert drawn(text).text == said
    assert "".join(run.text for run in _srt(text).runs) == said


def test_a_blocks_tags_are_each_from_its_backslash_to_the_nexts() -> None:
    block = r"x\b(1) y\t(0,9,\i1)\foo\r Sign \p1"
    assert [(t.name, t.value, t.moved, block[t.start : t.end]) for t in script.tags(block)] == [
        ("b", "1", False, r"\b(1) y"),
        ("t", "", False, r"\t(0,9,"),
        ("i", "1", True, r"\i1)"),
        ("r", " Sign", False, r"\r Sign "),
        ("p", "1", False, r"\p1"),
    ]


def test_a_lead_names_its_speaker_by_its_last_word() -> None:
    read = subverter.read("csv", b'start,end,speaker,text\n0,1000,"r ","hi"\n', "a.csv")
    assert styler(read)(read.cues[0]).lead == "(speaker r)"
