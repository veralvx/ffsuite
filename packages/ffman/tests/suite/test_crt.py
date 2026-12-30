"""``--vfx crt`` by its pixels, against the spot of Morrell's figures, worked out here."""

import math
from itertools import pairwise
from pathlib import Path
from typing import Final

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support.measures import Image, frames_of, planes, rgba
from tests.support.media import GEN, drawn, ff, probe, tool

LINES: Final = 240
FFV1: Final = ("-c:v", "ffv1")
FINE: Final = 64  # the parts of a row its light is summed in

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("here")]


def shown(capsys: pytest.CaptureFixture[str], source: str, out: str, *more: str) -> str:
    assert ff(capsys, "-i", source, "--vfx", "crt", *more, "-o", out, "-y")[0] == 0
    return out


def spot(light: float, away: Image) -> Image:
    """A line's light, of a pitch's mean, ``away`` pitches from its middle."""
    size, power = 0.13 + 0.42 * light, 2 + 2 * light
    spread = 2 * size * math.gamma(1 + 1 / power)
    return light * np.exp(-((np.abs(away) / size) ** power)) / spread


def rows(lines: list[float], height: int) -> Image:
    """The light each row of a picture holds, of its lines' lights."""
    at = (np.arange(height * FINE) + 0.5) * LINES / (height * FINE)
    lit = np.zeros(height * FINE)
    for number, light in enumerate(lines):
        lit += spot(light, at - number - 0.5)
    return lit.reshape(height, FINE).mean(1)


def coded(light: Image) -> Image:
    return np.clip(light, 0, 1) ** (1 / 2.4)


@pytest.mark.parametrize("height", [240, 480, 720, 1080, 1081])
def test_a_flat_field_is_its_lines(capsys: pytest.CaptureFixture[str], height: int) -> None:
    """Each row the light of the lines about it, white and near black alike, to half a code."""
    codes = (16.5, 64.5, 128.5, 200.5, 235.5, 240.5, 255)  # between 8 bits' codes
    bars = "+".join(f"{code}*257*eq(floor(X/32),{i})" for i, code in enumerate(codes))
    still = f"color=black:s={32 * len(codes)}x{height}:d=0.1:r=10,format=gbrp16le"
    held = drawn("in.mkv", f"{still},geq=r='{bars}':g='{bars}':b='{bars}'", *FFV1)
    seen = planes("ffmpeg", shown(capsys, held, "out.mkv"), (32 * len(codes), height))
    # a height the lines never fall in step with tells a row's place in one to a 255th
    within = 1.5 if height % 2 else 0.5
    for i, code in enumerate(codes):
        light = math.pow(code / 255, 2.4)
        column = seen[0, :, 32 * i + 16]
        assert np.abs(column - coded(rows([light] * LINES, height))).max() * 255 < within, code
        assert (column**2.4).mean() == pytest.approx(light, rel=0.005), code


def test_a_line_is_its_beams_wherever_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    """The first, one amid the picture and the last, lit alone: nothing past the picture lights."""
    lit = (0, 100, 239)
    chosen = "+".join(f"eq(floor(Y/4),{line})" for line in lit)
    # as light, black between: a line of 4 rows, sampled over 8, has a half of it, its next a quarter
    still = f"color=black:s=64x960:d=0.1:r=10,format=gbrp16le,geq=r='65535*({chosen})':g=0:b=0"
    seen = planes("ffmpeg", shown(capsys, drawn("in.mkv", still, *FFV1), "o.mkv"), (64, 960))
    column = seen[0, :, 32] ** 2.4
    for line in lit:
        about = np.arange(max(0, line - 2) * 4, min(LINES, line + 3) * 4)
        middle = float((column[about] * (about + 0.5)).sum() / column[about].sum())
        if line == 100:
            assert middle == pytest.approx(line * 4 + 2, abs=0.05)
            kept = float(column[about].sum())
            assert kept == pytest.approx(4, rel=0.01)  # its own, none made or lost
        assert column[line * 4 + 1] == pytest.approx(column[line * 4 + 2], rel=0.02)
    assert column[20:380].max() == 0
    assert column[:20] == pytest.approx(column[-20:][::-1], abs=1e-3)
    assert np.count_nonzero(seen[1:]) == 0  # each colour its own beam


