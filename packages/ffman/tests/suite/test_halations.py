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
def test_a_clear_pictures_glow_goes_past_its_shape(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The white hidden beside a black shape glowed over it; a white shape's own glow was cut."""
    white = "r='W':g='W':b='W':a='255*lt(X,320)'"
    for name, colour in (("black", "255*gte(X,320)"), ("white", "255")):
        held = drawn(
            f"{name}.png", f"color=black:s=640x360,format=rgba,geq={white}".replace("W", colour)
        )
        row = cast("Image", rgba(ffmpeg, halated(capsys, held, "o.png"), (640, 360))[180])
        pixels = [tuple(p) for p in cast("list[list[int]]", row.tolist())]
        if name == "black":
            assert set(pixels[:320]) == {(0, 0, 0, 255)}
            continue
        assert {p[3] for p in pixels[:320]} == {255}  # the shape as opaque as it was
        assert pixels[200] == (255, 255, 255, 255)
        red, green, blue, alpha = pixels[322]  # 2.5 px out, of a sigma of 9: 0.39 of 0.074
        assert (red, blue) == (255, 0)
        assert green == pytest.approx(255 * (0.265 ** (1 / 2.4) * 1.055 - 0.055), abs=2)
        assert alpha == pytest.approx(255 * 0.39 * 0.08 / 1.08, abs=1)
        assert pixels[360] == (0, 0, 0, 0) or pixels[360][3] == 0
