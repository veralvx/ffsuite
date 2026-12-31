"""A burn, a stamp and a resize on a matrix ``ass`` or swscale has not (graph/script.py)."""

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np
import pytest

from ffman.graph import Filter, Labels, Open
from ffman.graph.script import Held, drawn
from ffman.graph.source import LEVEL
from ffman.media.probe import Video
from tests.support.matrices import PQ, SDR, UNDRAWN, furthest, wanted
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


@pytest.mark.parametrize("transfer", [PQ, SDR])
@pytest.mark.parametrize("matrix", UNDRAWN)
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


@pytest.mark.parametrize("matrix", [*UNDRAWN, "ycgco"])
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


@pytest.mark.parametrize("form", ["yuv420p10le", "yuva420p10le"])
def test_its_pixels_shape_is_kept(
    ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str], form: str
) -> None:
    """To the digit."""
    made = f"testsrc2=s=64x36:r=5:d=0.4,format={form},setsar=128/117:max=128"
    told = f"setparams=colorspace=ictcp:range=tv:color_primaries=bt2020:color_trc={PQ}"
    given = ("-f", "lavfi", "-i", f"{made},{told}", "-c:v", "ffv1", "in.mkv")
    _ = tool(ffmpeg, "-v", "error", *given)
    _ = Path("s.ass").write_text(SCRIPT)
    status, err = ff(capsys, "-i", "in.mkv", "--burn-subs", "s.ass", *FFV1, "-o", "out.mkv")
    assert status == 0, err
    shape = "stream=sample_aspect_ratio"
    assert probe(ffprobe, "in.mkv", shape) == "128:117"
    assert probe(ffprobe, "out.mkv", shape) == "128:117"


@pytest.mark.parametrize("matrix", [*UNDRAWN, "ycgco"])
@pytest.mark.parametrize(
    "asked",
    [
        ("-o", "o.gif"),
        ("--vfx", "blur", *FFV1, "-o", "o.mkv"),
        ("--bblur", "5", *FFV1, "-o", "o.mkv"),
    ],
    ids=["gif", "blur", "bars"],
)
def test_what_needs_rgb_is_refused_after_a_resize_too(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], matrix: str, asked: tuple[str, ...]
) -> None:
    """swscale has no such matrix: never made by another's, unsaid."""
    _ = _source(ffmpeg, matrix)
    status, _ = ff(capsys, "-i", "in.mkv", "-w", "80", "-H", "80", *asked)
    assert status == 1


@pytest.mark.parametrize("alpha", [0, 128, 255])
@pytest.mark.parametrize("size", [(64, 36), (65, 37)], ids=str)
def test_a_transparent_pictures_chromas_are_the_scripts(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], size: tuple[int, int], alpha: int
) -> None:
    """Two shapes that meet in a chroma's pixels, over all of it: theirs at each edge too."""
    width, height = size
    told = "colorspace=chroma-derived-nc:range=tv:color_primaries=bt2020:color_trc=bt2020-10"
    grey = f"geq=lum=100:cb=60:cr=200:a={alpha}"
    given = f"color=s=80x80:r=5:d=0.4,format=yuva444p,crop={width}:{height}:exact=1,{grey}"
    made = f"{given},format=yuva420p,setparams={told}"
    _ = tool(ffmpeg, "-v", "error", "-f", "lavfi", "-i", made, "-c:v", "ffv1", "in.mkv")
    head, _, event = SCRIPT.partition("Dialogue:")
    head = head.replace("X: 162", f"X: {width}").replace("Y: 90", f"Y: {height}")
    line = event.partition("m 0 0")[0]
    cut = ("m -9 -9 l 21 -9 21 99 -9 99", "m 21 -9 l 99 -9 99 99 21 99")
    _ = Path("s.ass").write_text(head + "\n".join(f"Dialogue:{line}{shape}" for shape in cut))
    status, err = ff(capsys, "-i", "in.mkv", "--burn-subs", "s.ass", *FFV1, "-o", "out.mkv")
    assert status == 0, err
    frame = ("-frames:v", "1", "-f", "rawvideo", "-")
    codes = np.frombuffer(raw(ffmpeg, "-v", "error", "-i", "out.mkv", *frame), np.uint8)
    half = -(-width // 2) * -(-height // 2)
    of = replace(
        video(*size),
        pix_fmt="yuva420p",
        color_space="chroma-derived-nc",
        color_range="tv",
        color_primaries="bt2020",
        color_transfer=SDR,
    )
    red = wanted((255, 0, 0), of, 8)
    for one in (1, 2):
        start = width * height + (one - 1) * half
        plane = codes[start : start + half].astype(np.float64)
        assert furthest(plane, red[one : one + 1]) <= 3


@pytest.mark.parametrize(
    ("form", "apart"),
    [
        *(("nv12", "yuv420p"), ("uyvy422", "yuv422p"), ("yuv420p10be", "yuv420p10le")),
        *(("p010le", "yuv420p10le"), ("xv36le", "yuv444p12le")),
    ],
)
def test_a_packed_picture_is_drawn_on(ffmpeg: str, form: str, apart: str) -> None:
    """Taken apart, for ``ass`` and ``blend`` take none; each code back in its place."""
    told = replace(video(64, 36), pix_fmt=form, color_space="ictcp", color_range="tv")
    _ = Path("s.ass").write_text(SCRIPT.replace("80", "20"))
    script = Filter("ass", (("filename", "s.ass"),))
    graph = drawn(Open(("0:v",)), (script,), Held(form, 64, 36), told, Labels())
    source = f"testsrc2=s=64x36,format={form},setparams=colorspace=ictcp:range=tv"
    given = ("-v", "error", "-f", "lavfi", "-i", source, "-frames:v", "1", "-filter_complex")
    codes = (LEVEL, Filter("format", (apart,)))
    was, now = (
        np.frombuffer(
            raw(ffmpeg, *given, made.close("v").render(), "-map", "[v]", "-f", "rawvideo", "-"),
            np.uint16 if apart.endswith("le") else np.uint8,
        )[: 64 * 36].reshape(36, 64)
        for made in (Open(("0:v",), codes), graph.then(*codes))
    )
    assert np.array_equal(now[:, 24:], was[:, 24:])
    assert not np.array_equal(now[:, :8], was[:, :8])
