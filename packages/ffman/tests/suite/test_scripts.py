"""A script over a transparent picture, against "over" worked out in numpy (graph/script.py)."""

import subprocess
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np
import pytest

from ffman.graph import Filter, Labels, Open
from ffman.graph.script import Held, burned, halving
from tests.support.measures import rgba
from tests.support.media import drawn, ff, probe, raw, tool
from tests.support.probed import video

if TYPE_CHECKING:
    from numpy.typing import NDArray

SCRIPT: Final = r"""[Script Info]
ScriptType: v4.00+
PlayResX: 384
PlayResY: 288
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: S,IBM Plex Mono,60,&H000000FF,&H000000FF,&H00FF0000,&H80000000,-1,0,0,0,100,100,0,7,1,3,4,5,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,S,,0,0,0,,Soft {\alpha&H60&}edges
"""
FONTS: Final = files("ffman") / "fonts"
FFV1: Final = ("-c:v", "ffv1")
HALVED: Final = {"yuva420p": (2, 2), "yuva422p": (2, 1)}

type Planes = list[NDArray[np.float64]]


def filtered(ffmpeg: str, given: Planes, form: str, graph: str) -> Planes:
    """The four planes of a picture through ``graph``."""
    dtype = "<u2" if form.endswith("le") else "u1"
    height = len(given[3])
    width = given[3].size // height
    named = ("tv", "bt709") if form.startswith("yuva") else ("pc", "rgb")
    plain = ("-f", "rawvideo", "-pix_fmt", form)
    said = ("-color_range", named[0], "-colorspace", named[1], "-s", f"{width}x{height}")
    made = subprocess.run(  # noqa: S603 -- ffmpeg, on a graph the test made
        [
            *(ffmpeg, "-v", "error", *plain, *said, "-i", "-"),
            *("-filter_complex", graph, "-map", "[v]", *plain, "-"),
        ],
        input=b"".join(plane.astype(dtype).tobytes() for plane in given),
        capture_output=True,
        check=True,
    )
    assert made.stderr == b""
    codes = np.frombuffer(made.stdout, dtype).astype(np.float64)
    ends = np.cumsum([plane.size for plane in given])[:-1]
    return [
        part.reshape(plane.shape) for part, plane in zip(np.split(codes, ends), given, strict=True)
    ]


