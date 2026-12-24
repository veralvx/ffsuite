"""``--vfx chromatic-aberration`` by its pixels: where each colour goes, its light, its alpha."""

from typing import Final, cast

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support.media import drawn, ff, raw

FFV1: Final = ("--video-codec", "ffv1")
DEEP: Final = ("-c:v", "ffv1", "-pix_fmt", "gbrp16le", "-color_trc", "iec61966-2-1")
type Planes = NDArray[np.float64]


def aberrated(capsys: pytest.CaptureFixture[str], held: str, out: str, *more: str) -> str:
    assert ff(capsys, "-i", held, *more, "-o", out, "-y")[0] == 0
    return out


def planes(ffmpeg: str, name: str, size: tuple[int, int]) -> Planes:
    """The first frame's red, green and blue, of 1."""
    how = ("-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gbrp16le", "-")
    held = np.frombuffer(raw(ffmpeg, "-v", "error", "-i", name, *how), np.dtype("<u2"))
    ordered = held.reshape(3, size[1], size[0])[[2, 0, 1]]
    return ordered.astype(np.float64) / 65535


def rgba(ffmpeg: str, name: str, size: tuple[int, int]) -> NDArray[np.int64]:
    """The first frame's pixels, and their alpha: a clear image is of 8 bits."""
    how = ("-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-")
    held = np.frombuffer(raw(ffmpeg, "-v", "error", "-i", name, *how), np.uint8)
    return held.reshape(size[1], size[0], 4).astype(np.int64)


def centre(plane: Planes) -> tuple[float, float]:
    """A light's, across and down."""
    total = float(np.sum(plane))
    sums = (np.sum(plane, axis=0), np.sum(plane, axis=1))
    across, down = (float(np.sum(s * (np.arange(len(s)) + 0.5))) for s in sums)
    return across / total, down / total


def light(coded: Planes) -> Planes:
    """An sRGB code's (IEC 61966-2-1)."""
    return np.where(coded <= 0.04045, coded / 12.92, ((coded + 0.055) / 1.055) ** 2.4)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
@pytest.mark.parametrize(
    ("size", "sar", "px"),
    [
        ((320, 180), 1.0, 1),  # green 0.28 px down at the edge: whole pixels moved it none
        ((320, 180), 1.0, 3),
        ((180, 320), 1.0, 3),  # turned, as strong: it went 5.3 px down for 3 asked
        ((90, 180), 2.0, 3),  # square on screen
        ((101, 77), 1.0, 5),
    ],
)
def test_each_colour_goes_where_asked(
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    size: tuple[int, int],
    sar: float,
    px: int,
) -> None:
    """Blue ``px`` past red at the farther edge, on screen, and green half: as the radius grows."""
    width, height = size
    x, y = 0.75 * width, 0.75 * height  # a soft spot of light, halfway to the corner
    spot = f"exp(-((X+0.5-{x})^2+(Y+0.5-{y})^2)/18)"
    code = f"65535*if(lte({spot},0.0031308),12.92*{spot},1.055*pow({spot},1/2.4)-0.055)"
    source = (
        f"nullsrc=s={width}x{height}:d=0.04,format=gbrp16le,geq=g='{code}':b='{code}':r='{code}'"
    )
    held = drawn("s.mkv", f"{source},setsar={sar}", *DEEP)
    asked = ("--vfx", f"chromatic-aberration:{px}", *FFV1)
    lit = light(planes(ffmpeg, aberrated(capsys, held, "o.mkv", *asked), size))
    longer = max(width * sar, height)
    for times in range(3):
        scale = 1 + times * px / longer
        wanted = (width / 2 * (1 + scale / 2), height / 2 * (1 + scale / 2))
        assert centre(cast("Planes", lit[times])) == pytest.approx(wanted, abs=0.03), times


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_thin_line_keeps_its_light(ffmpeg: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Moved by half a pixel as codes, green and blue lost a fifth of theirs: a line went red."""
    held = drawn("l.png", "color=black:s=640x360,format=gray,geq=lum=255*eq(mod(X\\,20)\\,10)")
    out = aberrated(capsys, held, "o.png", "--vfx", "chromatic-aberration:3")
    means = light(planes(ffmpeg, out, (640, 360)))[:, :, 100:540].mean(axis=(1, 2)) * 20
    assert means == pytest.approx([1, 1.09, 1.09], abs=0.02)  # its ringing clipped at black


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_clear_pictures_colours_move_with_their_alpha(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The green hidden around a square came in at its edge, and the square cut its own fringe."""
    where = "between(X,140,169)*between(Y,80,119)"
    each = f"r='128*{where}':g=128:b='128*{where}':a='255*{where}'"
    held = drawn("c.png", f"color=black:s=200x200,format=rgba,geq={each}")
    out = aberrated(capsys, held, "o.png", "--vfx", "chromatic-aberration:8")
    across = cast("NDArray[np.int64]", rgba(ffmpeg, out, (200, 200))[100])
    row = across.astype(np.uint8).tobytes()
    pixels = [list(row[i : i + 4]) for i in range(0, len(row), 4)]
    # green 1.6 px on at x = 140, 2.8 at 170; blue 3.2 and 5.6: red alone, then with green
    assert pixels[138:141] == [[0, 0, 0, 0], [0, 0, 0, 0], [128, 0, 0, 255]]
    assert pixels[142] == pytest.approx([128, 128, 0, 255], abs=5)
    assert pixels[150] == [128, 128, 128, 255]
    assert pixels[170] == [0, 128, 128, 255]
    assert pixels[174] == pytest.approx([0, 0, 128, 255], abs=5)
    assert pixels[178] == [0, 0, 0, 0]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_clear_picture_is_inverted_before_the_lens(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Between two effects that move its alpha too, as one at a time."""
    held = drawn("c.png", "testsrc2=s=96x64,format=rgba,geq=r='r(X,Y)':a='255*lt(X,70)'")
    names = ("pixelate:8", "invert", "chromatic-aberration:6")
    whole = aberrated(capsys, held, "w.png", *(a for n in names for a in ("--vfx", n)))
    for i, name in enumerate(names):
        held = aberrated(capsys, held, f"{i}.png", "--vfx", name)
    apart, once = (rgba(ffmpeg, name, (96, 64)) for name in (held, whole))
    off = np.abs(apart - once)
    assert np.max(off[:, :, 3]) <= 1
    assert np.max(off[once[:, :, 3] > 0]) <= 3
