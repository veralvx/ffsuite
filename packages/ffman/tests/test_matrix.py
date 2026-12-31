"""A script's colours as the codes of a matrix ``ass`` cannot draw in (subs/matrix.py)."""

from dataclasses import replace
from typing import Final

import numpy as np
import pytest

from ffman.media.probe import Video
from ffman.subs.matrix import coding
from tests.support.matrices import HLG, PQ, PRIMARIES, SDR, furthest, wanted
from tests.support.probed import video

MATRICES: Final = (
    *("bt2020c", "smpte2085", "chroma-derived-nc", "chroma-derived-c"),
    *("ictcp", "ipt-c2", "ycgco-re", "ycgco-ro"),
)
COLOURS: Final = (
    *((255, 255, 255), (0, 0, 0), (128, 128, 128), (255, 215, 0), (255, 0, 0)),
    *((0, 255, 0), (0, 0, 255), (20, 90, 200), (3, 2, 1)),
)


def _near(told: Video, bits: int) -> None:
    """Each colour's planes, of 8 bits, as they are rounded: green the luma, blue Cb, red Cr."""
    how = coding(told)
    assert how is not None
    for colour in COLOURS:
        red, green, blue = how(colour)
        most = (1 << bits) - 1
        codes = np.clip(wanted(colour, told, bits), 0, most) / most * 255
        off = furthest(np.array([green, blue, red]), codes)
        assert off <= 0.5 + 1e-6, (colour, (green, blue, red), codes)


@pytest.mark.parametrize("full", [False, True], ids=["limited", "full"])
@pytest.mark.parametrize("transfer", [PQ, HLG, SDR])
@pytest.mark.parametrize("matrix", MATRICES)
def test_a_colour_is_what_the_matrix_codes(matrix: str, transfer: str, full: bool) -> None:
    told = replace(
        video(),
        pix_fmt="yuv420p10le",
        color_space=matrix,
        color_transfer=transfer,
        color_primaries="bt2020",
        color_range="pc" if full else "tv",
    )
    _near(told, 10)
    _near(replace(told, pix_fmt="yuv444p12le"), 12)
    _near(replace(told, pix_fmt="yuv420p"), 8)


@pytest.mark.parametrize("matrix", ["chroma-derived-nc", "chroma-derived-c"])
@pytest.mark.parametrize("primaries", PRIMARIES)
def test_a_matrix_of_its_primaries(primaries: str, matrix: str) -> None:
    told = replace(video(), pix_fmt="yuv444p16le", color_space=matrix, color_transfer=SDR)
    _near(replace(told, color_primaries=primaries), 16)


@pytest.mark.parametrize("primaries", [None, "unknown", "reserved"])
def test_primaries_unsaid_are_bt709s(primaries: str | None) -> None:
    told = replace(video(), pix_fmt="yuv444p", color_space="chroma-derived-nc")
    of = [coding(replace(told, color_primaries=name)) for name in (primaries, "bt709")]
    assert of[0] is not None
    assert of[1] is not None
    assert [of[0](colour) for colour in COLOURS] == [of[1](colour) for colour in COLOURS]


@pytest.mark.parametrize("matrix", ["ictcp", "ipt-c2"])
@pytest.mark.parametrize("transfer", [None, "unknown"])
def test_a_transfer_unsaid_is_pq_on_the_matrices_made_for_it(
    matrix: str, transfer: str | None
) -> None:
    told = replace(video(), pix_fmt="yuv444p10le", color_space=matrix, color_primaries="bt2020")
    of = [coding(replace(told, color_transfer=name)) for name in (transfer, PQ)]
    codes = [[how(colour) for colour in COLOURS] for how in of if how is not None]
    assert codes[0] == codes[1]


def test_a_transfer_unsaid_is_an_sdr_ones() -> None:
    told = replace(video(), pix_fmt="yuv444p", color_space="bt2020c", color_primaries="bt2020")
    of = [coding(replace(told, color_transfer=name)) for name in (None, "bt709", SDR)]
    codes = [[how(colour) for colour in COLOURS] for how in of if how is not None]
    assert codes[0] == codes[1] == codes[2]


@pytest.mark.parametrize("matrix", [None, "unknown", "reserved", "bt709", "bt2020nc", "ycgco"])
def test_what_ass_draws_in_is_left_to_it(matrix: str | None) -> None:
    assert coding(replace(video(), color_space=matrix)) is None
    rgb = replace(video(), pix_fmt="gbrp10le", color_space="ictcp")
    assert coding(rgb) is None  # its codes are its colours'
