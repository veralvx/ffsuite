"""Images, the lossless optimisers and GIF: run.sh's checks, ported (G3).

The same inputs and assertions; every reference a literal of bash's own
commands, independent of the code under test. Parameter ids: the bash checks' numbers.
"""

import re
from pathlib import Path
from typing import Final

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support.media import GEN, ff, probe, raw, tool

FLAGS: Final = "flags=lanczos+accurate_rnd+full_chroma_int"


def fit(width: int, height: int, *, video: bool) -> str:
    """bash's resize_filter, MODE=fit, no blur: the reference's filter."""
    even = ":force_divisible_by=2" if video else ""
    scale = f"scale={width}:{height}:force_original_aspect_ratio=decrease{even}:{FLAGS}"
    return f"{scale},pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"


def fsums(ffmpeg: str, path: str, *args: str) -> list[str]:
    """run.sh's fsums (and the images' framemd5): each frame's md5, in order."""
    out = tool(
        ffmpeg, "-hide_banner", "-loglevel", "error", "-i", path, *args, "-f", "framemd5", "-"
    )
    return [
        line.rsplit(",", 1)[-1].strip() for line in out.splitlines() if not line.startswith("#")
    ]


def loopext(path: str) -> str:
    """run.sh's loopext: the NETSCAPE2.0 loop count, or none."""
    data = Path(path).read_bytes()
    i = data.find(b"NETSCAPE2.0")
    return "none" if i < 0 else str(int.from_bytes(data[i + 13 : i + 15], "little"))


@pytest.fixture(scope="module")
def pictures(files: Path, ffmpeg: str) -> Path:
    """run.sh's: img.png (320x180), g.png (640x360), g10.mp4 (320x180, 10 fps, 1 s)."""
    gen = [ffmpeg, "-v", "error", "-y"]
    _ = tool(
        *gen,
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:d=1",
        "-frames:v",
        "1",
        str(files / "img.png"),
    )
    _ = tool(
        *gen, "-f", "lavfi", "-i", "testsrc2=s=640x360", "-frames:v", "1", str(files / "g.png")
    )
    ten = [
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=10:d=1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
    ]
    _ = tool(*gen, *ten, str(files / "g10.mp4"))
    return files


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "pictures")
@pytest.mark.parametrize(
    ("ext", "codec", "want"),
    [
        pytest.param("png", "png", "exact", id="S031"),
        pytest.param("webp", "webp", "exact", id="S032"),
        pytest.param("tiff", "tiff", "exact", id="S033"),
        pytest.param("jpg", "mjpeg", "yuvj444p", id="S034"),
        pytest.param("avif", "av1", "yuv444p10le", id="S035"),
    ],
)
def test_images(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str], ext: str, codec: str, want: str
) -> None:
    assert ff(capsys, "-i", "img.png", "-o", f"o.{ext}", "-w", "160", "-y")[0] == 0
    got = probe(ffprobe, f"o.{ext}", "stream=codec_name,pix_fmt", "v:0")
    if want == "exact":
        reference = fsums(ffmpeg, "img.png", "-vf", fit(160, 90, video=False), "-pix_fmt", "rgb24")
        assert (got.split("x")[0], fsums(ffmpeg, f"o.{ext}", "-pix_fmt", "rgb24")) == (
            codec,
            reference,
        )
    else:
        assert got == f"{codec}x{want}"


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "pictures")
def test_jpegoptim_keeps_the_pixels_and_never_grows(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ff(capsys, "-i", "g.png", "-w", "320", "-o", "j.jpg", "-y")[0] == 0
    graph = f"[0:v:0]{fit(320, 180, video=False)}[v]"
    jpeg = ["-c:v", "mjpeg", "-q:v", "1", "-pix_fmt", "yuvj444p"]  # bash's image_encoder jpg
    _ = tool(
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-i",
        "g.png",
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        "-frames:v",
        "1",
        "-update",
        "1",
        *jpeg,
        "jraw.jpg",
    )
    assert fsums(ffmpeg, "j.jpg", "-map", "0:v") == fsums(ffmpeg, "jraw.jpg", "-map", "0:v")  # S210
    assert Path("j.jpg").stat().st_size <= Path("jraw.jpg").stat().st_size  # S211


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "pictures")
def test_gifs(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert ff(capsys, "-i", "g10.mp4", "-w", "160", "-o", "once.gif", "-y")[0] == 0
    palette = "split[ga][gb];[ga]palettegen=stats_mode=single:reserve_transparent=0[gp];[gb][gp]paletteuse=new=1"
    graph = f"[0:v:0]{fit(160, 90, video=True)},{palette}[v]"
    once = ["-c:v", "gif", "-loop", "-1", "-an"]  # bash's gif_encoder, LOOP=once
    _ = tool(
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-i",
        "g10.mp4",
        "-filter_complex",
        graph,
        "-map",
        "[v]",
        *once,
        "graw.gif",
    )
    assert fsums(ffmpeg, "once.gif", "-map", "0:v") == fsums(
        ffmpeg, "graw.gif", "-map", "0:v"
    )  # S212
    assert loopext("once.gif") == "none"  # S213
    assert ff(capsys, "-i", "g10.mp4", "-w", "160", "--loop", "-o", "loop.gif", "-y")[0] == 0
    assert loopext("loop.gif") == "0"  # S214
    assert ff(capsys, "-i", "g10.mp4", "-w", "160", "--loop-reverse", "-o", "rev.gif", "-y")[0] == 0
    fr = fsums(ffmpeg, "rev.gif", "-map", "0:v")
    assert (len(fr), loopext("rev.gif")) == (18, "0")  # S215
    assert all(fr[k] == fr[18 - k] for k in range(10, 18))  # S216


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "pictures")
@pytest.mark.parametrize(
    ("argv", "message"),
    [
        pytest.param(
            ["-i", "g10.mp4", "-w", "160", "--loop", "-o", "x.mp4"], "need a .gif output", id="S217"
        ),
        pytest.param(
            ["-i", "g.png", "-w", "160", "--loop", "-o", "x.gif"], "need a moving source", id="S218"
        ),
    ],
)
def test_loop_refusals(capsys: pytest.CaptureFixture[str], argv: list[str], message: str) -> None:
    status, err = ff(capsys, *argv)
    assert (status, message in err) == (1, True)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "pictures")
