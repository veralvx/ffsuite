"""``--vfx pixelate`` on output: its blocks, square on screen, each of one colour, its mean light."""

import math
from typing import cast

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support.measures import frames_of, light
from tests.support.media import GEN, drawn, ff, tool

type Image = NDArray[np.float64]

FFV1 = ("--video-codec", "ffv1")


def first(ffmpeg: str, name: str, pix_fmt: str, shape: tuple[int, ...]) -> Image:
    """A file's first frame."""
    return cast("Image", frames_of(ffmpeg, name, pix_fmt, shape)[0])


def spread(picture: Image, across: int, down: int) -> float:
    """The most a block's pixels differ by, of a (rows, columns, planes) picture."""
    rows, columns, _ = cast("tuple[int, int, int]", picture.shape)
    return max(
        float(np.max(np.ptp(picture[y : y + down, x : x + across], axis=(0, 1))))
        for y in range(0, rows, down)
        for x in range(0, columns, across)
    )


def along(picture: Image, across: int) -> Image:
    """The first row's blocks, the first pixel of each, of a grey picture."""
    return picture[0, ::across, 0]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("pix_fmt", "size"),
    [
        ("yuv420p", 3),  # pixelize cut an odd block of halved colours to an even one: 2
        ("yuv422p", 9),
        ("yuv420p", 8),
        ("yuv444p10le", 9),
        ("gray", 8),
        ("gbrp", 5),
    ],
)
def test_a_block_is_the_size_asked_and_one_colour(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str, size: int
) -> None:
    ramp = "gradients=s=180x90:x0=0:y0=0:x1=179:y1=89:c0=black:c1=white"
    held = drawn("a.mkv", f"{ramp},format={pix_fmt}", "-c:v", "ffv1")
    asked = ("--vfx", f"pixelate:{size}", *FFV1)
    assert ff(capsys, "-i", held, *asked, "-o", "o.mkv", "-y")[0] == 0
    grey = "gray16le" if "10" in pix_fmt else "gray"
    seen = first(ffmpeg, "o.mkv", grey, (90, 180, 1))
    assert spread(seen, size, size) == 0
    assert np.all(np.diff(along(seen, size)) > 0)  # no wider than asked


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["yuv420p", "yuv420p10le"])
def test_a_blocks_halved_colours_are_its_own(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str
) -> None:
    """The scaler's own filter blended two blocks' at the edges: by 12 codes of 8 bits, 86 of 10."""
    held = drawn("a.mkv", "testsrc2=s=128x96", "-c:v", "ffv1", "-pix_fmt", pix_fmt)
    assert ff(capsys, "-i", held, "--vfx", "pixelate:16", *FFV1, "-o", "o.mkv", "-y")[0] == 0
    for plane in ("u", "v"):
        _ = tool(*GEN, "-i", "o.mkv", "-vf", f"extractplanes={plane}", "-c:v", "ffv1", "p.mkv")
        assert spread(first(ffmpeg, "p.mkv", "gray16le", (48, 64, 1)), 8, 8) == 0


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_mosaic_keeps_the_light(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Black and white by the pixel: a mean of codes kept 43% of it, sRGB."""
    fine = drawn("c.png", "color=black:s=64x64,format=gray,geq=lum='255*mod(X+Y\\,2)'")
    assert ff(capsys, "-i", fine, "--vfx", "pixelate:8", "-o", "o.png", "-y")[0] == 0
    before, after = (light(ffmpeg, ffprobe, name) for name in (fine, "o.png"))
    assert before * 0.99 < after < before * 1.01, (before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_the_last_blocks_are_the_mean_of_their_own_pixels(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """20 x 20 in blocks of 16: the light of what each holds, by hand (sRGB)."""
    noise = drawn("n.png", "color=black:s=20x20,format=gray,geq=lum='mod(X*X*7+Y*31+X*Y\\,256)'")
    assert ff(capsys, "-i", noise, "--vfx", "pixelate:16", "-o", "o.png", "-y")[0] == 0
    before, after = (first(ffmpeg, name, "gray", (20, 20)) / 255 for name in (noise, "o.png"))
    lit = np.where(before <= 0.04045, before / 12.92, ((before + 0.055) / 1.055) ** 2.4)
    for rows in (slice(0, 16), slice(16, 20)):
        for columns in (slice(0, 16), slice(16, 20)):
            mean = float(np.mean(lit[rows, columns]))
            code = 1.055 * math.pow(mean, 1 / 2.4) - 0.055  # past the curve's straight part
            assert np.allclose(after[rows, columns], code, rtol=0, atol=1 / 255)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("size", "sar", "asked", "block"),
    [
        ((320, 240), "2/1", 16, (8, 16)),
        ((2100, 40), "1/2", 1024, (2048, 40)),  # past pixelize's 1024, which refuses it
    ],
)
def test_a_block_is_square_on_screen(
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    size: tuple[int, int],
    sar: str,
    asked: int,
    block: tuple[int, int],
) -> None:
    width, height = size
    ramp = f"color=black:s={width}x{height},format=gray,geq=lum='255*X/W',setsar={sar}"
    held = drawn("w.mkv", ramp, "-c:v", "ffv1")
    assert ff(capsys, "-i", held, "--vfx", f"pixelate:{asked}", *FFV1, "-o", "o.mkv", "-y")[0] == 0
    seen = first(ffmpeg, "o.mkv", "gray", (height, width, 1))
    assert spread(seen, *block) == 0
    assert np.all(np.diff(along(seen, block[0])) > 0)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["gray", "gray10le"])
def test_a_mosaic_keeps_the_darkest_codes(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str
) -> None:
    """Forty codes from black, a block each."""
    steps = f"color=black:s=640x16,format={pix_fmt},geq=lum='trunc(X/16)'"
    held = drawn("d.mkv", steps, "-c:v", "ffv1")
    assert ff(capsys, "-i", held, "--vfx", "pixelate:16", *FFV1, "-o", "o.mkv", "-y")[0] == 0
    before, after = (first(ffmpeg, name, "gray16le", (16, 640)) for name in (held, "o.mkv"))
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_mosaic_keeps_hdrs_light(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Black and 4,000 nits, column by column: 2,000 (PQ's codes of 10 bits, by ST 2084: 924, 847)."""
    codes = "924*mod(X\\,2)"
    stripes = f"color=black:s=64x64,format=gbrp10le,geq=r='{codes}':g='{codes}':b='{codes}'"
    held = drawn("h.mkv", f"{stripes},setparams=color_trc=smpte2084", "-c:v", "ffv1")
    assert ff(capsys, "-i", held, "--vfx", "pixelate:16", *FFV1, "-o", "o.mkv", "-y")[0] == 0
    seen = first(ffmpeg, "o.mkv", "gbrp16le", (3, 64, 64)) / 65535 * 1023
    assert np.allclose(seen, 847, rtol=0, atol=1.5)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(("pix_fmt", "ext"), [("rgba", "png"), ("gbrap16le", "mkv")])
def test_a_clear_part_weighs_nothing(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str, ext: str
) -> None:
    """A grey square from 30 to 66 of 96, a clear green round it, in blocks of 8."""
    square = "color=green@0:s=96x96,format=rgba,drawbox=30:30:36:36:0x808080@1:t=fill:replace=1"
    codec, into = ((), ()) if ext == "png" else (("-c:v", "ffv1"), FFV1)
    held = drawn(f"c.{ext}", f"{square},format={pix_fmt}", *codec)
    assert ff(capsys, "-i", held, "--vfx", "pixelate:8", *into, "-o", f"o.{ext}", "-y")[0] == 0
    seen = first(ffmpeg, f"o.{ext}", "rgba", (96, 96, 4))
    assert spread(seen, 8, 8) == 0
    shown = seen.reshape(-1, 4)
    assert np.allclose(shown[shown[:, 3] > 0, :3], 128, rtol=0, atol=1)
    # of a block's 64 pixels, 4 at a corner and 16 at an edge: that share of 255
    alphas = seen[::8, ::8, 3]
    assert np.array_equal(alphas[3, 3:9], [16, 64, 64, 64, 64, 16])
    assert np.array_equal(alphas[4, 2:10], [0, 64, 255, 255, 255, 255, 64, 0])
