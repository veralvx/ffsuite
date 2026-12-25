"""run.sh's "effects review": each effect measured as it arises (G3). Ids: the bash checks' numbers.

The measures are run.sh's numpy (tests/support/measures.py), its thresholds kept.
"""

from pathlib import Path

import pytest

from ffman.cli import main
from tests.support.measures import (
    crt_line,
    edge_width,
    halation_tint,
    lateral_shift,
)
from tests.support.media import ff, tool

GEN = ("ffmpeg", "-v", "error", "-y")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_halation_glows_the_films_colour(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S268
    light = "drawbox=x=280:y=140:w=80:h=80:c=white:t=fill"
    _ = tool(
        *GEN,
        "-f",
        "lavfi",
        "-i",
        "color=black:s=640x360",
        "-vf",
        light,
        "-frames:v",
        "1",
        "yel.png",
    )
    assert ff(capsys, "-i", "yel.png", "--vfx", "halation", "-o", "yelh.png", "-y")[0] == 0
    r, g, b = halation_tint(ffmpeg, "yelh.png", "yel.png")
    assert r > 1
    assert r > g > b, (r, g, b)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_lateral_ca_grows_to_the_edges(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S269
    # exact in full colour: none at the centre, 8 px at the edges, so 8 * 280/320 = 7.0 at 280 px out
    lines = "drawbox=x=38:y=0:w=4:h=360:c=white:t=fill,drawbox=x=318:y=0:w=4:h=360:c=white:t=fill"
    _ = tool(
        *GEN,
        "-f",
        "lavfi",
        "-i",
        "color=black:s=640x360",
        "-vf",
        lines,
        "-frames:v",
        "1",
        "lines.png",
    )
    assert (
        ff(capsys, "-i", "lines.png", "--vfx", "chromatic-aberration:8", "-o", "linesca.png", "-y")[
            0
        ]
        == 0
    )
    centre, out = lateral_shift(ffmpeg, "linesca.png")
    assert (f"{centre:.1f}", f"{out:.1f}") == ("0.0", "7.0")


@pytest.fixture(scope="module")
def crt_lines(files: Path, ffmpeg: str) -> dict[int, tuple[int, float, float]]:
    """run.sh's crtline at grey 90 and 200: a flat field through --crt, at 1080 rows."""
    found: dict[int, tuple[int, float, float]] = {}
    for grey in (90, 200):
        source, out = files / f"cg{grey}.png", files / f"cgo{grey}.png"
        colour = f"color=0x{grey:02x}{grey:02x}{grey:02x}:s=640x1080"
        _ = tool(*GEN, "-f", "lavfi", "-i", colour, "-frames:v", "1", str(source))
        assert main(["convert", "-i", str(source), "--vfx", "crt", "-o", str(out), "-y"]) == 0
        found[grey] = crt_line(ffmpeg, str(out), str(source))
    return found


@pytest.mark.ffmpeg
def test_crt_has_240_scanlines(crt_lines: dict[int, tuple[int, float, float]]) -> None:  # S270
    assert crt_lines[90][0] == 240


@pytest.mark.ffmpeg
def test_crt_keeps_a_flat_fields_light(
    crt_lines: dict[int, tuple[int, float, float]],
) -> None:  # S271
    dim, bright = crt_lines[90][1], crt_lines[200][1]  # in linear light
    assert 0.98 < dim < 1.02, dim
    assert 0.97 < bright < 1.02, bright


@pytest.mark.ffmpeg
def test_crt_brighter_lines_are_wider(
    crt_lines: dict[int, tuple[int, float, float]],
) -> None:  # S272
    assert crt_lines[200][2] < crt_lines[90][2] - 0.1  # shallower gaps


# -- bar blur at 4:4:4
@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here")
def test_a_bar_blurs_colour_as_far_as_detail(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:  # S275
    # gblur's one sigma is in plane pixels: on 4:2:0 the colour spread twice as far
    def edge(name: str, planes: str) -> int:
        split = f"format=yuv420p,geq={planes}"
        _ = tool(
            *GEN,
            "-f",
            "lavfi",
            "-i",
            "color=gray:s=640x360:r=10:d=0.3",
            "-vf",
            split,
            "-c:v",
            "ffv1",
            "-pix_fmt",
            "yuv420p",
            name,
        )
        assert (
            ff(capsys, "-i", name, "-a", "9:16", "-w", "360", "--bblur", "-o", "bbo.mkv", "-y")[0]
            == 0
        )
        return edge_width(ffmpeg, "bbo.mkv")

    luma = edge("bbl.mkv", "lum='if(lt(X,W/2),60,190)':cb=128:cr=128")
    colour = edge("bbc.mkv", "lum=128:cb='if(lt(X,W/2),60,196)':cr=128")
    assert luma * 0.9 <= colour <= luma * 1.1, (luma, colour)
