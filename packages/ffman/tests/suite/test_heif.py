"""An AVIF's picture put together, by its pixels: files whose boxes are made here.

Coded losslessly, in RGB, so that what is drawn is what was coded, sample for sample.
"""

import zlib
from dataclasses import replace
from pathlib import Path
from typing import Final

import numpy as np
import pytest
from numpy.typing import NDArray

from tests.support import heif
from tests.support.heif import Item
from tests.support.measures import rgba
from tests.support.media import GEN, drawn, ff, probe, tool

type Pixels = NDArray[np.int64]

WIDE, HIGH = 96, 72  # the whole's
SIDE: Final = 48  # a tile's: the third row's lies half outside
CODES: Final = np.random.default_rng(1).integers(0, 256, (HIGH, WIDE, 4))  # its alpha last
AV1: Final = ("-frames:v", "1", "-c:v", "libaom-av1", "-aom-params", "lossless=1", "-cpu-used", "8")

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("here")]


def item(number: int, codes: Pixels, *more: bytes, form: str = "gbrp", levels: str = "pc") -> Item:
    """``codes``, rows of RGB or of one plane, as a coded item."""
    grey = codes.ndim == 2
    held = codes if grey else np.moveaxis(codes[..., [1, 2, 0]], 2, 0)  # planar: green first
    _ = Path("codes.raw").write_bytes(held.astype(np.uint8).tobytes())
    high, wide = len(codes), codes.size // len(codes) // (1 if grey else 3)
    raw = ("-f", "rawvideo", "-pix_fmt", "gray" if grey else "gbrp", "-s", f"{wide}x{high}")
    pc = ("-vf", f"setparams=range={levels}", "-color_range", levels)
    form = "gray" if grey else form
    _ = tool(*GEN, *raw, "-i", "codes.raw", *pc, *AV1, "-pix_fmt", form, "one.avif")
    held, data = heif.coded(Path("one.avif").read_bytes())
    return Item(number, (heif.sized(wide, high), held, *more), data)


def tiles(codes: Pixels, first: int, *more: bytes) -> list[Item]:
    """``codes`` cut into squares, the last row's filled out."""
    padded = np.pad(codes, ((0, -HIGH % SIDE), (0, 0), (0, 0))[: codes.ndim], mode="edge")
    places = [(y, x) for y in range(0, len(padded), SIDE) for x in range(0, WIDE, SIDE)]
    return [
        item(first + n, padded[y : y + SIDE, x : x + SIDE], *more)
        for n, (y, x) in enumerate(places)
    ]


def grid(number: int, *more: bytes) -> Item:
    held = heif.grid(2, 2, WIDE, HIGH)
    return Item(number, (heif.sized(WIDE, HIGH), *more), held, b"grid")


def seen(capsys: pytest.CaptureFixture[str], held: bytes, size: tuple[int, int]) -> Pixels:
    """The picture of the file ``held``, through ffman, as it is: its own size asked."""
    _ = Path("i.avif").write_bytes(held)
    asked = ("-w", str(size[0]), "-H", str(size[1]), "--resize-mode", "stretch")
    status, said = ff(capsys, "-i", "i.avif", *asked, "-o", "o.png", "-y")
    assert (status, said) == (0, "")
    assert probe("ffprobe", "o.png", "stream=width,height") == f"{size[0]}x{size[1]}"
    return rgba("ffmpeg", "o.png", size)


def test_a_grid_is_its_tiles(capsys: pytest.CaptureFixture[str]) -> None:
    """Its last row's what is within the whole."""
    own = tiles(CODES[..., :3], 2)
    held = heif.heif([grid(1), *own], [(b"dimg", 1, (2, 3, 4, 5))])
    found = seen(capsys, held, (WIDE, HIGH))
    assert np.array_equal(found[..., :3], CODES[..., :3])
    assert found[..., 3].min() == 255


def test_a_grid_of_one_tile_is_what_is_shown_of_it(capsys: pytest.CaptureFixture[str]) -> None:
    """Which ffmpeg does not put together."""
    whole = Item(1, (heif.sized(40, 30),), heif.grid(1, 1, 40, 30), b"grid")
    held = heif.heif([whole, item(2, CODES[..., :3])], [(b"dimg", 1, (2,))])
    assert np.array_equal(seen(capsys, held, (40, 30))[..., :3], CODES[:30, :40, :3])


