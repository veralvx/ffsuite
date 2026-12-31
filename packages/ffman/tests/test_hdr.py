"""An ASS script's colours on an HDR picture (subs/hdr.py), rewritten (subs/coded.py)."""

import pytest

from ffman.subs.coded import Levels
from ffman.subs.coded import coded as rewritten
from ffman.subs.hdr import coding

PQ, HLG = "smpte2084", "arib-std-b67"
STYLED = "[V4+ Styles]\n"
MADE = "[Script Info]\nYCbCr Matrix: None\n\n"
EVENTS = "[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,S,,0,0,0,,x\n"


def coded(text: str, transfer: str) -> str:
    """``text`` with its colours as the ``transfer``'s."""
    how = coding(transfer)
    assert how is not None
    return rewritten(text, how)


def planes(colour: Levels) -> Levels:
    """A coding whose black is not 0: green, blue and red turned about, 16 up."""
    red, green, blue = (min(level + 16, 255) for level in colour)
    return green, blue, red


@pytest.mark.parametrize("transfer", [None, "bt709", "unknown"])
def test_a_page_is_as_it_is_on_another_transfer(transfer: str | None) -> None:
    assert coding(transfer) is None


@pytest.mark.parametrize(
    ("transfer", "white", "grey", "dark"),
    [
        # BT.2408's table 1: graphics' white at 58% of PQ, 75% of HLG -- 148 and 191 of 255
        # sRGB's 128 is 0.2159 of white's light: 43.8 nits, PQ's 0.427 (BT.2100's curve by hand)
        (PQ, 0x94, 0x6D, 0x20),
        (HLG, 0xBF, 0x6A, 0x0D),
    ],
)
def test_a_colour_is_as_bright_as_a_page(transfer: str, white: int, grey: int, dark: int) -> None:
    style = f"{STYLED}Style: Cam,F,64,&H00FFFFFF,&H000A8080,&H00000000,&H80000000,-1\n"
    said = f"{STYLED}Style: Cam,F,64,&H00{white:02X}{white:02X}{white:02X},"
    said += f"&H00{dark:02X}{grey:02X}{grey:02X},&H00000000,&H80000000,-1\n"
    assert coded(style, transfer) == said


def test_an_overrides_colours_alone() -> None:
    line = r"Dialogue: 0,a,b,S,,0,0,0,,{\1c&HFFFFFF&\alpha&HFF&\c&HFFFFFF&\t(0,1,\4c&HFF&)}&HFFFFFF {\pos(1,2)}"
    said = r"Dialogue: 0,a,b,S,,0,0,0,,{\1c&H949494&\alpha&HFF&\c&H949494&\t(0,1,\4c&H000094&)}&HFFFFFF {\pos(1,2)}"
    assert coded(line, PQ) == said
    drawn = r"Dialogue: 0,a,b,S,,0,0,0,,\{\1c&HFFFFFF&}"  # a brace drawn, no override
    assert coded(drawn, PQ) == drawn


@pytest.mark.parametrize(
    ("style", "said"),
    [
        ("S,F,64,&HFFFFFF", "S,F,64,&H00949494"),  # no alpha
        ("S,F,64,16777215, &Hff,", "S,F,64,&H00949494, &H00000094,"),  # an SSA's decimal; short
        ("S,F,64,&H80FFFFFF", "S,F,64,&H80949494"),  # a line cut short
        ("&HFFFFFF,F,64,0x00FFFFFF", "&HFFFFFF,F,64,&H00949494"),  # a name is no colour
    ],
)
def test_a_styles_colours_as_libass_reads_them(style: str, said: str) -> None:
    for section in ("[V4+ Styles]\n", "[V4 Styles]\n"):
        assert coded(f"{section}Style: {style}\r\n", PQ) == f"{section}Style: {said}\r\n"


def test_a_styles_colours_by_its_format() -> None:
    head = "[V4+ Styles]\nFormat: PrimaryColour, Name, Fontname\n"
    assert coded(f"{head}Style: &HFFFFFF,&HFFFFFF,F", PQ) == f"{head}Style: &H00949494,&HFFFFFF,F"
    outside = "Style: S,F,64,&HFFFFFF"  # in no styles' section: none to libass
    assert coded(outside, PQ) == outside


def test_a_colon_in_a_field_is_its_own() -> None:
    head = "[V4+ Styles]\n"  # a line's word ends at its first
    assert coded(f"{head}Style: a,b:c,64,&HFFFFFF", PQ) == f"{head}Style: a,b:c,64,&H00949494"
    named = f"{head}Format: Name, a:b, PrimaryColour\n"
    assert coded(f"{named}Style: S,F,&HFFFFFF", PQ) == f"{named}Style: S,F,&H00949494"


