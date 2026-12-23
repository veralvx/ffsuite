"""An ASS script's colours on an HDR picture (subs/hdr.py)."""

import pytest

from ffman.subs.hdr import coded

PQ, HLG = "smpte2084", "arib-std-b67"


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
    style = "Style: Cam,F,64,&H00FFFFFF,&H000A8080,&H00000000,&H80000000,-1\n"
    said = f"Style: Cam,F,64,&H00{white:02X}{white:02X}{white:02X},"
    said += f"&H00{dark:02X}{grey:02X}{grey:02X},&H00000000,&H80000000,-1\n"
    assert coded(style, transfer) == said


def test_an_overrides_colours_alone() -> None:
    line = r"Dialogue: 0,a,b,S,,0,0,0,,{\1c&HFFFFFF&\alpha&HFF&\c&HFFFFFF&\t(0,1,\4c&HFF&)}&HFFFFFF {\pos(1,2)}"
    said = r"Dialogue: 0,a,b,S,,0,0,0,,{\1c&H949494&\alpha&HFF&\c&H949494&\t(0,1,\4c&H000094&)}&HFFFFFF {\pos(1,2)}"
    assert coded(line, PQ) == said
    drawn = r"Dialogue: 0,a,b,S,,0,0,0,,\{\1c&HFFFFFF&}"  # a brace drawn, no override
    assert coded(drawn, PQ) == drawn


def test_a_style_without_an_alpha() -> None:
    assert coded("Style: S,F,64,&HFFFFFF,1", PQ) == "Style: S,F,64,&H949494,1"
