"""A colour as a tag or a style sheet writes it (CSS Color 4): ``subverter.colours``."""

import pytest
from subverter.colours import rgb


@pytest.mark.parametrize(
    ("text", "colour"),
    [
        ("#FF8000", "#ff8000"),
        ("#ff8000 ", "#ff8000"),  # ffmpeg reads the last "#" of a run (``html_color_parse``)
        ("#ff800080", "#ff8000"),  # its alpha past it
        ("#f80", "#ff8800"),
        ("#f808", "#ff8800"),
        (" Red ", "#ff0000"),
        ("rebeccapurple", "#663399"),
        ("mediumpurple", "#9370db"),  # ffmpeg's: 9370d8
        ("aliceblue", "#f0f8ff"),
        ("yellowgreen", "#9acd32"),
        ("rgb(255, 128, 0)", "#ff8000"),
        ("rgba( 1 2 999 / 50%)", "#0102ff"),  # past 255: 255 (CSS)
        ("ff8000", ""),  # CSS wants its "#"
        ("#ff80001", ""),
        ("#ff", ""),
        ("rgb(1,2)", ""),
        ("rgb(1,2000,3)", ""),
        ("nope", ""),
        ("", ""),
    ],
)
def test_a_colour_is_six_digits(text: str, colour: str) -> None:
    assert rgb(text) == colour
