"""``--vfx invert`` by its pixels: exact in the source's own codes, an HDR picture's about white."""

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from ffman.graph.light import HLG, HLG_WHITE, PQ
from tests.support.media import drawn, ff, probe, raw

FFV1 = ("--video-codec", "ffv1")
type Codes = NDArray[np.int64]


def codes(ffmpeg: str, name: str, pix_fmt: str) -> Codes:
    """The first frame's samples, plane by plane, in the file's own format."""
    how = ("-frames:v", "1", "-f", "rawvideo", "-pix_fmt", pix_fmt, "-")
    kind = np.dtype("<u2") if pix_fmt.endswith("le") else np.dtype(np.uint8)
    return np.frombuffer(raw(ffmpeg, "-v", "error", "-i", name, *how), kind).astype(np.int64)


def inverted(capsys: pytest.CaptureFixture[str], held: str, out: str, *more: str) -> str:
    assert ff(capsys, "-i", held, "--vfx", "invert", *more, "-o", out, "-y")[0] == 0
    return out


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("pix_fmt", "said", "luma", "chroma"),
    [
        ("yuv420p", "tv", 251, 256),
        ("yuv420p", "pc", 255, 256),
        ("yuv422p10le", "tv", 1004, 1024),
        ("yuv420p10le", "tv", 1004, 1024),
        ("yuva420p", "tv", 251, 256),
        ("gray10le", "pc", 1023, None),
    ],
)
def test_an_inversion_is_exact_and_undone_by_another(
    ffmpeg: str,
    ffprobe: str,
    capsys: pytest.CaptureFixture[str],
    pix_fmt: str,
    said: str,
    luma: int,
    chroma: int | None,
) -> None:
    """In RGB and back, 4:2:0's colours came out other than the exact ones, and twice over more."""
    form = f"testsrc2=s=128x96,scale=out_range={said},format={pix_fmt},setparams=range={said}"
    held = drawn("i.mkv", form, "-c:v", "ffv1", "-pix_fmt", pix_fmt, "-color_range", said)
    once = inverted(capsys, held, "o.mkv", *FFV1)
    twice = inverted(capsys, once, "t.mkv", *FFV1)
    was, now = codes(ffmpeg, held, pix_fmt), codes(ffmpeg, once, pix_fmt)
    first = 128 * 96
    assert np.array_equal(now[:first], luma - was[:first])
    colours = slice(first, None if "yuva" not in pix_fmt else -first)
    if chroma is not None:
        assert np.array_equal(now[colours], np.minimum(chroma - was[colours], chroma - 1))
    if "yuva" in pix_fmt:
        assert np.array_equal(now[-first:], was[-first:])
    # a full or stray chroma of 0 alone has no other: 256 is no code
    assert np.array_equal(np.maximum(codes(ffmpeg, twice, pix_fmt), 1), np.maximum(was, 1))
    entries = "stream=pix_fmt,color_range"
    assert probe(ffprobe, once, entries) == probe(ffprobe, held, entries)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_limited_greys_white_is_its_black(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Taken for a full one, white (235) gave 20: a dark grey."""
    held = drawn("g.mkv", "color=black:s=64x64,format=gray,geq=lum=235", "-c:v", "ffv1")
    held = drawn("l.mkv", f"movie={held},setparams=range=tv", "-c:v", "ffv1", "-color_range", "tv")
    assert np.unique(codes(ffmpeg, inverted(capsys, held, "o.mkv", *FFV1), "gray")).tolist() == [16]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_matrix_swscale_has_not_is_inverted(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """YCgCo: ffmpeg refused its way to RGB."""
    form = "testsrc2=s=64x64,format=yuv444p,setparams=colorspace=ycgco:range=tv"
    held = drawn("y.mkv", form, "-c:v", "ffv1")
    now = codes(ffmpeg, inverted(capsys, held, "o.mkv", *FFV1), "yuv444p")
    was = codes(ffmpeg, held, "yuv444p")
    assert np.array_equal(now[:4096], 251 - was[:4096])


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["rgb48be", "rgba", "gray", "gray16be"])
def test_an_image_is_exact(ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str) -> None:
    """An alpha its own."""
    read = {"rgb48be": "gbrp16le", "gray16be": "gray16le", "rgba": "gbrap"}.get(pix_fmt, pix_fmt)
    clear = ",colorchannelmixer=aa=0.5" if pix_fmt == "rgba" else ""
    # of 16 bits indeed, for oxipng makes 8 of what they hold
    ramp = "format=gbrp16le,geq=r=X*1000+Y:g=Y*1000+X:b=X*Y*16+1," if "16" in read else ""
    held = drawn("i.png", f"testsrc2=s=64x64,{ramp}format={pix_fmt}{clear}", "-pix_fmt", pix_fmt)
    out = inverted(capsys, held, "o.png")
    was, now = (codes(ffmpeg, name, read) for name in (held, out))
    colours = slice(-64 * 64 if pix_fmt == "rgba" else None)
    assert np.array_equal(now[colours], (65535 if read.endswith("le") else 255) - was[colours])
    if pix_fmt == "rgba":
        assert np.array_equal(now[-64 * 64 :], was[-64 * 64 :])


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("mode", ["fit", "cover", "stretch"])
@pytest.mark.parametrize("out", ["o.png", "o.jpg"])
def test_an_image_resized_to_an_odd_size_is_of_it(
    ffprobe: str, capsys: pytest.CaptureFixture[str], mode: str, out: str
) -> None:
    held = drawn("i.jpg", "testsrc2=s=96x64", "-pix_fmt", "yuvj420p")
    _ = inverted(capsys, held, out, "-w", "75", "-H", "55", "-r", mode)
    assert probe(ffprobe, out, "stream=width,height") == "75x55"


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("out", ["o.png", "o.jpg"])
def test_an_opaque_images_profile_is_kept(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], out: str
) -> None:
    """ffmpeg's lut drops one."""
    _ = drawn("p.png", "testsrc2=s=64x64,format=rgb24,iccgen")
    held = "i.jpg"
    _ = raw(ffmpeg, "-v", "error", "-y", "-i", "p.png", "-pix_fmt", "yuvj420p", held)
    marks = (b"iCCP", b"ICC_PROFILE")
    assert any(m in Path(held).read_bytes() for m in marks)
    assert any(m in Path(inverted(capsys, held, out)).read_bytes() for m in marks)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_rgb_said_limited_is_inverted_in_its_range(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    form = "color=black:s=64x64,format=gbrp10le,geq=r=64:g=940:b=502,setparams=range=tv"
    held = drawn("r.mkv", form, "-c:v", "ffv1", "-color_range", "tv")
    out = inverted(capsys, held, "o.mkv", *FFV1)
    planes = codes(ffmpeg, out, "gbrp10le").reshape(3, -1)  # green, blue, red
    assert np.array_equal(planes[:, 0], [64, 502, 940])
    assert probe(ffprobe, out, "stream=color_range") == probe(ffprobe, held, "stream=color_range")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize("pix_fmt", ["gbrap", "gbrap10le", "yuva420p16le"])
def test_an_opaque_alpha_said_limited_stays_opaque(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], pix_fmt: str
) -> None:
    form = f"color=white:s=64x64,format={pix_fmt},setparams=range=tv"
    held = drawn("a.mkv", form, "-c:v", "ffv1", "-pix_fmt", pix_fmt, "-color_range", "tv")
    now = codes(ffmpeg, inverted(capsys, held, "o.mkv", *FFV1), pix_fmt)[-4096:]
    assert np.array_equal(now, codes(ffmpeg, held, pix_fmt)[-4096:])


def shown(code: NDArray[np.float64], transfer: str) -> NDArray[np.float64]:
    """A code's light as a display of 2.4 would code it, 203 nits its white: BT.2100's curves."""
    if transfer == "smpte2084":
        m1, m2, c1, c2, c3 = PQ
        root = code ** (1 / m2)
        light = 10_000 * (np.maximum(root - c1, 0) / (c2 - c3 * root)) ** (1 / m1) / 203
        return light ** (1 / 2.4)
    a, b, c = HLG
    scene = np.where(code <= 0.5, code**2 / 3, (np.exp((code - c) / a) + b) / 12)
    return (scene / HLG_WHITE) ** (1.2 / 2.4)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(("transfer", "white"), [("smpte2084", 0.5807), ("arib-std-b67", 0.75)])
def test_an_hdr_picture_of_8_bits_is_inverted_as_a_deep_one(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], transfer: str, white: float
) -> None:
    """Its codes read as 16 bits', each was black: a plain white."""
    form = f"color=black:s=256x16,format=gbrp,geq=r=X:g=X:b=X,setparams=color_trc={transfer}"
    held = drawn("h.mkv", form, "-c:v", "ffv1", "-color_trc", transfer)
    now = codes(ffmpeg, inverted(capsys, held, "o.mkv", *FFV1), "gbrp")[:256] / 255
    below = np.arange(256) / 255 < white
    wanted = 1 - shown(np.arange(256)[below] / 255, transfer)
    assert np.allclose(now[~below], 0, rtol=0, atol=2 / 255)
    assert np.allclose(shown(now[below], transfer), wanted, rtol=0, atol=0.03)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(("transfer", "white"), [("smpte2084", 0.5807), ("arib-std-b67", 0.75)])
def test_an_hdr_picture_is_inverted_about_white(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], transfer: str, white: float
) -> None:
    """Black gave the curve's peak, 10,000 nits: BT.2408's white now, and what is brighter black."""
    form = f"color=black:s=1024x16,format=gbrp16le,geq=r=X*64:g=X*64:b=X*64,setparams=color_trc={transfer}"
    held = drawn("h.mkv", form, "-c:v", "ffv1", "-color_trc", transfer)
    out = inverted(capsys, held, "o.mkv", *FFV1)
    was, now = (codes(ffmpeg, name, "gbrp16le")[:1024] / 65535 for name in (held, out))
    assert np.allclose(shown(np.array([white]), transfer), 1, rtol=0, atol=1e-3)
    assert np.allclose(now[:1], white, rtol=0, atol=1e-4)
    assert np.allclose(now[was >= white], 0, rtol=0, atol=1e-3)
    below = was < white
    assert np.allclose(
        shown(now[below], transfer), 1 - shown(was[below], transfer), rtol=0, atol=2e-3
    )
