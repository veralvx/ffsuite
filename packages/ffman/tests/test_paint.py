"""subs.paint: the box's measures, a motion's colour on a style line."""

from fractions import Fraction

import pytest

from ffman.subs.colorize import BLACK, MOTIONS, RECTANGLE, WHITE, Colour
from ffman.subs.metrics import Metrics
from ffman.subs.paint import Painter, solid
from ffman.values import round_half_up


@pytest.mark.parametrize(
    ("space", "lh", "edge", "pad", "rise"),
    [
        (250, 80, 10, Fraction(5, 2), Fraction(3, 2)),  # a space of 15: 5 past the edge, shared
        (1000, 80, 10, Fraction(5), Fraction(4)),  # between lines, 20: 10 past the edge
        (1000, 200, 4, Fraction(4), Fraction(51)),  # room to spare: the edge, no more
        (100, 80, 6, Fraction(1), Fraction(0)),  # none: a unit all the same
    ],
)
def test_the_box_s_padding_and_rise(
    space: int, lh: int, edge: int, pad: Fraction, rise: Fraction
) -> None:
    """Half the room beside a word or between lines, at most the edge; the rest of it but a unit."""
    metrics = Metrics({0x20: space}, 1000)
    sizes = {"fs": Fraction(60), "lh": Fraction(lh), "edge": Fraction(edge)}
    painter = Painter(WHITE, None, RECTANGLE, metrics=metrics, **sizes)
    assert (painter.pad, painter.rise) == (pad, rise)


def test_a_lit_word_s_outline_is_its_own_colour_s() -> None:
    """Navy is dark: its outline white, where the white text's is black."""
    sizes = {"fs": Fraction(60), "lh": Fraction(80), "edge": Fraction(3)}
    painter = Painter(WHITE, None, Colour(0x000080), metrics=None, **sizes)
    assert (painter.outline, painter.lit_outline) == (BLACK, WHITE)


@pytest.mark.parametrize("name", sorted(MOTIONS))
def test_a_motion_on_a_style_line_is_its_first_colour(name: str) -> None:
    """Red, at its saturation: the wheel's start."""
    rest = round_half_up(255 * (1 - MOTIONS[name].saturation))
    assert solid(MOTIONS[name]) == Colour(0xFF0000 | rest << 8 | rest)