def test_an_image_makes_a_one_frame_gif(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S219
    assert ff(capsys, "-i", "g.png", "-w", "160", "-o", "one.gif", "-y")[0] == 0
    assert len(fsums(ffmpeg, "one.gif", "-map", "0:v")) == 1


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "pix",
    [
        *("rgba", "gbrap", "gbrap12le", "yuva444p", "yuva422p", "yuva420p"),
        *("yuva444p10le", "yuva422p10le", "yuva420p10le", "yuva444p12le", "yuva420p16le"),
    ],
)
def test_a_transparent_picture_is_laid_over_its_blurred_bars(
    capsys: pytest.CaptureFixture[str], pix: str
) -> None:
    """Porter and Duff's over: a red of an alpha of 84 over a blue of as much.

    The picture's left fifth is red and lies over the middle of itself, blue. The alpha is 84 + 84 x
    171 / 255 = 140; of the colours, the red's part is 84 / 140, the blue's the rest.
    """
    codes = np.full((160, 200, 4), (32, 32, 160, 84), dtype=np.uint8)
    codes[:, :40, :3] = (224, 30, 40)
    _ = Path("c.raw").write_bytes(codes.tobytes())
    how = ("-f", "rawvideo", "-pix_fmt", "rgba", "-s", "200x160", "-i", "c.raw")
    _ = tool(*GEN, *how, "-pix_fmt", pix, "-c:v", "ffv1", "c.mkv")
    sized = ("-w", "120", "-H", "160", "--bblur", "3", "-o", "o.mkv", "-y")
    assert ff(capsys, "-i", "c.mkv", *sized)[0] == 0
    asked = ("-f", "rawvideo", "-pix_fmt", "rgba", "-")
    seen = np.frombuffer(raw("ffmpeg", "-v", "error", "-i", "o.mkv", *asked), np.uint8)
    middle = seen.reshape(160, 120, 4)[36:124, 6:16].astype(int)  # every thread's rows
    exact = [(224 * 84 + 32 * 56) / 140, (30 * 84 + 32 * 56) / 140, (40 * 84 + 160 * 56) / 140, 140]
    assert np.abs(middle - exact).max() <= 4, middle[:, 5]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("size", [("96", "48"), ("90", "90")], ids=["as-it-is", "scaled"])
