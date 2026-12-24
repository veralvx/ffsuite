"""``--vfx chromatic-aberration``'s rule: each colour magnified as asked, whatever the frame."""

from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ffman.effects.chromatic_aberration import Side

PADDED = 4096


@given(st.integers(1, 9000), st.integers(0, 9000), st.integers(1, 255))
def test_a_side_is_magnified_as_asked(own: int, longer: int, px: int) -> None:
    """Whole pixels grown from its centre, and its pads no more than it takes."""
    scale = Fraction(px, own + longer)
    side = Side.of(own, scale)
    if scale * own < Fraction(1, 16):
        assert side == Side(own, 0, 0, 0)
        return
    whole = own + 2 * side.pad
    within = max(Fraction(1, 2) * own / whole, scale / 2) if whole >= PADDED - 1 else scale / 2
    for grown, times in ((side.green, 1), (side.blue, 2)):
        asked = times * scale * own / 2  # its shift at the edge
        assert abs(Fraction(grown * own, whole) - asked) <= times * within
    assert whole <= max(own, PADDED)


@pytest.mark.parametrize(
    ("own", "scale", "side"),
    [
        (1920, Fraction(1, 240), Side(1920, 0, 4, 8)),
        (1080, Fraction(1, 240), Side(1080, 180, 3, 6)),  # of 1440, a 240th is 6: 3 a side
        (15, Fraction(1, 256), Side(15, 0, 0, 0)),  # blue under a 16th of a pixel at the edge
        (16, Fraction(1, 256), Side(16, 248, 1, 2)),
        (4095, Fraction(1, 9000), Side(4095, 0, 0, 0)),
        (4094, Fraction(1, 4094), Side(4094, 1, 1, 1)),  # 8188 asked for
    ],
)
def test_a_sides_pad(own: int, scale: Fraction, side: Side) -> None:
    assert Side.of(own, scale) == side
