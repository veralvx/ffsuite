"""The dither's palette and threshold, on what they give (decisions.md: A dither's threshold)."""

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest

from ffman.effects.dither import use_palette
from ffman.graph import Labels, Open
from tests.support.measures import frames_of, rgba, srgb_light
from tests.support.media import drawn, ff, probe

if TYPE_CHECKING:
    from numpy.typing import NDArray

SIZE = (96, 64)
INSIDE = "between(X\\,20\\,75)*between(Y\\,16\\,47)"


def cut_out(name: str, seen: str, hidden: str) -> str:
    """``seen`` in a box, ``hidden`` under the clear part round it: geq's, of r, g and b alike."""
    planes = ":".join(
        f"{plane}='if({INSIDE}\\,{one}\\,{other})'"
        for plane, one, other in zip("rgb", seen.split(";"), hidden.split(";"), strict=True)
    )
    return drawn(name, f"color=black:s=96x64,format=gbrap,geq={planes}:a='255*{INSIDE}'")


def shown(ffmpeg: str, name: str) -> np.ndarray[tuple[int, int], np.dtype[np.int64]]:
    """The visible pixels' colours, of every frame."""
    pixels = frames_of(ffmpeg, name, "rgba", (SIZE[1], SIZE[0], 4)).astype(np.int64)
    return pixels[pixels[..., 3] > 0][:, :3]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("hidden", ["0;0;0", "0;0;255", "X*2;Y*3;255-X"])