@pytest.mark.parametrize(("sar", "sigma"), [(1, 2), (2, 1)])
def test_it_is_as_soft_across_whatever_its_pixels(
    capsys: pytest.CaptureFixture[str], sar: int, sigma: float
) -> None:
    """A quarter of a line's pitch as shown: 2 pixels of 1920 rows, 1 where a pixel is 2:1."""
    edge = "65535*gte(X,32)"
    still = f"color=black:s=64x1920:d=0.1:r=10,format=gbrp16le,geq=r='{edge}':g='{edge}':b='{edge}'"
    out = shown(capsys, drawn("e.mkv", f"{still},setsar={sar}", *FFV1), "o.mkv")
    seen = planes("ffmpeg", out, (64, 1920))[0, 960:968] ** 2.4  # a line's rows: its light whole
    slope = seen[:8, 1:] - seen[:8, :-1]
    at = np.arange(63) + 1.0
    middle = float((slope * at).sum() / slope.sum())
    assert middle == pytest.approx(32, abs=0.05)
    spread = float((slope * (at - middle) ** 2).sum() / slope.sum())
    assert math.sqrt(spread) == pytest.approx(sigma, rel=0.05)


def test_brighter_lines_are_wider_and_a_white_is_whole(
    capsys: pytest.CaptureFixture[str],
) -> None:
    gaps: list[float] = []
    for code in (64, 160, 220, 255):
        held = drawn(
            f"g{code}.mkv", f"color=0x{code:02x}{code:02x}{code:02x}:s=64x1080:d=0.1", *FFV1
        )
        column = planes("ffmpeg", shown(capsys, held, "g.mkv"), (64, 1080))[0, 300:700, 32]
        gaps.append(float(column.min() / column.max()))
    assert all(dim < bright for dim, bright in pairwise(gaps))
    assert gaps[-1] > 0.98  # 91% of its light was left it


@pytest.mark.parametrize(("curve", "white"), [("smpte2084", 0.58069), ("arib-std-b67", 0.75)])
def test_hdr_s_light_is_kept_past_white(
    capsys: pytest.CaptureFixture[str], curve: str, white: float
) -> None:
    """Graphics' white is the full beam, and what is brighter is as bright."""
    parts = (white * 0.6, white, 0.95)
    bars = "+".join(f"65535*{part}*eq(floor(X/32),{i})" for i, part in enumerate(parts))
    named = f"setparams=color_primaries=bt2020:color_trc={curve}:colorspace=gbr"
    still = f"color=black:s=96x720:d=0.1:r=10,format=gbrp16le,geq=r='{bars}':g='{bars}':b='{bars}'"
    held = drawn("h.mkv", f"{still},{named}", *FFV1)

    def light(name: str) -> Image:
        line = f"zscale=transferin={curve}:transfer=linear,format=gbrpf32le"
        lit = drawn(
            "l.mkv",
            f"movie={name},{line},exposure=-3,exposure=-3,exposure=-1,format=gbrp16le",
            *FFV1,
        )
        return planes("ffmpeg", lit, (96, 720))[0, :, 16::32]

    before, after = light("h.mkv"), light(shown(capsys, "h.mkv", "o.mkv"))
    assert held == "h.mkv"
    assert after.mean(0) == pytest.approx(before.mean(0), rel=0.03)
    assert after[100:300, 0].min() < 0.5 * after[100:300, 0].max()
    assert after[100:300, 1:].min(0) == pytest.approx(after[100:300, 1:].max(0), rel=0.05)


def test_what_is_hidden_never_shows(capsys: pytest.CaptureFixture[str]) -> None:
    """White hidden about a red square: none at its edge, which softens across with its light."""
    inside = "between(X,60,195)*between(Y,121,358)"
    still = f"color=black:s=256x480,format=rgba,geq=r=255:g='255*(1-{inside})':b='255*(1-{inside})'"
    held = drawn("c.png", f"{still}:a='255*{inside}'")
    for more in ((), ("--vfx", "dither:2")):  # dithered first, the hidden are not drawn on either
        seen = rgba("ffmpeg", shown(capsys, held, "o.png", *more), (256, 480))
        alpha = seen[..., 3]
        assert np.array_equal(alpha[121:359], np.tile(alpha[240:241], (238, 1)))
        assert np.count_nonzero(alpha[:121]) == np.count_nonzero(alpha[359:]) == 0
        assert np.array_equal(alpha[240:241, 64:192], np.full((1, 128), 255))
        assert 0 < alpha[240, 59] < alpha[240, 60] < 255
        assert np.count_nonzero(alpha[240, :52]) == 0
        assert seen[alpha > 0][:, 1:3].max() == 0
        assert seen[alpha > 0][:, 0].max() == 255