@pytest.mark.parametrize("tiled", ["one", "grids", "tiles"])
def test_an_alpha_is_the_pictures(capsys: pytest.CaptureFixture[str], tiled: str) -> None:
    """A stream's, a grid's, each tile's own: exact under every colour."""
    alpha = CODES[..., 3]
    links: list[heif.Link]
    if tiled == "one":
        items = [item(1, CODES[..., :3]), item(2, alpha, heif.aux())]
        links = [(b"auxl", 2, (1,))]
    else:
        items = [grid(1), *tiles(CODES[..., :3], 2)]
        links = [(b"dimg", 1, (2, 3, 4, 5))]
        if tiled == "grids":
            items += [grid(6, heif.aux()), *tiles(alpha, 7)]
            links += [(b"dimg", 6, (7, 8, 9, 10)), (b"auxl", 6, (1,))]
        else:
            items += tiles(alpha, 7, heif.aux())
            links += [(b"auxl", 7 + n, (2 + n,)) for n in range(4)]
    assert np.array_equal(seen(capsys, heif.heif(items, links), (WIDE, HIGH)), CODES)


def test_a_grey_ones_codes_are_each_colours(capsys: pytest.CaptureFixture[str]) -> None:
    items = [item(1, CODES[..., 0]), item(2, CODES[..., 3], heif.aux())]
    found = seen(capsys, heif.heif(items, [(b"auxl", 2, (1,))]), (WIDE, HIGH))
    assert np.array_equal(found, CODES[..., [0, 0, 0, 3]])


