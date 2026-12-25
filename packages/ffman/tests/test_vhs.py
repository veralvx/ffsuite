"""``--vfx vhs``'s numbers, from the format's: its graph whole is recorded, its pixels the suite's."""

import math
import re
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from typing import Final, cast

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ffman.effects import parse_specs
from ffman.effects.frame import Frame
from ffman.effects.vhs import build
from ffman.graph import Labels, Open
from tests.support.probed import video

HIGH: Final = 52.856 * 3 / 4  # us a line plays in as wide as the picture is high
SQUARE: Final = Fraction(1)


def tape(
    width: int,
    height: int,
    sar: Fraction = SQUARE,
    *,
    clear: bool = False,
    pix_fmt: str | None = None,
    said: str | None = None,
) -> str:
    (asked,) = parse_specs(["vhs"])
    source = replace(video(), pix_fmt=pix_fmt, color_range=said)
    frame = Frame(width, height, sar, source, clear=clear)
    return build(Open(("0:v:0",)), asked, frame, Labels()).close("v").render()


def numbers(pattern: str, graph: str) -> list[tuple[float, ...]]:
    """Each match's groups."""
    return [tuple(float(cast("str", n)) for n in m.groups()) for m in re.finditer(pattern, graph)]


def left(sigma: float, cycles: float, steps: int = 6) -> float:
    """gblur's response at ``cycles`` a pixel (vf_gblur.c: its recursion, there and back)."""
    spread = sigma**2 / steps
    return float((1 + spread * (1 - math.cos(2 * math.pi * cycles))) ** -steps)


@pytest.mark.parametrize("sar", [Fraction(1), Fraction(4, 3)], ids=str)
@pytest.mark.parametrize("height", [480, 1080])
def test_half_the_power_is_left_at_the_formats_bandwidth(height: int, sar: Fraction) -> None:
    found = numbers(
        r"gblur=sigma=([\d.]+):sigmaV=([\d.]+):steps=6:planes=(\d)", tape(960, height, sar)
    )
    want = [(3.3, 240, 1), (0.4, 60, 6), (2, 240, 1), (0.4, 60, 6)]  # the noise's, the picture's
    for (across, down, planes), (band, rows, of) in zip(found, want, strict=True):
        assert planes == of
        cycles = float(band * HIGH * sar / height)
        assert left(across, cycles) == pytest.approx(math.sqrt(0.5), abs=1e-6)
        assert left(down, rows / height) == pytest.approx(math.sqrt(0.5), abs=1e-6)


def test_finer_than_a_pixel_is_all_but_whole() -> None:
    """At 90 lines a row holds 2.7 of the tape's: no blur down but gblur's least to speak of."""
    first = re.search(r"sigmaV=([\d.]+)", tape(120, 90))
    assert first is not None
    assert left(float(first[1]), 0.5) > 0.98  # of a pixel's own finest


@settings(deadline=None)  # its time is the machine's: a loaded one's no failure
@given(st.integers(2, 4400), st.fractions(Fraction(1, 4), 4, max_denominator=20))
def test_the_head_switching_is_the_bottom_7_of_480_lines(height: int, sar: Fraction) -> None:
    width = 320
    graph = tape(width, height, sar)
    band = math.floor(Fraction(7 * height, 480) + Fraction(1, 2))
    if not band:
        assert "crop" not in graph
        return
    assert f"crop=iw:ih-{band}:0:0" in graph
    assert f"crop=iw:{band}:0:ih-{band},pad=" in graph
    strips = numbers(r"crop=iw-(\d+):(\d+):(\d+):(\d+)", graph)
    padded = re.search(r"pad=iw\+(\d+):ih:(\d+):0:black\[\w+\];\s*\[\w+\]split=(\d+)", graph)
    assert padded is not None
    most = int(padded[1])
    assert (int(padded[2]), int(padded[3])) == (most, len(strips))
    assert f"vstack=inputs={len(strips) + 1}" in graph
    assert {cut for cut, *_ in strips} == {most}
    late = [most - x for _, _, x, _ in strips]
    assert late[0] == most
    of = [math.floor((row + 0.5) * 240 / height) for row in range(band)]  # each row's line
    assert [(int(at), int(rows)) for _, rows, _, at in strips] == [
        (of.index(k), of.count(k)) for k in sorted(set(of))
    ]
    for k, by in zip(sorted(set(of)), late, strict=True):  # a third less each, within the width
        us = 76 / 13.5 * (2 / 3) ** k
        assert by == pytest.approx(min(width, us / HIGH * height / float(sar)), abs=0.51)
    assert all(a >= b for a, b in pairwise(late))