def test_a_partly_clear_picture_s_lines_are_an_opaque_s(capsys: pytest.CaptureFixture[str]) -> None:
    """A colour's own light shapes its line, not what its alpha leaves of it: a white, no gap."""
    seen: list[NDArray[np.int64]] = []
    for alpha in (255, 64):
        still = f"color=black:s=64x1080,format=rgba,geq=r=255:g=128:b=60:a={alpha}"
        out = shown(capsys, drawn(f"a{alpha}.png", still), f"o{alpha}.png")
        seen.append(rgba("ffmpeg", out, (64, 1080))[300:700, 32])
    assert seen[1][:, :3] == pytest.approx(seen[0][:, :3], abs=1)
    assert seen[1][:, 0].min() > 252
    assert np.array_equal(seen[1][:, 3], np.full(400, 64))


def test_an_avif_of_a_png_is_its_srgb(capsys: pytest.CaptureFixture[str]) -> None:
    """ffmpeg's own names no transfer in its box: its picture does, and an image unnamed is sRGB."""
    still = drawn("s.png", "color=0x808080:s=64x720,format=rgb24")
    alone = rgba("ffmpeg", shown(capsys, still, "p.png"), (64, 720))
    for name, more in (
        ("a.avif", ()),
        ("b.avif", ("-bsf:v", "av1_metadata=transfer_characteristics=2")),
    ):
        _ = tool(*GEN, "-i", still, "-c:v", "libaom-av1", "-crf", "0", *more, name)
        assert np.array_equal(rgba("ffmpeg", shown(capsys, name, "o.png"), (64, 720)), alone), name


def test_of_fewer_rows_than_lines_it_is_softened(capsys: pytest.CaptureFixture[str]) -> None:
    """No line shows, across alone: an edge down the picture spreads, one across it does not."""
    edge = "65535*(gte(X,64)*lt(Y,100)+gte(Y,150))"
    still = f"color=black:s=128x239:d=0.1:r=10,format=gbrp16le,geq=r='{edge}':g='{edge}':b='{edge}'"
    held = drawn("s.mkv", still, *FFV1)
    seen = planes("ffmpeg", shown(capsys, held, "o.mkv"), (128, 239))
    assert np.allclose(seen[0, :100], seen[0, :1], atol=1e-3)
    assert seen[0, 149:151, 64] == pytest.approx([0, 1], abs=0.02)
    assert 0 < seen[0, 50, 63] < seen[0, 50, 64] < 1


def test_frames_times_and_colours_names_kept(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The place's one frame is held under them all, a varying rate's and a late start's."""
    named = "setparams=range=tv:color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc"
    late = "settb=1/1000,setpts='1000+N*40+10*mod(N,3)'"
    moving = f"testsrc2=s=64x480:r=25:d=1,format=yuv420p10le,{named},{late}"
    held = drawn("v.mkv", moving, *FFV1, "-frames:v", "25", "-enc_time_base", "1/1000")
    out = shown(capsys, held, "o.mkv")
    for asked in ("frame=pts_time", "stream=pix_fmt,color_range,color_space,color_primaries"):
        assert probe(ffprobe, out, asked) == probe(ffprobe, held, asked)
    assert len(probe(ffprobe, out, "frame=pts_time").split()) == 25
    pictures = frames_of("ffmpeg", out, "gray", (480, 64))
    assert not np.array_equal(pictures[:1], pictures[-1:])


def test_an_image_s_profile_kept(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    for pix in ("rgb24", "rgba"):
        held = drawn("i.png", f"testsrc2=s=64x480,format={pix},iccgen")
        out = shown(capsys, held, "o.png")
        assert "ICC profile" in probe(ffprobe, out, "frame_side_data=side_data_type"), pix


def test_a_size_that_changes_is_drawn_at_the_file_s(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A broadcast's NTSC gives way to PAL: every frame is drawn, at the size ffprobe tells."""
    parts = [("a.ts", "64x480"), ("b.ts", "80x576")]
    for name, size in parts:
        moving = f"testsrc2=s={size}:r=10:d=0.5"
        _ = tool(*GEN, "-f", "lavfi", "-i", moving, "-c:v", "libx264", "-bf", "0", name)
    _ = Path("in.ts").write_bytes(b"".join(Path(name).read_bytes() for name, _ in parts))
    out = shown(capsys, "in.ts", "out.mkv")
    size = probe(ffprobe, out, "stream=width,height")
    assert probe(ffprobe, "in.ts", "stream=width,height").split()[0].rstrip("x") == size
    width, height = map(int, size.split("x"))
    assert len(frames_of("ffmpeg", out, "gray", (height, width))) == 10
