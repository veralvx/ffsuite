"""``--vfx halation`` by its pixels, against its law: each colour's light and what comes back of it."""

import math
from typing import Final, cast

import numpy as np
import pytest

from tests.support.measures import Image, planes, rgba, srgb_light
from tests.support.media import drawn, ff

FFV1: Final = ("--video-codec", "ffv1")
DEEP: Final = ("-c:v", "ffv1", "-pix_fmt", "gbrp16le")
BACK: Final = (0.08, 0.02, 0.0)  # of the red layer's light, of the green's, of the blue's


def halated(capsys: pytest.CaptureFixture[str], held: str, out: str, *more: str) -> str:
    assert ff(capsys, "-i", held, "--vfx", "halation", *more, "-o", out, "-y")[0] == 0
    return out


def blurred(lit: Image, across: float, down: float) -> Image:
    """By a Gaussian's own numbers, the edges repeated."""
    for sigma in (across, down):  # its rows, then its columns, turned
        reach = int(5 * sigma) + 1
        weights = [math.exp(-(i**2) / (2 * sigma**2)) for i in range(-reach, reach + 1)]
        wide = np.pad(lit, ((0, 0), (reach, reach)), mode="edge")
        total = np.zeros((lit.shape[1], lit.shape[0]))
        for i, weight in enumerate(weights):
            total += weight * wide[:, i : i + lit.shape[1]].T
        lit = total / sum(weights)
    return lit


def pq_light(coded: Image) -> Image:
    """A PQ code's, of 10,000 nits (BT.2100, table 4)."""
    m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
    root = coded ** (1 / m2)
    return (np.maximum(root - c1, 0) / (c2 - c3 * root)) ** (1 / m1)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("size", "sar", "transfer"),
    [
        ((320, 180), 1, "iec61966-2-1"),
        ((160, 180), 2, "iec61966-2-1"),  # round on screen
        ((180, 320), 1, "smpte2084"),  # a light of 1,000 nits
    ],
)
def test_each_colour_glows_by_its_own_light(
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    size: tuple[int, int],
    sar: int,
    transfer: str,
) -> None:
    """A light, a dim one and coloured bars, on grey: (E + a blur(E)) / (1 + a), to a 500th."""
    width, height = size
    x, y = width // 2, height // 2
    lights = f"49286*between(X,{x - 9},{x + 8})*between(Y,{y - 20},{y + 19})"
    each = {"r": "Y,10,19", "g": "Y,30,39", "b": "Y,50,59"}
    geq = ":".join(
        f"{c}='6554+{lights}+20000*lt(X,20)*between({where})'" for c, where in each.items()
    )
    source = f"nullsrc=s={width}x{height}:d=0.04,format=gbrp16le,geq={geq},setsar={sar},setparams=color_trc={transfer}"
    held = drawn("s.mkv", source, *DEEP)
    decoded = pq_light if transfer == "smpte2084" else srgb_light
    before, after = (
        decoded(planes(ffmpeg, name, size))
        for name in (held, halated(capsys, held, "o.mkv", *FFV1))
    )
    sigma = min(width * sar, height) / 40
    peak = float(np.max(before))
    for plane, back in enumerate(BACK):
        lit, seen = (cast("Image", held[plane]) for held in (before, after))
        wanted = (lit + back * blurred(lit, sigma / sar, sigma)) / (1 + back)
        assert np.max(np.abs(seen - wanted)) < peak / 500


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("code", ["0x808080", "0xC0C0C0", "0xD8D0C8", "0xFFFFFF"])
def test_an_even_area_is_as_it_was(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], code: str
) -> None:
    """Past a threshold, it was tinted: a grey of 216 came out 227, 220, 217."""
    held = drawn("f.png", f"color={code}:s=64x64,format=rgb24")
    before, after = (
        rgba(ffmpeg, name, (64, 64)) for name in (held, halated(capsys, held, "o.png"))
    )
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("shape", "hidden", "glow"),
    [
        ((255, 255, 255), (255, 255, 255), ((255, 141, 0), 0.08)),  # green a quarter of red
        ((0, 255, 0), (0, 255, 0), ((0, 255, 0), 0.02)),
        ((0, 0, 0), (255, 255, 255), None),  # the hidden light glowed over the shape
        ((0, 0, 255), (0, 0, 0), None),  # no light to come back, and no dark rim for it
    ],
)
def test_a_clear_pictures_glow_goes_past_its_shape(
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    shape: tuple[int, int, int],
    hidden: tuple[int, int, int],
    glow: tuple[tuple[int, int, int], float] | None,
) -> None:
    """Its alpha what the glow's light needs, the shape as opaque as it was."""
    each = zip("rgb", shape, hidden, strict=True)
    colours = ":".join(f"{c}='if(lt(X,320),{own},{past})'" for c, own, past in each)
    source = f"color=black:s=640x360,format=rgba,geq={colours}:a='255*lt(X,320)'"
    out = rgba(ffmpeg, halated(capsys, drawn("c.png", source), "o.png"), (640, 360))
    row = cast("list[list[int]]", cast("Image", out[180]).tolist())
    assert row[200] == [*shape, 255]
    assert {alpha for *_, alpha in row[:320]} == {255}
    if glow is None:
        assert [own for own in row[:320] if own != [*shape, 255]] == []
        assert {alpha for *_, alpha in row[320:]} == {0}
        return
    colour, back = glow
    *seen, alpha = row[322]  # 2.5 px out, of a sigma of 9: 0.39 of a light's
    assert seen == pytest.approx(colour, abs=2)
    assert alpha == pytest.approx(255 * 0.39 * back / (1 + back), abs=1)
    assert row[360][3] == 0