def test_an_overrides_colour_as_libass_bounds_it() -> None:
    said = {  # strtoll's, to an int of 32 bits: a drawing's colour measured
        r"\c&H80123456&": r"\c&H949494&",
        r"\c&H1234567890&": r"\c&H949494&",
        r"\c0xFFFFFF": r"\c949494",
        r"\c-1": r"\c949494",
        r"\c&H+FFFFFF": r"\c&H949494",
        r"\c-FFFFFFFFFF": r"\c000000",
        r"\c&H 00FFFF&": r"\c&H 009494&",
        r"\c&H7F000000&": r"\c&H000000&",
    }
    for given, coded_to in said.items():
        assert coded(f"{{{given}}}x", PQ) == f"{{{coded_to}}}x"


@pytest.mark.parametrize("colour", ["HFFFFFF", "&HFFFFFF&", "FFFFFF", "(&HFFFFFF&)", " &&HFFFFFF"])
def test_an_overrides_colour_however_written(colour: str) -> None:
    coded_to = colour.replace("FFFFFF", "949494")
    assert coded(rf"{{\1c{colour}\clip(1,2,3,4)}}x", PQ) == rf"{{\1c{coded_to}\clip(1,2,3,4)}}x"


def test_a_colour_left_unsaid_is_libasss_black() -> None:
    """Said, where a coding's black is another: a field no value has, a colour no Format names."""
    short = f"{STYLED}Style: S,F,64,&H00030201\n{EVENTS}"
    said = f"{STYLED}Style: S,F,64,&H00111312,&H00101010,&H00101010,&H00101010,0,0,0,0,100,100,0,0,"
    said += f"0,0,0,1,0,0,0,0\n{EVENTS}"
    assert rewritten(short, planes) == said
    unnamed = f"{STYLED}Format: Name, PrimaryColour, BackColour\nStyle: S,,&H80000000\n{EVENTS}"
    told = f"{STYLED}Format: Name, PrimaryColour, BackColour,secondarycolour,outlinecolour\n"
    told += f"Style: S,&H00101010,&H80101010,&H00101010,&H00101010\n{EVENTS}"
    assert rewritten(unnamed, planes) == told
    assert coded(unnamed, PQ) == unnamed  # PQ's black is 0


def test_an_ssas_colours_left_unsaid() -> None:
    old = f"[V4 Styles]\nFormat: Name, PrimaryColour\nStyle: S,255\n{EVENTS}"
    said = "[V4 Styles]\nFormat: Name, PrimaryColour,secondarycolour,tertiarycolour,backcolour\n"
    said += f"Style: S,&H00FF1010,&H00101010,&H00101010,&H00101010\n{EVENTS}"
    assert rewritten(old, planes) == said


@pytest.mark.parametrize(
    ("styles", "event"),
    [("", "S"), (f"{STYLED}Style: T,F,64\n\n", "S"), (f"{STYLED}Style: S,F,64\n\n", "Default")],
)
def test_libasss_own_style_is_coded_where_it_is_drawn(styles: str, event: str) -> None:
    """An event of no style the script has, nor a ``Default`` in it: white, else at PQ's peak."""
    drawn = f"{styles}{EVENTS.replace(',S,', f',{event},')}"
    names, _, line = coded(drawn, PQ).partition("\nStyle: ")
    assert names.startswith("[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour,")
    own = "Default,Arial,18,&H00949494,&H00009494,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,3,2"
    assert line == f"{own},20,20,20,1\n\n{drawn}"


@pytest.mark.parametrize(
    "script",
    [
        f"{STYLED}Style: S,F,64\n{EVENTS}",
        f"{STYLED}Style: Default,F,64\n{EVENTS}",  # an event's whose style is not found
        f"{STYLED}Style: *,F,64\n{EVENTS}",  # named none: Default
        f"{STYLED}Style: T,F,64\n",  # none drawn
        "[Script Info]\nDialogue: 0,0:00:00.00,0:00:01.00,S,,0,0,0,,x\n",  # no event
        "[Events]\nDialogue: 0,0:00:00.00\n",  # one cut short: none to libass
        "[Events]\nComment: 0,0:00:00.00,0:00:01.00,S,,0,0,0,,x\n",
    ],
)
def test_libasss_own_style_is_not_told_where_it_is_not_drawn(script: str) -> None:
    assert coded(script, PQ) == script


def test_an_ssas_own_style_is_an_ssas() -> None:
    old = f"[V4 Styles]\nStyle: T,F,64\n{EVENTS}"
    said = coded(old, PQ)
    assert said.startswith("[V4 Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour,")
    line = "Default,Arial,18,&H00949494,&H00009494,&H00000000,&H80000000,0,0,1,2,3,2,20,20,20,0,1"
    assert said.endswith(f"AlphaLevel, Encoding\nStyle: {line}\n\n{old}")


