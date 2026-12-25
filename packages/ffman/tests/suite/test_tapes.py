"""``--vfx vhs`` by its pixels, against the format's figures, worked out here."""

import math
from fractions import Fraction
from itertools import repeat
from pathlib import Path
from typing import Final, cast

import numpy as np
import pytest

from tests.support.measures import Image, frames_of, rgba
from tests.support.media import drawn, ff, probe

FFV1: Final = ("-c:v", "ffv1")
H264: Final = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-frames:v", "4")
HIGH: Final = 52.856 * 3 / 4  # us a line plays in as wide as the picture is high
HALF: Final = math.sqrt(0.5)  # -3 dB, an amplitude's

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("here")]


def taped(
    capsys: pytest.CaptureFixture[str],
    size: tuple[int, int],
    picture: str,
    *more: str,
    pix: str = "yuv444p",
    tag: str = "tv",
) -> Image:
    """Four frames of a still ``picture`` (geq's) on tape: Y, Cb and Cr, of 8 bits."""
    w, h = size
    still = ",".join((f"color=gray:s={w}x{h}:r=10:d=0.4", f"format={pix}", f"geq={picture}", *more))
    held = drawn("in.mkv", still, *FFV1, "-frames:v", "4", "-color_range", tag)
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", "out.mkv", "-y")[0] == 0
    return frames_of("ffmpeg", "out.mkv", "yuv444p16le", (3, h, w), 4) / 256


def mean(values: Image, axis: int | tuple[int, ...]) -> Image:
    return values.mean(axis)


def spread(values: Image) -> float:
    return values.std()


