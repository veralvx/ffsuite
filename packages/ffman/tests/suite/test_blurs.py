"""run.sh's blurs: on light, round; and --bblur auto's detail (G3). Ids: the bash checks' numbers.

A blur averages light: gamma-encoded, a fine black/white pattern kept 38% of
it, and a red|green edge dipped below red's own luminance. The PNGs are sRGB.
"""

import numpy as np
import pytest

from tests.support.measures import border_detail, frames_of, light, red_green_dip, roundness
from tests.support.media import GEN, drawn, ff, probe, tool


@pytest.fixture
def pattern() -> str:
    """run.sh's chk.png: a one-pixel black/white checkerboard, 640x360 (in the test's directory)."""
    checker = "format=gray,geq=lum='255*mod(X+Y\\,2)'"
    _ = tool(
        *GEN,
        "-f",
        "lavfi",
        "-i",
        "color=black:s=640x360",
        "-vf",
        checker,
        "-frames:v",
        "1",
        "chk.png",
    )
    return "chk.png"


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_blur_keeps_the_light(
    pattern: str, ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S286
    assert ff(capsys, "-i", pattern, "--vfx", "blur:8", "-o", "chkb.png", "-y")[0] == 0
    before, after = light(ffmpeg, ffprobe, pattern), light(ffmpeg, ffprobe, "chkb.png", (40, 320))
    assert before * 0.98 < after < before * 1.02, (before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_bar_blur_keeps_the_light(
    pattern: str, ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S287
    assert (
        ff(capsys, "-i", pattern, "-a", "9:16", "-w", "360", "--bblur", "-o", "chkbb.png", "-y")[0]
        == 0
    )
    before, border = light(ffmpeg, ffprobe, pattern), light(ffmpeg, ffprobe, "chkbb.png", (5, 90))
    assert before * 0.97 < border < before * 1.03, (before, border)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_no_dark_band_where_red_meets_green(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S288
    green = "drawbox=x=320:y=0:w=320:h=360:c=0x00FF00:t=fill"
    _ = tool(
        *GEN, "-f", "lavfi", "-i", "color=red:s=640x360", "-vf", green, "-frames:v", "1", "rg.png"
    )
    assert ff(capsys, "-i", "rg.png", "--vfx", "blur:12", "-o", "rgb.png", "-y")[0] == 0
    lowest, red = red_green_dip(ffmpeg, "rgb.png")
    assert lowest >= red - 0.005, (lowest, red)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_blur_is_round_on_screen(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:  # S289
    # on non-square pixels, a round blur on screen: sigma / SAR across
    dot = "drawbox=x=158:y=118:w=4:h=4:c=white:t=fill,setsar=2/1"
    _ = tool(
        *GEN,
        "-f",
        "lavfi",
        "-i",
        "color=black:s=320x240:r=10:d=0.3",
        "-vf",
        dot,
        "-c:v",
        "ffv1",
        "-pix_fmt",
        "yuv444p",
        "ana.mkv",
    )
    assert ff(capsys, "-i", "ana.mkv", "--vfx", "blur:10", "-o", "anab.mkv", "-y")[0] == 0
    assert abs(roundness(ffmpeg, "anab.mkv") - 1) < 0.05


@pytest.fixture
def detailed() -> str:
    """run.sh's det.mp4: random 8 px blocks (detail at the scales a blur removes, as a photo has)."""
    # geq's random() follows its slicing -- 8 threads draw other blocks than 1 -- so it runs in the
    # main graph, on one thread: the same blocks on any machine (a lavfi input's graph takes the cores)
    blocks = "format=gray,geq=lum='random(1)*255',scale=1920:1080:flags=neighbor"
    source = (
        "-f",
        "lavfi",
        "-i",
        "nullsrc=s=240x135:r=25:d=0.4",
        "-filter_threads",
        "1",
        "-vf",
        blocks,
    )
    _ = tool(*GEN, *source, "-c:v", "libx264", "-pix_fmt", "yuv420p", "det.mp4")
    return "det.mp4"


def detail_ratio(ffmpeg: str, capsys: pytest.CaptureFixture[str], source: str, sigma: str) -> float:
    """The border's detail at 360x640 over at 180x320, with ``-b sigma``: 1 is the same blur."""
    for width, out in (("180", "d1.mp4"), ("360", "d2.mp4")):
        assert (
            ff(capsys, "-i", source, "-o", out, "-a", "9:16", "-w", width, "-b", sigma, "-y")[0]
            == 0
        )
    return border_detail(ffmpeg, "d2.mp4") / border_detail(ffmpeg, "d1.mp4")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_auto_blurs_the_same_at_any_size(
    detailed: str, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S202
    ratio = detail_ratio(ffmpeg, capsys, detailed, "auto")
    assert 0.85 < ratio < 1.15, ratio


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_fixed_sigma_does_not(
    detailed: str, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S203
    ratio = detail_ratio(ffmpeg, capsys, detailed, "6")
    assert ratio > 1.3, ratio


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("sigma", ["90", "200", "1024"])
def test_a_large_blur_leaves_a_plain_picture_plain(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], sigma: str
) -> None:
    # gblur's floats overflowed: white from 90, black at 400
    plain = drawn("g.png", "color=gray:s=64x48")
    assert ff(capsys, "-i", plain, "--vfx", f"blur:{sigma}", "-o", "o.png", "-y")[0] == 0
    before, after = (frames_of(ffmpeg, p, "gray", (48, 64)) for p in (plain, "o.png"))
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_bars_of_a_large_auto_blur_are_the_pictures(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = drawn("p.png", "color=gray:s=108x192")
    asked = ("-w", "3840", "-a", "16:9", "--bblur")
    status, notes = ff(capsys, "-i", plain, *asked, "-o", "o.png", "-y")
    assert (status, "sigma 111.0" in notes) == (0, True)
    assert np.unique(frames_of(ffmpeg, "o.png", "gray", (2160, 3840))).size == 1


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_large_blur_on_tall_pixels(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:
    # 2048 across: past gblur's 1024, which refused it
    tall = drawn("t.mkv", "color=gray:s=2100x16,setsar=1/2", "-c:v", "ffv1")
    asked = ("--vfx", "blur:1024", "--video-codec", "ffv1")
    assert ff(capsys, "-i", tall, *asked, "-o", "o.mkv", "-y")[0] == 0
    before, after = (frames_of(ffmpeg, p, "gray", (16, 2100)) for p in (tall, "o.mkv"))
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["gray", "gray10le"])
def test_a_blur_keeps_the_darkest_codes(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str
) -> None:
    """Forty codes from black, 32 pixels each: the middle of each, past the blur's reach, is kept."""
    # in 16 bits of light the first were one: of 10 bits, 0 to 9 all black
    steps = f"color=black:s=1280x16,format={pix_fmt},geq=lum='trunc(X/32)'"
    dark = drawn("d.mkv", steps, "-c:v", "ffv1")
    asked = ("--vfx", "blur:1", "--video-codec", "ffv1")
    assert ff(capsys, "-i", dark, *asked, "-o", "o.mkv", "-y")[0] == 0
    before, after = (
        frames_of(ffmpeg, p, "gray16le", (16, 1280))[0, 8, 16::32] for p in (dark, "o.mkv")
    )
    assert np.unique(before).size == 40
    assert np.array_equal(before, after)


# a white square, its surroundings clear over a green none should see
CLEAR = (
    "color=green@0:s=96x96,format=rgba,drawbox=32:32:32:32:white@1:t=fill:replace=1,"
    "format={pix_fmt}"
)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("asked", [("--vfx", "blur:4"), ("-w", "96", "-H", "192", "-b", "4")])
@pytest.mark.parametrize(("pix_fmt", "ext"), [("rgba", "png"), ("gbrap16le", "mkv")])
def test_a_clear_parts_colours_never_show(
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    asked: tuple[str, ...],
    pix_fmt: str,
    ext: str,
) -> None:
    """Filter Effects 1, 9.1: blurred premultiplied -- the edge soft, all it shows the square's."""
    codec = () if ext == "png" else ("-c:v", "ffv1")
    source, out = drawn(f"c.{ext}", CLEAR.format(pix_fmt=pix_fmt), *codec), f"o.{ext}"
    into = () if ext == "png" else ("--video-codec", "ffv1")
    assert ff(capsys, "-i", source, *asked, *into, "-o", out, "-y")[0] == 0
    height = 192 if "-H" in asked else 96
    seen = frames_of(ffmpeg, out, "rgba", (height, 96, 4)).reshape(-1, 4)
    alpha = seen[:, 3]
    codes = set(alpha.astype(np.uint8).tobytes())
    assert (min(codes), max(codes)) == (0, 255)
    assert len(codes) > 20  # soft: it was the square's own, all or nothing
    shown = seen[alpha > 8, :3]
    assert np.all(shown >= 250)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("depth", ["rgb24", "rgb48be"])
@pytest.mark.parametrize(
    "effects", [("blur",), ("blur", "pixelate"), ("camcorder", "blur"), ("crt",)]
)
def test_an_image_keeps_its_depth(
    ffprobe: str, capsys: pytest.CaptureFixture[str], depth: str, effects: tuple[str, ...]
) -> None:
    held = drawn("i.png", "testsrc2=s=64x48", "-pix_fmt", depth)
    asked = [arg for name in effects for arg in ("--vfx", name)]
    assert ff(capsys, "-i", held, *asked, "-o", "o.png", "-y")[0] == 0
    assert probe(ffprobe, "o.png", "stream=pix_fmt") == depth


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_dither_colours_a_faint_picture_as_well_as_an_opaque_one(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # paletteuse gave every pixel under half clear one colour; the palettes differ a little, a
    # faint pixel being counted by its alpha (decisions.md: A palette's hidden colours)
    off: list[float] = []
    for name, alpha in (("faint.png", 100), ("whole.png", 255)):
        held = drawn(name, f"testsrc2=s=96x64,format=gbrap,lutrgb=a={alpha}")
        assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
        given, made = (frames_of(ffmpeg, path, "rgb24", (64, 96, 3)) for path in (held, "o.png"))
        assert len(np.unique(made.reshape(-1, 3), axis=0)) == 16
        off.append(float(np.abs(made - given).mean()))
    assert off[0] < 1.1 * off[1]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_picture_that_keeps_no_transparency_is_blurred_as_it_is_seen(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Weighed by an alpha the JPEG drops, the square would spread, solid, over the black."""
    square = "drawbox=32:32:32:32:white@1:t=fill:replace=1"
    clear = drawn("c.png", f"color=black@0:s=96x96,format=rgba,{square}")
    whole = drawn("w.png", f"color=black:s=96x96,format=rgb24,{square}")
    seen: list[bytes] = []
    for source in (clear, whole):
        assert ff(capsys, "-i", source, "--vfx", "blur:4", "-o", "o.jpg", "-y")[0] == 0
        seen.append(frames_of(ffmpeg, "o.jpg", "rgb24", (96, 96, 3)).tobytes())
    assert seen[0] == seen[1]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("size", [(1, 1), (1, 4), (1, 40), (2, 300), (16, 300), (100, 1), (100, 3)])
def test_a_small_picture_blurred(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], size: tuple[int, int]
) -> None:
    """gblur's vector code gave pixels past white, or wrote past its memory."""
    width, height = size
    stripes = f"color=black:s={width}x{height},format=gray,geq=lum='64+128*mod(X+Y\\,2)'"
    held = drawn("s.png", stripes)
    assert ff(capsys, "-i", held, "--vfx", "blur:3", "-o", "o.png", "-y")[0] == 0
    seen = frames_of(ffmpeg, "o.png", "gray", (height, width))
    if size == (1, 1):
        assert seen.tolist() == [[[64]]]
    else:  # the light of 64 and of 192, and between them (sRGB): 0.051, 0.527: 0.289, a code of 146
        inner = seen[:, height // 3 : height - height // 3, width // 3 : width - width // 3]
        assert np.all(abs(inner - 146) <= 12)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("asked", [("--vfx", "blur:4"), ("-w", "96", "-H", "192", "-b", "4")])
def test_a_greys_soft_edge_is_as_grey(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], asked: tuple[str, ...]
) -> None:
    """Weighed again by zscale around its curve, it turned white where clear."""
    square = "color=black@0:s=96x96,format=rgba,drawbox=32:32:32:32:0x808080@1:t=fill:replace=1"
    assert ff(capsys, "-i", drawn("g.png", square), *asked, "-o", "o.png", "-y")[0] == 0
    seen = frames_of(ffmpeg, "o.png", "rgba", (192 if "-H" in asked else 96, 96, 4)).reshape(-1, 4)
    assert np.all(abs(seen[seen[:, 3] > 8, :3] - 128) <= 1)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("effect", ["blur:3", "pixelate:3"])
def test_a_grey_image_averaged_is_grey(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], effect: str
) -> None:
    """Dithered to 8 bits plane by plane, 550 of its pixels were tinted."""
    held = drawn("g.png", "testsrc2=s=250x186,format=gray", "-pix_fmt", "gray")
    assert ff(capsys, "-i", held, "--vfx", effect, "-o", "o.png", "-y")[0] == 0
    seen = frames_of(ffmpeg, "o.png", "rgb24", (186, 250, 3))
    assert np.array_equal(seen.max(axis=-1), seen.min(axis=-1))


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("sigma", ["0.0001", "0.001"])
def test_a_blur_too_small_to_see_changes_nothing(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], sigma: str
) -> None:
    held = drawn("i.png", "testsrc2=s=64x48", "-pix_fmt", "rgb24")
    assert ff(capsys, "-i", held, "--vfx", f"blur:{sigma}", "-o", "o.png", "-y")[0] == 0
    before, after = (frames_of(ffmpeg, name, "rgb24", (48, 64, 3)) for name in (held, "o.png"))
    assert np.max(abs(before - after)) <= 1


_KEEPING = ("blur", "pixelate", "invert", "chromatic-aberration", "halation", "dither")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["rgb24", "rgba"])
@pytest.mark.parametrize("kind", ["png", "apng"])
@pytest.mark.parametrize(
    "asked",
    [
        *(("--vfx", name) for name in _KEEPING),
        ("-w", "64", "-H", "96", "-b"),
    ],
)
def test_an_effect_keeps_an_icc_profile(
    ffprobe: str,
    capsys: pytest.CaptureFixture[str],
    pix_fmt: str,
    kind: str,
    asked: tuple[str, ...],
) -> None:
    """An animated PNG's too, which ffprobe names apart: no image to ffman, it lost it."""
    many = ("-frames:v", "2", "-f", "apng") if kind == "apng" else ()
    wide = "iccgen=color_primaries=smpte432:color_trc=iec61966-2-1"
    held = drawn("p3.png", f"testsrc2=s=64x48,format={pix_fmt},{wide}", *many)
    for name in (held, "o.png"):
        if name != held:
            assert ff(capsys, "-i", held, *asked, "-o", name, "-y")[0] == 0
        assert "ICC profile" in probe(ffprobe, name, "frame_side_data=side_data_type")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "asked", [("--vfx", "pixelate:16"), ("--vfx", "blur:1"), ("--vfx", "invert")]
)
@pytest.mark.parametrize("bits", [10, 16])
def test_a_deep_grey_is_no_lighter(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str], bits: int, asked: tuple[str, ...]
) -> None:
    """Flat bars come back as they were: swscale's deep grey was a 256th lighter, white clipped."""
    pix_fmt = f"gray{bits}le"
    bars = f"nullsrc=s=256x32,format={pix_fmt},geq=lum='floor(X/16)*{2**bits - 1}/15'"
    bars += ",setparams=colorspace=bt709:range=pc"
    held = drawn("bars.mkv", bars, "-c:v", "ffv1", "-pix_fmt", pix_fmt)
    assert ff(capsys, "-i", held, *asked, "--video-codec", "ffv1", "-o", "o.mkv", "-y")[0] == 0
    was, now = (
        frames_of(ffmpeg, name, "gray16le", (32, 256))[:, 16, 8::16] for name in (held, "o.mkv")
    )
    wanted = 65535 - was if "invert" in asked else was
    assert np.allclose(now, wanted, rtol=0, atol=65535 / 1023)  # a code of 10 bits
    assert probe(ffprobe, "o.mkv", "stream=color_space") == "bt709"  # its own, not RGB's


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_an_effect_draws_on_a_transparent_image_of_no_aspect_said(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The colours said one, their alpha none, and ffmpeg joins no two unlike."""
    held = drawn("bare.png", "testsrc2=s=64x48,format=rgba,setsar=0")
    assert ff(capsys, "-i", held, "--vfx", "chromatic-aberration", "-o", "o.png", "-y")[0] == 0
