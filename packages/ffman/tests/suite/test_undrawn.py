"""A burn, a stamp and a resize on a matrix ``ass`` or swscale has not (graph/script.py)."""

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np
import pytest

from ffman.media.probe import Video
from tests.support.matrices import PQ, SDR, furthest, wanted
from tests.support.media import ff, probe, raw, tool
from tests.support.probed import video

if TYPE_CHECKING:
    from numpy.typing import NDArray

TOLD: Final = "stream=color_space,color_range,color_primaries,color_transfer"
FFV1: Final = ("--video-codec", "ffv1", "-y")
WIDTH, HEIGHT = 162, 90
# the left half red, half of it seen: a shape, so no glyph's edge is measured
SCRIPT: Final = r"""[Script Info]
ScriptType: v4.00+
PlayResX: 162
PlayResY: 90
YCbCr Matrix: TV.601

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: S,Inter,20,&H000000FF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,S,,0,0,0,,{\an7\pos(0,0)\p1}m 0 0 l 80 0 80 90 0 90
"""


@pytest.fixture(autouse=True)
def _own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def _source(ffmpeg: str, matrix: str, transfer: str = PQ, *how: str) -> Video:
    """A picture of every code: what a step changes is seen."""
    told = f"colorspace={matrix}:range=tv:color_primaries=bt2020:color_trc={transfer}"
    made = f"testsrc2=s={WIDTH}x{HEIGHT}:r=5:d=0.4,format=yuv420p10le,setparams={told}"
    how = how or ("-c:v", "ffv1")
    _ = tool(ffmpeg, "-v", "error", "-f", "lavfi", "-i", made, *how, "in.mkv")
    return replace(
        video(WIDTH, HEIGHT),
        pix_fmt="yuv420p10le",
        color_space=matrix,
        color_range="tv",
        color_primaries="bt2020",
        color_transfer=transfer,
    )


def _planes(ffmpeg: str, path: str, width: int = WIDTH) -> list[NDArray[np.uint16]]:
    """The first frame's, of 10 bits, its chromas halved both ways."""
    frame = ("-frames:v", "1", "-f", "rawvideo", "-")
    codes = np.frombuffer(raw(ffmpeg, "-v", "error", "-i", path, *frame), np.uint16)
    half = (HEIGHT // 2, width // 2)
    luma, blue, red = np.split(codes, (width * HEIGHT, width * HEIGHT + half[0] * half[1]))
    return [luma.reshape(HEIGHT, width), blue.reshape(half), red.reshape(half)]


MATRICES: Final = (
    *("bt2020c", "smpte2085", "chroma-derived-nc", "chroma-derived-c"),
    *("ictcp", "ipt-c2", "ycgco-re", "ycgco-ro"),
)


@pytest.mark.parametrize("transfer", [PQ, SDR])
@pytest.mark.parametrize("matrix", MATRICES)
def test_a_script_is_drawn_in_its_own_colour(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str], matrix: str, transfer: str
) -> None:
    """Whatever matrix the script says it was made for; and nothing else is touched."""
    told = _source(ffmpeg, matrix, transfer)
    _ = Path("s.ass").write_text(SCRIPT)
    status, err = ff(capsys, "-i", "in.mkv", "--burn-subs", "s.ass", *FFV1, "-o", "out.mkv")
    assert status == 0, err
    red = np.clip(wanted((255, 0, 0), told, 10), 0, 1023)
    before, after = _planes(ffmpeg, "in.mkv"), _planes(ffmpeg, "out.mkv")
    for one, (was, now) in enumerate(zip(before, after, strict=True)):
        edge = 80 if one == 0 else 40
        # a code of 8 bits is 4 of 10: half of one the script's, one the filter's own (a 256th
        # of what is under it seen through, vf_subtitles.c's blend)
        assert furthest(now[:, 2 : edge - 2].astype(np.float64), red[one : one + 1]) <= 6
        assert np.array_equal(now[:, edge + 2 :], was[:, edge + 2 :])
    assert probe(ffprobe, "out.mkv", TOLD) == f"tvx{matrix}x{transfer}xbt2020"


def test_an_hdr_pictures_light_is_still_told(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    light = "master-display=G(8500,39850)B(6550,2300)R(35400,14600)WP(15635,16450)L(10000000,1)"
    quiet = f"{light}:max-cll=1000,400:log-level=none"
    _ = _source(ffmpeg, "ictcp", PQ, "-c:v", "libx265", "-x265-params", quiet)
    _ = Path("s.ass").write_text(SCRIPT)
    status, err = ff(capsys, "-i", "in.mkv", "--burn-subs", "s.ass", *FFV1, "-o", "out.mkv")
    assert status == 0, err
    said = probe(ffprobe, "out.mkv", "frame_side_data=side_data_type,max_content")
    assert "Mastering display metadata" in said
    assert "Content light level metadatax1000" in said


@pytest.mark.parametrize("matrix", [*MATRICES, "ycgco"])
def test_a_resize_keeps_the_matrix(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str], matrix: str
) -> None:
    """Its codes scaled as any's, its bars black; and a caption put in one, as they are seen."""
    told = _source(ffmpeg, matrix)
    srt = "1\n00:00:00,000 --> 00:00:09,000\nHi\n"
    _ = Path("s.srt").write_text(srt)
    square = ("-w", "162", "-H", "162")
    status, err = ff(capsys, "-i", "in.mkv", *square, "--burn-subs", "s.srt", *FFV1, "-o", "o.mkv")
    assert status == 0, err
    assert "black bar" in err
    frame = ("-frames:v", "1", "-f", "rawvideo", "-")
    codes = np.frombuffer(raw(ffmpeg, "-v", "error", "-i", "o.mkv", *frame), np.uint16)
    luma, blue, red = np.split(codes, (162 * 162, 162 * 162 + 81 * 81))
    # pad's own black, as on any matrix; YCgCo-R's luma has 8 or 9 of the 10 bits: 0 is under it
    black = [0, 512, 512] if matrix.startswith("ycgco-") else [64, 514, 514]
    assert np.array([luma[0], blue[0], red[0]]).tolist() == black
    assert np.array_equal(luma.reshape(162, 162)[36:126], _planes(ffmpeg, "in.mkv")[0])
    assert probe(ffprobe, "o.mkv", TOLD) == f"tvx{matrix}x{told.color_transfer}xbt2020"