def kept(line: Image, cycles: float) -> float:
    """What is left of a sine of 60 along ``line``, its cycles a pixel; over whole ones, past an eighth."""
    first = len(line) // 8
    count = round(math.floor((len(line) * 5 // 8) * cycles) / cycles)
    x = np.arange(first, first + count)
    turned = line[first : first + count] * np.exp(-2j * np.pi * x * cycles)
    return 2 * abs(complex(turned.mean())) / 60


def sine(along: str, cycles: float) -> str:
    return f"128+60*sin(2*PI*{along}*{cycles})"


@pytest.mark.parametrize("height", [480, 1080])
@pytest.mark.parametrize(
    ("plane", "cycles"),
    [pytest.param(0, 2 * HIGH, id="S273"), pytest.param(1, 0.4 * HIGH, id="S274")],
)
def test_the_bandwidth_is_the_formats(
    capsys: pytest.CaptureFixture[str], height: int, plane: int, cycles: float
) -> None:
    """Half the power left at 2 MHz of the luma, and at 0.4 of the colour."""
    wave = sine("X", cycles / height)
    lit = f"lum='{wave}':cb=128:cr=128" if plane == 0 else f"lum=128:cb='{wave}':cr=128"
    planes = taped(capsys, (height, height), lit)
    line = mean(planes[:, plane, : height * 3 // 4], (0, 1))
    assert kept(line, cycles / height) == pytest.approx(HALF, abs=0.02)


def test_the_colours_lines_are_averaged(capsys: pytest.CaptureFixture[str]) -> None:
    """Two lines of a field are, so a sine of 60 cycles down keeps half its power."""
    planes = taped(capsys, (480, 480), f"lum=128:cb='{sine('Y', 60 / 480)}':cr=128")
    assert kept(mean(planes[:, 1], (0, 2)), 60 / 480) == pytest.approx(HALF, abs=0.02)


def test_a_wide_pixels_smear_is_no_wider(capsys: pytest.CaptureFixture[str]) -> None:
    """2 MHz as shown: on pixels of 2:1, twice the cycles a column."""
    cycles = 2 * 2 * HIGH / 480
    planes = taped(capsys, (480, 480), f"lum='{sine('X', cycles)}':cb=128:cr=128", "setsar=2")
    assert kept(mean(planes[:, 0, :360], (0, 1)), cycles) == pytest.approx(HALF, abs=0.02)


@pytest.mark.parametrize(
    "height", [240, pytest.param(360, id="S277"), pytest.param(1080, id="S278"), 2160]
)
def test_the_noise_is_the_same_at_any_size_and_level(
    capsys: pytest.CaptureFixture[str], height: int
) -> None:
    """43 dB under the luma's range and 40 under the colour's; and it moves no level.

    Made on the picture, it was cut off past a full colour, which paled: 240 to 201 at 2160 lines.
    """
    planes = taped(capsys, (height * 4 // 3, height), "lum=16:cb=128:cr=240")
    inside = planes[:, :, height // 8 : height * 7 // 8, height // 4 : -height // 4]
    luma, *colours = (spread(inside[:, plane]) for plane in range(3))
    assert luma == pytest.approx(219 / 10 ** (43 / 20), rel=0.05)
    assert colours == pytest.approx([224 / 10 ** (40 / 20)] * 2, rel=0.12)  # few grains, so large
    assert mean(inside, (0, 2, 3)) == pytest.approx([16, 128, 240], abs=0.8)


def test_a_full_range_pictures_noise_is_as_strong(capsys: pytest.CaptureFixture[str]) -> None:
    planes = taped(capsys, (640, 480), "lum=128:cb=128:cr=128", tag="pc")
    assert spread(planes[:, 0, 60:400, 100:-100]) == pytest.approx(255 / 10 ** (43 / 20), rel=0.05)


@pytest.mark.parametrize("codec", ["ffv1", "h264", "hevc", "vp9"])
def test_a_full_range_stays(capsys: pytest.CaptureFixture[str], ffprobe: str, codec: str) -> None:
    """Said of the output, black its 0; a white of 255, made limited in 16 bits, came out 254."""
    white = "format=yuv420p,setparams=range=pc,geq=lum=250:cb=128:cr=128"
    still = f"color=gray:s=320x480:r=10:d=0.4,{white}"
    held = drawn("in.mkv", still, *FFV1, "-frames:v", "4", "-color_range", "pc")
    how = ("--vfx", "vhs", "--video-codec", codec)
    assert ff(capsys, "-i", held, *how, "-o", "out.mkv", "-y")[0] == 0
    assert probe(ffprobe, "out.mkv", "stream=color_range") == "pc"
    light = frames_of("ffmpeg", "out.mkv", "gray", (480, 320), 4)
    assert mean(light[:, :460], (0, 1, 2)) == pytest.approx(250, abs=0.2)
    assert float(light[:, 474, :8].max()) < 8


@pytest.mark.parametrize("said", [None, "tv", "pc"])
def test_a_grey_is_full_whatever_is_said(
    capsys: pytest.CaptureFixture[str], said: str | None
) -> None:
    """As ffmpeg takes one: as light after. An AVI's says none."""
    held = f"in.{'avi' if said is None else 'mkv'}"
    tag = "" if said is None else f"setparams=range={said},"
    ranged = () if said is None else ("-color_range", said)
    _ = drawn(held, f"color=gray:s=320x240:r=10:d=0.4,format=gray,{tag}geq=lum=250", *FFV1, *ranged)
    light = frames_of("ffmpeg", held, "gray", (240, 320), 1)
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", f"out.{held[3:]}", "-y")[0] == 0
    out = frames_of("ffmpeg", f"out.{held[3:]}", "gray", (240, 320), 1)
    assert mean(out[:, :220], (0, 1, 2)) == pytest.approx(light.mean(), abs=0.4)


def test_the_depth_is_kept(capsys: pytest.CaptureFixture[str]) -> None:
    """Greys a code of 10 bits apart are a quarter of 8's, at each pixel: their noise is the same."""
    lower, upper = (
        taped(capsys, (640, 480), f"lum={code}:cb=512:cr=512", pix="yuv444p10le")[:, 0]
        for code in (512, 513)
    )
    assert np.abs(upper - lower - 0.25)[:, :460].max() < 0.02


def test_the_lower_halfs_noise_is_its_own(capsys: pytest.CaptureFixture[str]) -> None:
    """Less itself half the height away, its lower half was the upper's negative."""
    light = taped(capsys, (640, 480), "lum=128:cb=128:cr=128")[:, 0]
    upper, lower = light[:, :200], light[:, 240:440]
    shared = float(((upper - upper.mean()) * (lower - lower.mean())).mean())
    assert shared / (spread(upper) * spread(lower)) == pytest.approx(0, abs=0.05)


def edge(line: Image) -> float:
    """Where a rising line passes half its height."""
    half = (float(line[:20].mean()) + float(line[-20:].mean())) / 2
    at = int(np.argmax(line > half))
    before, after = cast("list[float]", line[at - 1 : at + 1].tolist())
    return at - 1 + (half - before) / (after - before)


@pytest.mark.parametrize("sar", [Fraction(1), Fraction(2), Fraction(1, 2)], ids=str)
def test_the_colour_lags_as_shown(capsys: pytest.CaptureFixture[str], sar: Fraction) -> None:
    """A 240th of a 4:3 line, 6 of 1080 lines' pixels as shown, whatever their shape."""
    width = round(1080 / sar)
    side = "lum=128:cb='if(lt(X,W/2),68,188)':cr=128"
    planes = taped(capsys, (width, 1080), side, f"setsar={sar}")
    late = edge(mean(planes[:, 1, 200:900], (0, 1))) - (width - 1) / 2
    assert late * sar == pytest.approx(6, abs=0.6)


@pytest.mark.parametrize("height", [pytest.param(1080, id="S279")])
def test_the_colour_droops(capsys: pytest.CaptureFixture[str], height: int) -> None:
    """The comb's half a line of a field, a line of the frame: 2 px of 1080 lines."""
    planes = taped(capsys, (640, height), "lum=128:cb='if(lt(Y,H/2),68,188)':cr=128")
    down = edge(mean(planes[:, 1, :, 200:600], (0, 2))[: height - 20]) - (height - 1) / 2
    assert down == pytest.approx(2, abs=0.3)


@pytest.mark.parametrize("height", [pytest.param(1080, id="S280")])
def test_the_head_switching_bends_back(capsys: pytest.CaptureFixture[str], height: int) -> None:
    """The bottom 7 of 480 lines late: 5.6 us, a third less each line of a field; black before."""
    side = "lum='if(lt(X,W/2),40,200)':cb=128:cr=128"
    rows = mean(taped(capsys, (1440, height), side)[:, 0], 0)
    late = [edge(cast("Image", rows[at])) - 719.5 for at in range(1060, height)]
    steps = [0.0, *(76 / 13.5 / 52.856 * 1440 * (2 / 3) ** k for k in range(4))]
    want = [
        by for by, count in zip(steps, (4, 4, 5, 4, 3), strict=True) for by in repeat(by, count)
    ]
    assert late == pytest.approx(want, abs=1.5)
    assert float(rows[1066, :120].mean()) == pytest.approx(16, abs=1)


@pytest.mark.parametrize(
    ("pix", "ext"), [("rgba", "png"), ("rgba64be", "png"), ("gbrap16le", "mkv")]
)
def test_colours_hidden_under_a_clear_part_stay_hidden(
    capsys: pytest.CaptureFixture[str], pix: str, ext: str
) -> None:
    """A red disc on a clear green is the one on a clear black, its foot moved with it."""
    disc = "hypot(X-160,Y-270)"  # to the last row

    def out(hidden: int) -> Image:
        planes = f"r='255*lt({disc},90)':g='{hidden}*gte({disc},90)':b=0:a='255*lt({disc},90)'"
        picture = f"color=black:s=320x360,format=rgba,geq={planes}"
        held = drawn(f"in.{ext}", picture, *(FFV1 if ext == "mkv" else ()), "-pix_fmt", pix)
        assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", f"out.{ext}", "-y")[0] == 0
        return rgba("ffmpeg", f"out.{ext}", (320, 360)).astype(np.float64)

    on_green, on_black = out(255), out(0)
    alpha = on_black[..., 3]
    seen = alpha[..., None] > 0
    assert np.array_equal(np.where(seen, on_green, 0), np.where(seen, on_black, 0))
    solid = alpha > 127
    middle, foot, moved = (
        np.flatnonzero(cast("Image", solid[row])).tolist() for row in (270, 354, 355)
    )
    assert middle == list(range(71, 250))
    assert moved[0] - foot[0] == pytest.approx(
        51 + 3, abs=1
    )  # the disc 3 columns narrower a row on


@pytest.mark.parametrize("sar", ["1/300", "300"])
def test_a_pixels_shape_past_all_reason(capsys: pytest.CaptureFixture[str], sar: str) -> None:
    """Past chromashift's 255 columns, past the width."""
    _ = taped(capsys, (64, 480), "lum=128:cb=128:cr=128", f"setsar={sar}")


def test_a_shapes_edge_is_of_its_own_colour(capsys: pytest.CaptureFixture[str]) -> None:
    """A red square, red under its clear ground too: red to its edge, as clear as the light is soft."""
    square = "r=255:g=0:b=0:a='255*between(X,160,480)*between(Y,100,400)'"
    held = drawn("in.png", f"color=black:s=640x480,format=rgba,geq={square}")
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", "out.png", "-y")[0] == 0
    pixels = rgba("ffmpeg", "out.png", (640, 480)).astype(np.float64)
    across = mean(pixels[150:350, 159:482], 0)  # to where it is a tenth clear
    assert np.abs(across[:, :3] - np.array([253, 1, 1])).max() < 4


@pytest.mark.parametrize(("pix", "out"), [("rgba", "png"), ("yuva444p10le", "mkv")])
def test_an_opaque_picture_stays_opaque(
    capsys: pytest.CaptureFixture[str], pix: str, out: str
) -> None:
    """Though its format holds an alpha: black before the moved rows, not a hole."""
    codec = FFV1 if out == "mkv" else ()
    held = drawn(f"in.{out}", f"testsrc2=s=300x240,format={pix}", *codec)
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", f"out.{out}", "-y")[0] == 0
    pixels = rgba("ffmpeg", f"out.{out}", (300, 240))
    assert int(pixels[..., 3].min()) == 255
    assert int(pixels[-3, :20, :3].max()) < 40


def test_a_size_that_changes_midway(capsys: pytest.CaptureFixture[str], ffprobe: str) -> None:
    sizes = [
        Path(drawn(f"{w}.ts", f"testsrc2=s={w}x{h}:r=10:d=0.4", *H264)).read_bytes()
        for w, h in ((320, 240), (160, 120))
    ]
    for joined in (sizes, sizes[::-1]):
        _ = Path("in.ts").write_bytes(b"".join(joined))
        assert ff(capsys, "-i", "in.ts", "--vfx", "vhs", "-o", "out.mkv", "-y")[0] == 0
        assert len(probe(ffprobe, "out.mkv", "packet=stream_index").splitlines()) == 8


@pytest.mark.parametrize("pix", ["rgb24", "rgba"])
def test_an_images_profile_is_kept(capsys: pytest.CaptureFixture[str], pix: str) -> None:
    held = drawn("in.png", f"testsrc2=s=64x480,format={pix},iccgen")
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", "out.png", "-y")[0] == 0
    assert b"iCCP" in Path("out.png").read_bytes()


@pytest.mark.parametrize("pix", ["yuv420p10le", "yuva444p10le"])
def test_a_videos_colours_keep_their_names(
    capsys: pytest.CaptureFixture[str], ffprobe: str, pix: str
) -> None:
    named = "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc:range=tv"
    held = drawn("in.mkv", f"testsrc2=s=64x480:d=0.1,format={pix},{named}", *FFV1)
    assert ff(capsys, "-i", held, "--vfx", "vhs", "-o", "out.mkv", "-y")[0] == 0
    asked = "stream=pix_fmt,color_range,color_space,color_transfer,color_primaries"
    assert probe(ffprobe, "out.mkv", asked) == f"{pix}xtvxbt2020ncxarib-std-b67xbt2020"


@pytest.mark.parametrize("after", [(), ("--vfx", "crt"), ("--burn-subs", "c.srt")], ids=str)
def test_a_stamp_on_a_clear_part_is_taped(
    capsys: pytest.CaptureFixture[str], after: tuple[str, ...]
) -> None:
    """The camcorder's, seen past the picture's shape: as clear as the two one after the other.

    Drawn under the picture's own alpha it was gone there; counted again after, hard at its edges.
    """
    _ = Path("c.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    square = "lum=400:cb=512:cr=512:a='1023*between(X,192,448)*between(Y,144,336)'"
    held = drawn("in.mkv", f"color=black:s=640x480,format=yuva444p10le,geq={square}", *FFV1)
    stamp = ("--vfx", "camcorder:date=1999-07-04,time=17:30:00")

    def alpha(source: str, out: str, *how: str) -> Image:
        assert ff(capsys, "-i", source, *how, "-o", out, "-y")[0] == 0
        return rgba("ffmpeg", out, (640, 480))[..., 3].astype(np.float64)

    _ = alpha(held, "stamped.mkv", *stamp)
    _ = alpha("stamped.mkv", "taped.mkv", "--vfx", "vhs")
    apart = alpha("taped.mkv", "apart.mkv", *(after or ("--vfx", "invert")))  # of no alpha
    at_once = alpha(held, "at_once.mkv", *stamp, "--vfx", "vhs", *after)
    assert at_once[20:60, 20:120].max() > 250  # PLAY, over a clear part
    # but the foot, where a burned line keeps off the stamp
    assert np.abs(at_once - apart)[:400].max() <= 2