def meaned(
    plane: NDArray[np.float64], shape: tuple[int, int], down: int, across: int
) -> NDArray[np.float64]:
    """``plane``, its edges repeated, by the mean of each block of ``down`` by ``across``."""
    height, width = shape
    past = (height * down - plane.shape[0], width * across - plane.shape[1])
    whole = np.pad(plane, ((0, past[0]), (0, past[1])), mode="edge")
    return whole.reshape(height, down, width, across).mean(axis=(1, 3))


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("size", [(384, 288), (385, 287)], ids=str)
@pytest.mark.parametrize(
    "form",
    [
        *("gbrap", "gbrap10le", "gbrap16le", "yuva444p", "yuva444p12le"),
        *("yuva422p", "yuva420p", "yuva420p10le"),
    ],
)
def test_a_script_is_over_a_transparent_picture(
    ffmpeg: str, form: str, size: tuple[int, int]
) -> None:
    """Its own colour where the picture is clear, both by their share where it is half there."""
    width, height = size
    bits = int(form[-4:-2]) if form.endswith("le") else 8
    most = (1 << bits) - 1
    across, down = HALVED.get(form.removesuffix(f"{bits}le"), (1, 1))
    _ = Path("s.ass").write_text(SCRIPT)
    script = Filter("ass", (("filename", "s.ass"), ("fontsdir", str(FONTS))))
    alone = Open(("0:v",), (script,)).close("v").render()
    # clear, opaque, then some of each alpha
    alpha = np.zeros((height, width))
    alpha[:, width // 4 : width // 2] = most
    alpha[:, width // 2 :] = np.random.default_rng(1).integers(0, most + 1, (height, 1))
    small = (-(-height // down), -(-width // across))
    under = [
        np.full(shape, float(int(most * level)))
        for shape, level in zip((alpha.shape, small, small), (0.9, 0.2, 0.3), strict=True)
    ]
    shades = [
        [*(np.full_like(plane, code) for plane in under), np.full_like(alpha, most)]
        for code in (0, most)
    ]
    black, white = (filtered(ffmpeg, shade, form, alone) for shade in shades)
    named = replace(
        video(*size),
        pix_fmt=form,
        color_range="tv" if form.startswith("yuva") else "pc",
        color_space="bt709" if form.startswith("yuva") else None,
    )
    graph = (
        burned(Open(("0:v",)), (script,), Held(form, *size), named, Labels()).close("v").render()
    )
    out = filtered(ffmpeg, [*under, alpha], form, graph)
    naive = filtered(ffmpeg, [*under, alpha], form, alone)

    near = 3 / 255 if bits == 8 else 1 / 255  # a few codes of 8 bits, each step rounded
    for plane, one in enumerate(under):
        # what the script lets be seen: its layers cover halved colours by means of their own
        through = (white[plane] - black[plane]) / most
        block = (1, 1) if plane == 0 else (down, across)
        clear = meaned(alpha, (one.shape[0], one.shape[1]), *block)
        own = through * clear / most
        there = 1 - through + own
        if plane == 0:
            assert np.abs(out[3] / most - there).max() <= near
        wanted = black[plane] / most + own * one / most
        assert np.abs(out[plane] / most * there - wanted).max() <= near
        # what it corrects: the hidden colour, some 50 codes of 255
        assert np.abs(naive[plane] / most * there - wanted).max() > 20 / 255
        for exact in (np.equal(naive[plane], one), np.equal(clear, most)):
            assert np.array_equal(out[plane][exact], naive[plane][exact])


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "how",
    [
        ("--burn-subs", "c.srt"),
        ("--vfx", "camcorder:date=1999-07-04,time=17:30:00"),
        ("--vfx", "camcorder:date=1999-07-04,time=17:30:00", "--vfx", "invert", "--vfx", "dither"),
        ("--burn-subs", "c.srt", "--vfx", "invert"),
        ("--burn-subs", "c.srt", "--vfx", "dither:8"),
    ],
    ids=str,
)
def test_no_hidden_colour_at_a_scripts_edges(
    capsys: pytest.CaptureFixture[str], how: tuple[str, ...]
) -> None:
    """White and black on a clear picture, green hidden: greys alone, as each is seen."""
    _ = Path("c.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello there\n")
    held = drawn(
        "in.mkv", "color=0x00ff00:s=640x480:d=0.1,format=gbrap,geq=r=0:g=255:b=0:a=0", *FFV1
    )
    assert ff(capsys, "-i", held, *how, "-o", "o.mkv", "-y")[0] == 0
    pixels = rgba("ffmpeg", "o.mkv", (640, 480)).astype(np.float64)
    alpha = pixels[..., 3]
    assert alpha.max() == 255
    tint = (pixels[..., :3].max(axis=-1) - pixels[..., :3].min(axis=-1)) * alpha / 255
    assert tint.max() <= 3


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("form", ["yuva420p", "yuva420p10le", "yuva422p", "yuva444p", "gbrap"])
def test_a_stamp_leaves_the_rest_as_it_is(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], form: str
) -> None:
    """The source's codes where nothing is drawn: a trip through RGB moved nine in ten."""
    noise = f"color=gray:s=640x480:d=0.1,format={form},noise=alls=60:allf=t:all_seed=1"
    held = drawn("in.mkv", noise, *FFV1)
    stamp = ("--vfx", "camcorder:date=1999-07-04,time=17:30:00")
    assert ff(capsys, "-i", held, *stamp, "-o", "o.mkv", "-y")[0] == 0
    # between PLAY and the date
    middle = "crop=640:200:0:140"
    codes = [
        raw(ffmpeg, "-v", "error", "-i", name, "-vf", middle, "-f", "rawvideo", "-")
        for name in (held, "o.mkv")
    ]
    assert codes[0] == codes[1]


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("sar", ["0", "1", "32/27"])
def test_a_script_on_colours_halved_across_keeps_its_shape(
    ffprobe: str, capsys: pytest.CaptureFixture[str], sar: str
) -> None:
    """Said or not: a plane scaled across alone is of another, which mergeplanes refuses."""
    _ = Path("c.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    source = f"testsrc2=s=64x48:d=0.1,format=yuva422p,setsar={sar}"
    held = drawn("in.mkv", source, *FFV1)
    assert ff(capsys, "-i", held, "--burn-subs", "c.srt", "-o", "o.mkv", "-y")[0] == 0
    shaped = "stream=pix_fmt,sample_aspect_ratio"
    assert probe(ffprobe, "o.mkv", shaped) == probe(ffprobe, held, shaped)


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("form", ["yuv420p", "yuv422p16le"])
@pytest.mark.parametrize(
    "size", [(2, 40), (40, 2), (2, 2), (1, 1), (1, 6), (7, 5), (64, 48)], ids=str
)
def test_a_halved_grey_is_its_pixels_mean(ffmpeg: str, form: str, size: tuple[int, int]) -> None:
    """At every size: swscale's own mean of the only two pixels of a side was up to half off."""
    width, height = size
    deep = form.endswith("le")
    pair = (2, 2) if form.startswith("yuv420p") else (2, 1)
    grey = np.random.default_rng(2).integers(0, 65536 if deep else 256, (height, width))
    given = "yuv444p16le" if deep else "yuv444p"
    halved = halving(Held("", width, height), pair, form)
    made = subprocess.run(  # noqa: S603 -- ffmpeg, on ffman's own filters
        [
            *(ffmpeg, "-v", "error", "-f", "rawvideo", "-pix_fmt", given, "-s"),
            *(f"{width}x{height}", "-i", "-", "-vf", ",".join(f.render() for f in halved)),
            *("-f", "rawvideo", "-"),
        ],
        input=grey.astype("<u2" if deep else "u1").tobytes() * 3,
        capture_output=True,
        check=True,
    )
    out = np.frombuffer(made.stdout, "<u2" if deep else "u1").astype(np.float64)
    small = (-(-height // pair[1]), -(-width // pair[0]))
    mean = meaned(grey.astype(np.float64), small, pair[1], pair[0])
    assert np.array_equal(out[: grey.size], grey.ravel())
    assert np.allclose(out[grey.size :], np.tile(mean.ravel(), 2), rtol=0, atol=0.5)


@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("asked", ["", "invert", "blur", "halation", "subs", "invert subs"])
def test_colours_multiplied_by_their_alpha_are_divided_first(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], asked: str
) -> None:
    """A JPEG XL of associated alpha comes out as the same picture stored straight."""
    _ = Path("c.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    source = (
        "testsrc2=s=256x192:d=0.04:r=25,format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='64+X/2'"
    )
    lossless = ("-frames:v", "1", "-c:v", "libjxl", "-distance", "0")
    multiplied = "premultiply=inplace=1,setparams=alpha_mode=premultiplied"
    made = drawn("in.jxl", f"{source},{multiplied}", *lossless)
    # the same codes, divided by ffmpeg itself
    args = ("-vf", "format=alpha_modes=straight,format=bgra", *FFV1, "straight.mkv")
    _ = tool(ffmpeg, "-v", "error", "-y", "-i", made, *args)
    words = asked.split()
    effects = [w for w in words if w != "subs"]
    given = [
        *(("--vfx", *effects) if effects else ()),
        *(("--burn-subs", "c.srt") if "subs" in words else ()),
    ]
    for held in (made, "straight.mkv"):
        out = f"{held}.o.mkv"
        assert ff(capsys, "-i", held, *given, "--video-codec", "ffv1", "-o", out, "-y")[0] == 0
    ours, theirs = (rgba(ffmpeg, f"{n}.o.mkv", (256, 192)) for n in (made, "straight.mkv"))
    assert np.allclose(ours, theirs, rtol=0, atol=1)