@pytest.mark.parametrize(
    "pix",
    [
        *("gbrp", "gbrp10le", "gbrp12le", "gbrp16le", "gray10le", "gray12le", "gray16le"),
        *("yuv420p", "yuv420p12le", "yuv422p12le", "yuv444p12le", "yuv444p16le", "yuv420p10le"),
        *("rgba", "gbrap", "gbrap12le", "gbrap16le", "ya8"),
        *("yuva420p", "yuva422p", "yuva444p", "yuva420p10le", "yuva422p12le", "yuva444p16le"),
    ],
)
def test_an_opaque_picture_is_as_it_was_between_blurred_bars(
    capsys: pytest.CaptureFixture[str], pix: str, size: tuple[str, str]
) -> None:
    """Every code of noise is its resize's without them, in its place; and the bars are opaque."""
    codes = np.random.default_rng(2).integers(0, 65536, (48, 64, 4), dtype="<u2")
    codes[..., 3] = 65535
    _ = Path("c.raw").write_bytes(codes.tobytes())
    how = ("-f", "rawvideo", "-pix_fmt", "rgba64le", "-s", "64x48", "-i", "c.raw")
    _ = tool(*GEN, *how, "-pix_fmt", pix, "-c:v", "ffv1", "c.mkv")

    def seen(bars: str, kept: str) -> bytes:
        sized = ("-w", size[0], "-H", size[1], "--bblur", bars, "-o", "o.mkv", "-y")
        assert ff(capsys, "-i", "c.mkv", *sized)[0] == 0
        return raw("ffmpeg", "-v", "error", "-i", "o.mkv", "-vf", kept, "-f", "rawvideo", "-")

    # 64x48 at 16, or 90x68 in 90: from 11, or 10 where a chroma is for two rows
    picture = "crop=64:48:16:0" if size[0] == "96" else "crop=90:66:0:12"
    assert seen("2", picture) == seen("0", picture)
    if pix.startswith(("yuva", "gbrap", "ya", "rgba")):
        bits = int(m[1]) if (m := re.search(r"p(1\d)le$", pix)) else 8
        # in planes, for extractplanes reads a ya8's last column as 0 (9.0.2)
        planes = "format=yuva444p," if pix == "ya8" else ""
        alphas = np.frombuffer(
            seen("2", f"{planes}extractplanes=a"), np.uint8 if bits == 8 else "<u2"
        )
        assert alphas.min() == (1 << bits) - 1  # its own codes


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_an_odd_still_s_colours_are_its_resize_s_between_blurred_bars(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Saturated blocks, whose edges the scale overshoots: clipped alike, and rounded once more."""
    codes = np.random.default_rng(3).choice(np.array([0, 255], np.uint8), (20, 25, 3))
    _ = Path("c.raw").write_bytes(codes.repeat(8, axis=0).repeat(8, axis=1).tobytes())
    how = ("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "200x160", "-i", "c.raw")
    _ = tool(*GEN, *how, "-frames:v", "1", "-pix_fmt", "yuvj420p", "-q:v", "1", "c.jpg")

    def seen(bars: str) -> NDArray[np.int64]:
        sized = ("-w", "301", "-H", "161", "--bblur", bars, "-o", "o.png", "-y")
        assert ff(capsys, "-i", "c.jpg", *sized)[0] == 0
        asked = ("-f", "rawvideo", "-pix_fmt", "rgb24", "-")
        shown = np.frombuffer(raw("ffmpeg", "-v", "error", "-i", "o.png", *asked), np.uint8)
        return shown.reshape(161, 301, 3)[2:-2, 60:240].astype(np.int64)  # inside the picture

    assert np.abs(seen("2") - seen("0")).max() <= 2


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    "how",
    [
        *(("--bblur", "2"), ("--vfx", "blur"), ("--vfx", "pixelate")),
        *(("--vfx", "blur", "--vfx", "pixelate"), ("--vfx", "blur", "--vfx", "invert")),
    ],
    ids=" ".join,
)
@pytest.mark.parametrize("bits", [10, 12])
def test_a_deep_grey_keeps_its_codes(
    capsys: pytest.CaptureFixture[str], bits: int, how: tuple[str, ...]
) -> None:
    """A frame of one code has it still, white too: widened by zeros it came back a code lower."""
    top = (1 << bits) - 1
    codes = np.array([0, top // 3, top * 7 // 10, top], dtype="<u2")
    _ = Path("c.raw").write_bytes(np.repeat(codes, 48 * 64).tobytes())
    pix = f"gray{bits}le"
    given = ("-f", "rawvideo", "-pix_fmt", pix, "-s", "64x48", "-i", "c.raw")
    _ = tool(*GEN, *given, "-c:v", "ffv1", "c.mkv")
    sized = ("-w", "96", "-H", "48") if how[0] == "--bblur" else ()
    assert ff(capsys, "-i", "c.mkv", *sized, *how, "-o", "o.mkv", "-y")[0] == 0
    asked = ("-f", "rawvideo", "-pix_fmt", pix, "-")
    seen = np.frombuffer(raw("ffmpeg", "-v", "error", "-i", "o.mkv", *asked), "<u2").reshape(4, -1)
    want = top - codes if "invert" in how else codes
    if how[0] == "--bblur":  # white's: the bars round another code by their blur
        seen, want = seen[-1:], want[-1:]
    assert (seen.min(axis=1).tolist(), seen.max(axis=1).tolist()) == (want.tolist(), want.tolist())


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix", ["yuva420p", "yuva444p", "yuva420p10le", "yuva444p12le"])
def test_an_effect_keeps_each_alpha(capsys: pytest.CaptureFixture[str], pix: str) -> None:
    """A frame of one alpha has it still, whatever its depth."""
    codes = np.full((4, 48, 64, 4), 40000, dtype="<u2")
    codes[..., 3] = np.array([0, 21000, 45000, 65535], dtype="<u2")[:, None, None]
    _ = Path("c.raw").write_bytes(codes.tobytes())
    given = ("-f", "rawvideo", "-pix_fmt", "rgba64le", "-s", "64x48", "-i", "c.raw")
    _ = tool(*GEN, *given, "-pix_fmt", pix, "-c:v", "ffv1", "c.mkv")
    assert ff(capsys, "-i", "c.mkv", "--vfx", "blur", "-o", "o.mkv", "-y")[0] == 0
    asked = ("-vf", "alphaextract", "-f", "rawvideo", "-")
    before, after = (raw("ffmpeg", "-v", "error", "-i", f, *asked) for f in ("c.mkv", "o.mkv"))
    assert before == after


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("size", [("151", "121"), ("150", "121")], ids="x".join)
@pytest.mark.parametrize("effect", ["blur", "pixelate", "halation", "chromatic-aberration", "crt"])
def test_a_transparent_still_of_an_odd_size_takes_each_effect_in_light(
    capsys: pytest.CaptureFixture[str], effect: str, size: tuple[str, str]
) -> None:
    """Its halved colours named after the resize would reach back to the pad: no odd size there."""
    look = "testsrc2=s=200x160,format=rgba,colorchannelmixer=aa=0.5"
    _ = tool(*GEN, "-f", "lavfi", "-i", look, *("-frames:v", "1", "-pix_fmt", "yuva420p", "c.webp"))
    sized = ("-w", size[0], "-H", size[1], "--vfx", effect, "-o", "o.png", "-y")
    assert ff(capsys, "-i", "c.webp", *sized) == (0, "")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("ext", ["tif", "webp", "png", "jpg"])
@pytest.mark.parametrize("mode", [("fit",), ("cover",), ("stretch",), ("fit", "--bblur", "9")])
def test_an_images_halved_colours_are_not_halved_again(
    capsys: pytest.CaptureFixture[str], mode: tuple[str, ...], ext: str
) -> None:
    """Two colours of four pixels each, at half the size: still two, however it is written."""
    codes = np.zeros((64, 96, 3), dtype=np.uint8)
    codes[:, np.arange(96) % 8 < 4] = (255, 0, 0)
    codes[:, np.arange(96) % 8 >= 4] = (0, 0, 255)
    _ = Path("c.raw").write_bytes(codes.tobytes())
    how = ("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "96x64", "-i", "c.raw")
    _ = tool(*GEN, *how, "-frames:v", "1", "-pix_fmt", "yuvj420p", "-q:v", "1", "c.jpg")
    sized = ("-w", "48", "-H", "32", "--resize-mode", *mode, "-o", f"o.{ext}", "-y")
    assert ff(capsys, "-i", "c.jpg", *sized)[0] == 0
    asked = ("-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    seen = np.frombuffer(raw("ffmpeg", "-v", "error", "-i", f"o.{ext}", *asked), np.uint8)
    red = seen.reshape(32, 48, 3)[8:24, 8:40, 0].astype(int)
    assert red[:, ::4].min() > 190
    assert red[:, 3::4].max() < 60


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("pix", "ext"),
    [(p, "png") for p in ("rgb48be", "rgba64be", "gray16be", "ya16be")] + [("rgba64le", "tif")],
)
def test_a_deep_image_keeps_its_depth_between_bars(
    capsys: pytest.CaptureFixture[str], pix: str, ext: str
) -> None:
    """Every sample as it was, of 16 bits: only the bars are new."""
    codes = np.random.default_rng(1).integers(0, 65536, (32, 48, 4), dtype=np.uint16)
    held = codes[..., : {"rgb4": 3, "rgba": 4, "gray": 1, "ya16": 2}[pix[:4]]]
    order = np.dtype(">u2" if pix.endswith("be") else "<u2")
    _ = Path("deep.raw").write_bytes(held.astype(order).tobytes())
    how = ("-f", "rawvideo", "-pix_fmt", pix, "-s", "48x32", "-i", "deep.raw")
    _ = tool(*GEN, *how, "-frames:v", "1", "-update", "1", f"deep.{ext}")
    sized = ("-w", "48", "-H", "64", "-o", f"o.{ext}", "-y")
    assert ff(capsys, "-i", f"deep.{ext}", *sized)[0] == 0
    assert probe("ffprobe", f"o.{ext}", "stream=pix_fmt") == pix
    asked = ("-f", "rawvideo", "-pix_fmt", pix, "-")
    seen = np.frombuffer(raw("ffmpeg", "-v", "error", "-i", f"o.{ext}", *asked), order)
    assert np.array_equal(seen.reshape(64, 48, -1)[16:48], held)