def test_an_alpha_of_another_size_is_spread_over_the_picture(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Half of it clear, at half the size: clear to the same line."""
    half = np.repeat([[0, 255]], WIDE // 4, axis=1).repeat(HIGH // 2, axis=0)
    items = [item(1, CODES[..., :3]), item(2, half, heif.aux())]
    found = seen(capsys, heif.heif(items, [(b"auxl", 2, (1,))]), (WIDE, HIGH))
    assert np.array_equal(found[..., :3], CODES[..., :3])
    assert found[:, : WIDE // 2 - 4, 3].max() == 0
    assert found[:, WIDE // 2 + 4 :, 3].min() == 255


def test_colours_multiplied_by_the_alpha_are_divided_by_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    alpha = CODES[..., 3:]
    held = (CODES[..., :3] * alpha + 127) // 255
    items = [item(1, held), item(2, alpha[..., 0], heif.aux())]
    links = [(b"auxl", 2, (1,)), (b"prem", 1, (2,))]
    found = seen(capsys, heif.heif(items, links), (WIDE, HIGH))
    assert np.array_equal(found[..., 3:], alpha)
    # as seen: within what the multiplied codes' own rounding hides
    assert np.abs(found[..., :3] * alpha - CODES[..., :3] * alpha).max() <= 255 + alpha.max()


# 51 by 33, its middle 7 right of the whole's and 5 up
CUT: Final = heif.clap(51, 1, 33, 1, 13, 2, -9, 2)
MARKS: Final = {
    "left": heif.irot(1),
    "half": heif.irot(2),
    "right": heif.irot(3),
    "rows": heif.imir(0),
    "columns": heif.imir(1),
    "cut": CUT,
}


def changed(codes: Pixels, how: str) -> Pixels:
    """``codes`` as each of ``how`` leaves them."""
    for one in how.split():
        match one:
            case "cut":
                codes = codes[15:48, 29:80]
            case "rows":
                codes = codes[::-1]
            case "columns":
                codes = codes[:, ::-1]
            case _:  # anticlockwise
                codes = np.rot90(codes, ("left", "half", "right").index(one) + 1)
    return codes


@pytest.mark.parametrize("tiled", [False, True])
@pytest.mark.parametrize(
    "how", ["left", "half", "right", "rows", "columns", "left rows", "cut right columns"]
)
def test_a_crop_and_turns_are_the_wholes(
    capsys: pytest.CaptureFixture[str], how: str, *, tiled: bool
) -> None:
    """Once, though each tile says them too, as avifenc's do; the alpha's by the picture's."""
    marks = [MARKS[one] for one in how.split()]
    if tiled:
        items = [
            *(grid(1, *marks), *tiles(CODES[..., :3], 2, *marks)),
            *(grid(6, heif.aux()), *tiles(CODES[..., 3], 7, *marks)),
        ]
        links = [(b"dimg", 1, (2, 3, 4, 5)), (b"dimg", 6, (7, 8, 9, 10)), (b"auxl", 6, (1,))]
    else:
        items = [item(1, CODES[..., :3], *marks), item(2, CODES[..., 3], heif.aux())]
        links = [(b"auxl", 2, (1,))]
    wanted = changed(CODES, how)
    found = seen(capsys, heif.heif(items, links), (wanted[0, :, 0].size, len(wanted)))
    assert np.array_equal(found, wanted)


def icc_of(png: str) -> bytes:
    """A PNG's ICC profile: its ``iCCP`` chunk's, past its name and its method (PNG, 11.3.2.3)."""
    held = Path(png).read_bytes()
    at = held.index(b"iCCP")
    chunk = held[at + 4 : at + 4 + int.from_bytes(held[at - 4 : at], "big")]
    return zlib.decompress(chunk.partition(b"\0")[2][1:])


@pytest.mark.parametrize("alpha", [False, True])
def test_a_grids_profile_is_kept(capsys: pytest.CaptureFixture[str], *, alpha: bool) -> None:
    """ffmpeg's own whole of a grid holds none (9.0.2)."""
    icc = icc_of(drawn("p3.png", "color=s=16x16,format=rgb24,iccgen=color_primaries=smpte432"))
    held = heif.profile(icc)
    items = [grid(1, held), *tiles(CODES[..., :3], 2, held)]
    links: list[heif.Link] = [(b"dimg", 1, (2, 3, 4, 5))]
    if alpha:
        items.append(item(6, CODES[..., 3], heif.aux()))
        links.append((b"auxl", 6, (1,)))
    found = seen(capsys, heif.heif(items, links), (WIDE, HIGH))
    assert np.array_equal(found[..., : 3 + alpha], CODES[..., : 3 + alpha])
    assert icc_of("o.png") == icc


def test_a_picture_not_put_together_is_told(capsys: pytest.CaptureFixture[str]) -> None:
    """An overlay's; and a transparency some of a grid's tiles have."""
    lone = Item(1, (heif.sized(WIDE, HIGH),), bytes(2), b"iovl")
    _ = Path("i.avif").write_bytes(heif.heif([lone, item(2, CODES[..., :3])], [(b"dimg", 1, (2,))]))
    size = ("-w", "96", "-H", "72", "-o", "o.png", "-y")
    assert ff(capsys, "-i", "i.avif", *size) == (
        0,
        "ffman: a picture made of others (iovl): its first alone read\n",
    )
    items = [grid(1), *tiles(CODES[..., :3], 2), item(6, CODES[:SIDE, :SIDE, 3], heif.aux())]
    links = [(b"dimg", 1, (2, 3, 4, 5)), (b"auxl", 6, (2,))]
    _ = Path("i.avif").write_bytes(heif.heif(items, links))
    assert ff(capsys, "-i", "i.avif", *size) == (
        0,
        "ffman: transparency in some of its tiles alone: left out\n",
    )


@pytest.mark.parametrize("alpha", [False, True])
@pytest.mark.parametrize("form", ["yuv420p", "yuv422p"])
@pytest.mark.parametrize("how", ["cut", "cut right", "left", "cut half"])
def test_halved_colours_stay_under_their_pixels(
    capsys: pytest.CaptureFixture[str], form: str, how: str, *, alpha: bool
) -> None:
    """As in the picture unturned, its colours spread by the same filter, but where halves meet."""
    level = np.repeat(np.repeat(CODES[::8, ::8, :3], 8, 0), 8, 1)  # colours of eight pixels
    drawn_ = item(1, level, form=form)
    see = item(2, np.full((HIGH, WIDE), 255), heif.aux())
    links: list[heif.Link] = [(b"auxl", 2, (1,))] if alpha else []
    whole = seen(capsys, heif.heif([drawn_, see], links), (WIDE, HIGH))
    marks = tuple(MARKS[one] for one in how.split())
    turned = replace(drawn_, properties=(*drawn_.properties, *marks))
    wanted = changed(whole, how)
    size = (wanted[0, :, 0].size, len(wanted))
    apart = np.abs(seen(capsys, heif.heif([turned, see], links), size) - wanted)
    assert apart.mean() < 2  # a pixel off, 10 or more: the colours are of eight


@pytest.mark.parametrize("alpha", [False, True])
def test_a_limited_greys_black_is_black(capsys: pytest.CaptureFixture[str], *, alpha: bool) -> None:
    levels = np.linspace(16, 235, WIDE).round().astype(np.int64)
    ramp = np.broadcast_to(levels, (HIGH, WIDE))
    drawn_ = item(1, ramp, levels="tv")
    clear = item(2, np.full((HIGH, WIDE), 255), heif.aux())
    links: list[heif.Link] = [(b"auxl", 2, (1,))] if alpha else []
    shown = seen(capsys, heif.heif([drawn_, clear], links), (WIDE, HIGH))
    wanted = ((ramp - 16) * 255 / 219).round()
    assert np.abs(shown[..., :3] - wanted[..., None]).max() <= 1


def test_a_deep_halved_picture_is_halved_once(capsys: pytest.CaptureFixture[str]) -> None:
    """Between bars, as without them: its colours were halved again at the size it came to."""
    source = ("-f", "lavfi", "-i", "testsrc2=s=200x300", *AV1, "-pix_fmt", "yuv420p10le")
    _ = tool(*GEN, *source, "i.avif")
    whole = _picture(capsys, "alone.png", (80, 120), "-w", "80")
    between = _picture(capsys, "bars.png", (80, 160), "-w", "80", "-H", "160")
    assert float(np.abs(between[20:140] - whole).mean()) < 1


def _picture(
    capsys: pytest.CaptureFixture[str], name: str, size: tuple[int, int], *asked: str
) -> Pixels:
    assert ff(capsys, "-i", "i.avif", *asked, "-o", name, "-y")[0] == 0
    return rgba("ffmpeg", name, size)