def test_a_scripts_own_matrix_is_not_told() -> None:
    """ffmpeg draws by it, and by its range, on the picture's codes too."""
    head = "[Script Info]\n \tYCbCr Matrix: TV.601\r\nPlayResX: 5\n"
    styled = f"{STYLED}Style: S,F,64,&H0,&H0,&H0,&H0\n{EVENTS}"
    same = rewritten(f"{head}{styled}", lambda colour: colour, own_matrix=True)
    assert same == f"{MADE}[Script Info]\nPlayResX: 5\n{styled.replace('&H0', '&H00000000')}"
    assert "TV.601" in rewritten(f"{head}{styled}", lambda colour: colour)


def test_an_event_of_no_style_field_is_drawn_in_libasss_own() -> None:
    """Its first, whatever the script's own ``Default``: by a name the script has not."""
    events = "[Events]\nFormat: Layer, Start, End, Text\n"
    drawn = "Dialogue: 0,0:00:00.00,0:00:01.00,a, b\nComment: 0,0:00:00.00,0:00:01.00,c\n"
    own = f"{STYLED}Style: Default,F,64\nStyle: Default_,F,64\n"
    said = coded(own + events + drawn, PQ)
    assert "\nStyle: Default__,Arial,18,&H00949494," in said
    named = drawn.replace(": 0,", ": Default__, 0,")
    assert said.endswith(f"{own}{events.replace('Format:', 'Format: Style,')}{named}")


def test_what_is_past_a_styles_format_is_no_colour() -> None:
    """libass passes over it; not the colour a Format is made to name."""
    text = f"[V4+ Styles]\nFormat: Name, Fontname\nStyle: S,F,&HFFFFFF,&HFFFFFF\n{EVENTS}"
    said = rewritten(text, planes)
    assert "Style: S,F,&H00101010,&H00101010,&H00101010,&H00101010\n" in said


@pytest.mark.parametrize(
    ("tag", "said"),
    [
        (r"\c&H&", r"\c&H&101010"),  # no number is libass's black
        (r"\1c&", r"\1c&101010"),
        (r"\c & ", r"\c &101010"),  # a blank after it would end it
        (r"\c& red", r"\c&101010red"),
        (r"\c#00FF00", r"\c101010#00FF00"),
        (r"\3cred", r"\3c101010red"),
        (r"\1clip", r"\1c101010lip"),
        (r"\t(\c&H&)", r"\t(\c&H&101010)"),
        (r"\c", r"\c"),  # nothing: the style's own
        (r"\c \b1", r"\c \b1"),
        (r"\t(\2c)", r"\t(\2c)"),
        (r"\clip(m 0 0)", r"\clip(m 0 0)"),
    ],
)
def test_a_colour_of_no_number(tag: str, said: str) -> None:
    line = f"[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{{{tag}}}x\n"
    assert rewritten(line, planes).endswith(f",{{{said}}}x\n")
    assert coded(line, PQ).endswith(f",{{{tag}}}x\n")  # PQ's black is 0


def test_events_before_their_styles_are_drawn_in_libasss_own() -> None:
    """An event's style is looked for as it is read: one said after it is not found."""
    script = f"{EVENTS}{STYLED}Style: Default,F,64\n"
    said = coded(script, PQ)
    assert said.startswith("[V4+ Styles]\nFormat: Name,")
    assert "\nStyle: Default,Arial,18,&H00949494," in said
    assert said.endswith(f"\n\n{script}")
    mixed = f"{EVENTS}Format: Start, End, Text\nDialogue: 0:00:00.00,0:00:01.00,b\n"
    both = coded(f"{mixed}{STYLED}Style: Default,F,64\n", PQ)
    assert both.count("\nStyle: Default,Arial,") == 1
    assert both.count("\nStyle: Default_,Arial,") == 1
    assert "\nDialogue: Default_, 0:00:00.00," in both
    after = coded(f"{mixed}{EVENTS.replace('Dialogue', 'Format: Style, Text\nDialogue')}", PQ)
    assert after.count("\nStyle: Default,Arial,") == 1  # though a later Format names a style
    named = coded(f"{STYLED}Style: S,F,64\n{mixed}Format: Style, Text\nDialogue: S,x\n", PQ)
    assert named.count("\nStyle: Default,Arial,") == 1


def test_a_blank_before_a_colours_number_is_kept() -> None:
    line = r"Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\c& 030201}x"
    assert rewritten(f"[Events]\n{line}\n", planes).endswith(r"{\c& 111312}x" + "\n")