@pytest.mark.parametrize(
    ("height", "sar", "shift"),
    [
        (1080, Fraction(1), "cbh=6:crh=6:cbv=2:crv=2"),
        (1080, Fraction(2), "cbh=3:crh=3:cbv=2:crv=2"),
        (4320, Fraction(1, 11), "cbh=255:crh=255:cbv=9:crv=9"),  # 264: past chromashift's most
        (239, Fraction(1), "cbh=1:crh=1:cbv=0:crv=0"),
    ],
)
def test_the_colours_lag(height: int, sar: Fraction, shift: str) -> None:
    assert f"chromashift={shift}" in tape(4000, height, sar)


def test_no_blur_or_lag_is_wider_than_the_picture() -> None:
    graph = tape(8, 4320, Fraction(1, 4))
    assert "pad=iw+8:ih:8:0" in graph
    assert "chromashift=cbh=8:crh=8" in graph
    assert max(numbers(r"sigma=([\d.]+)", graph)) <= (8,)  # the width


def test_the_noises_strength() -> None:
    """Each gain, by what the blur leaves of eight noises of the whole numbers -15 to 15."""
    graph = tape(1440, 1080)
    assert numbers(r"noise=alls=31:allf=t\+u:all_seed=(\d)", graph) == [(1,), (2,), (3,), (4,)]
    sigmas = numbers(r"gblur=sigma=([\d.]+):sigmaV=([\d.]+)", graph)[:2]
    gains = [n for (n,) in numbers(r"[yuv]=32768\+\(val-32768\)\*([\d.]+)", graph)]
    of = 4096
    white = math.sqrt(8 * sum(n * n for n in range(-15, 16)) / 31)
    levels = (219 / 10 ** (43 / 20), 224 / 10 ** (40 / 20))
    for gain, level, pair in zip((gains[0], gains[1]), levels, sigmas, strict=True):
        power = math.prod(math.fsum(left(s, k / of) ** 2 for k in range(of)) / of for s in pair)
        assert gain * white * math.sqrt(power) == pytest.approx(level, rel=1e-6)
    assert gains[1] == gains[2]


@pytest.mark.parametrize(
    ("pix_fmt", "said", "full"),
    [
        ("yuv420p", None, False),
        ("yuv420p", "tv", False),
        ("yuv420p", "pc", True),
        ("yuvj420p", None, True),
        ("gray", "tv", True),
        ("ya8", None, True),
        ("gbrp", "pc", False),
    ],
)
def test_the_range_is_the_sources(pix_fmt: str, said: str | None, *, full: bool) -> None:
    """And the noise as far under it: by 255 steps of a full one, not 219 and 224."""
    graph = tape(1440, 1080, pix_fmt=pix_fmt, said=said)
    assert f"scale=out_range={'pc' if full else 'tv'}," in graph
    gains = numbers(r"[yuv]=32768\+\(val-32768\)\*([\d.]+)", graph)
    limited = numbers(r"[yuv]=32768\+\(val-32768\)\*([\d.]+)", tape(1440, 1080))
    wide = (255 / 219, 255 / 224, 255 / 224) if full else (1, 1, 1)
    for (gain,), (of,), by in zip(gains, limited, wide, strict=True):
        assert gain == pytest.approx(of * by, rel=1e-6)


def test_a_deep_rgbs_step_between_has_no_alpha() -> None:
    """So a transparent one's goes without (``graph.source.PACKED``)."""
    assert "]format=rgb48le,scale=" in tape(640, 480, pix_fmt="gbrap16le")
    assert "rgb48le" not in tape(640, 480, pix_fmt="gbrap16le", clear=True)


def test_a_pixel_shape_past_a_floats_cosine() -> None:
    """The cycles a pixel of 1:2000000000: 1 less their cosine is 0."""
    assert "gblur=sigma=100:" in tape(100, 120, Fraction(1, 2 * 10**9))


def test_a_transparent_picture_weighs_by_its_alpha_as_each_plane_is_blurred() -> None:
    graph = tape(1440, 1080, clear=True)
    assert "premultiply=inplace=1,split[vm][vn]" in graph
    assert re.search(r"\[vm\]gblur=[^,]+:planes=9,unpremultiply=inplace=1\[vo\]", graph)
    assert re.search(
        r"\[vn\]gblur=[^,]+:planes=14,unpremultiply=inplace=1,format=yuv444p16le,", graph
    )
    of = ("map0s=0:map0p=0:map1s=1:map1p=1:map2s=1:map2p=2:map3s=0:map3p=3", "map3s=1:map3p=3")
    assert f"[vo][vp]mergeplanes={of[0]}:format=yuva444p16le" in graph
    assert f"map2s=0:map2p=2:{of[1]}:format=yuva444p16le" in graph  # black, as clear as its edge
    assert "fillborders=left=153:mode=smear" in graph
    whole = tape(1440, 1080)
    assert not re.search("premultiply|mergeplanes|fillborders|yuva", whole)