def test_a_logo_keeps_its_two_colours(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], hidden: str
) -> None:
    """The hidden colour took one of the two: red and white came out in their mean."""
    logo = cut_out("logo.png", "255;255*gt(X\\,47);255*gt(X\\,47)", hidden)
    assert ff(capsys, "-i", logo, "--vfx", "dither:2", "-o", "o.png", "-y")[0] == 0
    assert np.unique(shown(ffmpeg, "o.png"), axis=0).tolist() == [[255, 0, 0], [255, 255, 255]]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "asked",
    [
        ("--vfx", "dither"),
        ("--vfx", "blur:2", "--vfx", "dither"),
        ("--vfx", "invert", "--vfx", "dither"),
    ],
    ids=["alone", "blurred", "inverted"],
)
def test_a_hidden_colour_changes_no_palette(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], asked: tuple[str, ...]
) -> None:
    seen: list[list[list[int]]] = []
    for name, hidden in (("a.png", "0;0;0"), ("b.png", "X*2;Y*3;255-X")):
        held = cut_out(name, "X*2;128+Y;255-X*2", hidden)
        assert ff(capsys, "-i", held, *asked, "-o", "o.png", "-y")[0] == 0
        seen.append(shown(ffmpeg, "o.png").tolist())
    assert seen[0] == seen[1]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_gif_s_hidden_colours_take_none_of_its_palette(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    taken: list[int] = []
    for hidden in ("0;0;0", "X*2;Y*3;255-X"):
        held = cut_out("a.png", "X*3-40;Y*7-90;200-X", hidden)
        assert ff(capsys, "-i", held, "-w", "96", "-o", "o.gif", "-y")[0] == 0
        taken.append(len(np.unique(shown(ffmpeg, "o.gif"), axis=0)))
    assert taken[0] == taken[1] > 250  # of 255: two boxes may share a mean


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_black_stays_black_beside_dark_greys(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """8 codes, a small step in the light, are a large one here: black was speckled with grey.

    Of 16 colours the threshold's half is 0.32 / 16^(2/3) / 2 = 0.025 of the root of the light, its
    cube a light of 0.000016, less than half a code of sRGB's.
    """
    dark = (
        "geq=r='if(lt(X\\,48)\\,0\\,X/4)':g='if(lt(X\\,48)\\,0\\,X/4)':b='if(lt(X\\,48)\\,0\\,X/4)'"
    )
    held = drawn("d.png", f"color=black:s=96x64,format=gbrp,{dark}")
    assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    out = frames_of(ffmpeg, "o.png", "rgb24", (64, 96, 3))
    assert np.unique(out[0, :, :48]).tolist() == [0]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_the_threshold_reaches_as_far_as_the_palette_is_small(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Black to white in two greys, codes 61 and 191: a column holds both over 0.2 of the scale.

    By the cube root of the light they are 0.360 and 0.805, their middle 0.583; half of
    0.32 / 2^(2/3) each side of it, 0.482 to 0.683, codes 94 to 153. It was 8 codes each side.
    """
    ramp = drawn("r.png", "color=black:s=256x64,format=gbrp,geq=r=X:g=X:b=X")
    assert ff(capsys, "-i", ramp, "--vfx", "dither:2", "-o", "o.png", "-y")[0] == 0
    out = frames_of(ffmpeg, "o.png", "gray", (64, 256))
    assert np.unique(out).tolist() == [61, 191]
    both = [x for x in range(256) if len(np.unique(out[:, :, x])) > 1]
    assert 94 <= both[0] <= 97
    assert 150 <= both[-1] <= 153


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_flat_colours_of_no_more_than_the_palette_are_left(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    corners = "geq=r='255*gt(X\\,47)':g='255*gt(Y\\,31)':b='255*mod(trunc(X/24)\\,2)'"
    flat = drawn("f.png", f"color=black:s=96x64,format=gbrp,{corners}")
    assert ff(capsys, "-i", flat, "--vfx", "dither:8", "-o", "o.png", "-y")[0] == 0
    before, after = (frames_of(ffmpeg, name, "rgb24", (64, 96, 3)) for name in ("f.png", "o.png"))
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_flat_colours_nearer_than_the_threshold_are_left(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Four near greys, each in the palette: the threshold alone put dots on four in ten pixels."""
    grey = "110+18*trunc(X/24)"
    flat = drawn("f.png", f"color=black:s=96x64,format=gbrp,geq=r='{grey}':g='{grey}':b='{grey}'")
    assert ff(capsys, "-i", flat, "--vfx", "dither:4", "-o", "o.png", "-y")[0] == 0
    before, after = (frames_of(ffmpeg, name, "rgb24", (64, 96, 3)) for name in ("f.png", "o.png"))
    assert np.array_equal(before, after)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_wholly_clear_frame_takes_no_colour(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A red and white title for one frame in five, black hidden under the other four."""
    planes = "geq=r='255*eq(N\\,2)':g='255*eq(N\\,2)*gt(X\\,47)':b='255*eq(N\\,2)*gt(X\\,47)'"
    source = f"color=black:s=96x64:r=5:d=1,format=gbrap,{planes}:a='255*eq(N\\,2)'"
    held = drawn("t.mkv", source, "-frames:v", "5", "-c:v", "ffv1")
    asked = ("--vfx", "dither:2", "--video-codec", "ffv1")
    assert ff(capsys, "-i", held, *asked, "-o", "o.mkv", "-y")[0] == 0
    out = frames_of(ffmpeg, "o.mkv", "rgba", (64, 96, 4))
    assert len(out) == 5
    assert np.unique(out[2:3].reshape(-1, 4), axis=0).tolist() == [
        [255, 0, 0, 255],
        [255, 255, 255, 255],
    ]
    assert not out[[0, 1, 3, 4], ..., 3].any()


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_picture_wholly_clear_is_dithered(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """No frame of it is seen, none left to make a palette of: a black one's."""
    held = drawn("n.png", "color=blue@0:s=96x64,format=rgba")
    assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    assert not rgba(ffmpeg, "o.png", SIZE)[..., 3].any()


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_gif_s_palette_is_of_the_pixels_it_draws(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pixel under half clear is not drawn: what it hides, clear or faint, changes nothing."""
    seen: list[list[list[int]]] = []
    for alpha in (0, 100):
        planes = "geq=r='X*2':g='Y*3':b='255-X*2'"
        source = f"color=black:s=96x64,format=gbrap,{planes}:a='if({INSIDE}\\,255\\,{alpha})'"
        held = drawn("h.png", source)
        assert ff(capsys, "-i", held, "-w", "96", "-o", "o.gif", "-y")[0] == 0
        seen.append(shown(ffmpeg, "o.gif").tolist())
    assert seen[0] == seen[1]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_dither_keeps_an_icc_profile(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    held = drawn("i.png", "testsrc2=s=96x64,format=gbrp,iccgen")
    assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    for name in ("i.png", "o.png"):
        assert "ICC profile" in probe(ffprobe, name, "frame_side_data=side_data_type")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_flat_colour_palettegen_rounds_is_left(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Blue 10 comes back from palettegen's Oklab a code redder: no reason for dots."""
    held = drawn(
        "n.png", "color=black:s=96x64,format=gbrp,geq=r=0:g=0:b='if(lt(X\\,48)\\,10\\,40)'"
    )
    assert ff(capsys, "-i", held, "--vfx", "dither:2", "-o", "o.png", "-y")[0] == 0
    out = frames_of(ffmpeg, "o.png", "rgb24", (64, 96, 3))
    assert np.array_equal(out, np.broadcast_to(out[:, :1], out.shape))
    assert np.unique(out[:, :, :48, 2]).tolist() == [10]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_gif_s_dither_is_of_the_pixels_it_draws(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A red and white logo in a shadow of 100 of 255, which a GIF drops and a PNG keeps."""
    planes = f"r='if({INSIDE}\\,255\\,X*2)':g='255*gt(X\\,47)*{INSIDE}':b='if({INSIDE}\\,255*gt(X\\,47)\\,255-X)'"
    alpha = f"if({INSIDE}\\,255\\,100)"
    held = drawn("s.png", f"color=black:s=96x64,format=gbrap,geq={planes}:a='{alpha}'")
    assert ff(capsys, "-i", held, "--vfx", "dither:2", "-w", "96", "-o", "o.gif", "-y")[0] == 0
    assert np.unique(shown(ffmpeg, "o.gif"), axis=0).tolist() == [[255, 0, 0], [255, 255, 255]]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_frame_faint_in_a_gif_takes_no_colour(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Blue, under half opaque all over, for four frames in five: none of it is drawn."""
    planes = "geq=r='255*eq(N\\,2)':g='255*eq(N\\,2)*gt(X\\,47)':b='if(eq(N\\,2)\\,255*gt(X\\,47)\\,255)'"
    source = f"color=black:s=96x64:r=5:d=1,format=gbrap,{planes}:a='if(eq(N\\,2)\\,255\\,100)'"
    held = drawn("t.mkv", source, "-frames:v", "5", "-c:v", "ffv1")
    assert ff(capsys, "-i", held, "--vfx", "dither:2", "-w", "96", "-o", "o.gif", "-y")[0] == 0
    assert np.unique(shown(ffmpeg, "o.gif"), axis=0).tolist() == [[255, 0, 0], [255, 255, 255]]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_one_pixel_seen_has_its_colour(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:
    """A frame 99.98% clear is not one wholly clear, whose palette is black."""
    one = "255*eq(X\\,50)*eq(Y\\,40)"
    held = drawn(
        "1.png", f"color=black:s=96x64,format=gbrap,geq=r='{one}':g=0:b='255-{one}':a='{one}'"
    )
    assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    assert shown(ffmpeg, "o.png").tolist() == [[255, 0, 0]]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_picture_past_the_sample_keeps_its_colours(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """640x360 is 56 times what is sampled of it: a small logo near its foot is still found, whole."""
    seen = "between(X\\,500\\,563)*between(Y\\,300\\,331)"
    white = f"255*{seen}*gt(X\\,531)"
    planes = f"r='255*{seen}':g='{white}':b='if({seen}\\,{white}\\,255-X/3)'"
    held = drawn("b.png", f"color=black:s=640x360,format=gbrap,geq={planes}:a='255*{seen}'")
    assert ff(capsys, "-i", held, "--vfx", "dither:2", "-o", "o.png", "-y")[0] == 0
    out = rgba(ffmpeg, "o.png", (640, 360))
    colours = np.unique(out[out[..., 3] > 0][:, :3], axis=0)
    assert colours.tolist() == [[255, 0, 0], [255, 255, 255]]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_grey_a_code_off_the_palette_s_is_dithered(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """In a ramp of 61 dark greys: only a plane or two a code off is palettegen's own rounding."""
    ramp = drawn(
        "k.png", "color=black:s=244x64,format=gbrp,geq=r=trunc(X/4):g=trunc(X/4):b=trunc(X/4)"
    )
    assert ff(capsys, "-i", ramp, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    out = frames_of(ffmpeg, "o.png", "gray", (64, 244))
    codes: list[list[float]] = [
        np.unique(out[:, :, 4 * code : 4 * code + 4]).tolist() for code in range(61)
    ]
    kept = [code for code in range(20, 60) if codes[code] == [code]]
    assert len(kept) > 4  # of the palette's 16
    assert all(len(codes[code + 1]) > 1 for code in kept)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("out", ["o.png", "o.gif"])
def test_a_small_detail_is_seen(ffmpeg: str, capsys: pytest.CaptureFixture[str], out: str) -> None:
    """Four red pixels of 230,400, under a clear strip: a sample of the picture alone lost them."""
    red = "between(X\\,500\\,501)*between(Y\\,200\\,201)"
    planes = f"r=232:g='232*(1-{red})':b='232*(1-{red})':a='255*gt(Y\\,19)'"
    held = drawn("d.png", f"color=black:s=640x360,format=gbrap,geq={planes}")
    asked = ("--vfx", "dither:4", "-w", "640")
    assert ff(capsys, "-i", held, *asked, "-o", out, "-y")[0] == 0
    pixels = rgba(ffmpeg, out, (640, 360))
    assert np.array_equal(pixels[200:201, 500], [[232, 0, 0, 255]])
    assert np.array_equal(pixels[300:301, 100], [[232, 232, 232, 255]])


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_an_alpha_that_hides_nothing_changes_nothing(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    pictures: list[np.ndarray[tuple[int, int, int], np.dtype[np.int64]]] = []
    for name, pix_fmt in (("a.png", "rgba"), ("b.png", "rgb24")):
        _ = drawn(name, f"testsrc2=s=320x240,format={pix_fmt}")
        assert ff(capsys, "-i", name, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
        pictures.append(rgba(ffmpeg, "o.png", (320, 240)))
    assert np.array_equal(pictures[0], pictures[1])


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "red", ["between(Y\\,0\\,8)*gte(X\\,320)", "between(X\\,500\\,519)*between(Y\\,99\\,118)"]
)
def test_a_faint_colour_is_seen(ffmpeg: str, capsys: pytest.CaptureFixture[str], red: str) -> None:
    """A strip, then a square, of alpha 120 by a blue gradient: red, whichever of it is sampled."""
    planes = f"r='255*{red}':g='255*(1-{red})*gte(X\\,320)':b='(1-{red})*lt(X\\,320)*X/2'"
    held = drawn(
        "f.png",
        f"color=black:s=640x360,format=gbrap,geq={planes}:a='if({red}\\,120\\,255*lt(X\\,320))'",
    )
    assert ff(capsys, "-i", held, "--vfx", "dither", "-o", "o.png", "-y")[0] == 0
    pixels = rgba(ffmpeg, "o.png", (640, 360))
    faint = pixels[pixels[..., 3] == 120][:, :3]
    assert np.unique(faint, axis=0).tolist() == [[255, 0, 0]]


@pytest.mark.usefixtures("here")
def test_the_lightest_codes_are_moved_as_the_rest(ffmpeg: str) -> None:
    """By Oklab's scale worked out here, white its 1: read as past what lutrgb gives, it was dark.

    Reds over a palette of every red, each of a green the picture has none of: none is left alone.
    """
    reds = np.arange(256, dtype=np.uint8)
    none = np.zeros_like(reds)
    planes = [none.repeat(8), none.repeat(8), reds.repeat(8)]  # g, b, r
    raw = b"".join(plane.tobytes() * 8 for plane in planes)
    own = ("-f", "rawvideo", "-pix_fmt", "gbrp")
    _ = Path("palette.raw").write_bytes(b"".join(p.tobytes() for p in (none + 2, none, reds)))
    graph = use_palette(Open(("0:v",)), "1:v", "16", Labels()).close("v").render()
    sources = (*own, "-s", "2048x8", "-i", "-", *own, "-s", "16x16", "-i", "palette.raw")
    made = subprocess.run(  # noqa: S603 -- ffmpeg, on ffman's own graph
        [ffmpeg, "-v", "error", *sources, "-filter_complex", graph, "-map", "[v]", *own, "-"],
        input=raw,
        capture_output=True,
        check=True,
    )
    out: NDArray[np.uint8] = np.frombuffer(made.stdout, np.uint8)
    red = np.split(out, 3)[2].reshape(8, 256, 8)

    bayer = np.zeros((1, 1))
    for _ in range(3):
        bayer = np.block([[4 * bayer, 4 * bayer + 2], [4 * bayer + 3, 4 * bayer + 1]])
    threshold = 0.32 * 16 ** (-2 / 3) * ((bayer + 0.5) / 64 - 0.5)
    root = np.cbrt(srgb_light(reds / 255))[None, :, None] + threshold[:, None, :]
    light = np.clip(root, 0, 1) ** 3
    code = np.where(light <= 0.0031308, 12.92 * light, 1.055 * light ** (1 / 2.4) - 0.055)
    assert np.allclose(red[:, 200:], np.round(255 * code[:, 200:]), rtol=0, atol=1)
