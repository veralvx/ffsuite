"""An ASS script's colours on an HDR picture (subs/hdr.py)."""

import pytest

from ffman.subs.hdr import coded

PQ, HLG = "smpte2084", "arib-std-b67"
STYLED = "[V4+ Styles]\n"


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
