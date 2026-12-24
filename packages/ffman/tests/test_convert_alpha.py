"""What each output's codec leaves of a transparent picture, by its commands and its notes."""

import json
from pathlib import Path

import pytest

from ffman.cli import main
from ffman.jobs.convert import output
from ffman.media.probe import Media, parse
from ffman.media.run import Runner
from tests.support.media import tool

GEN = ("ffmpeg", "-v", "error", "-y")


def media(*pictures: dict[str, str]) -> Media:
    shape = {"codec_type": "video", "codec_name": "ffv1"}
    return parse(json.dumps({"streams": [{**shape, **own} for own in pictures]}))


def encoded(held: Media, codec: str, ext: str) -> str:
    with Runner(dry_run=True, cores=1) as runner:
        return " ".join(output.lossless_picture(runner, held, codec, ext))


def test_each_picture_is_encoded_by_its_own() -> None:
    held = media(
        {"pix_fmt": "gbrap10le", "time_base": "1/25", "color_range": "pc"},
        {"pix_fmt": "yuv420p", "time_base": "1/30"},
        {"pix_fmt": "yuva420p", "time_base": "1/24", "color_range": "pc"},
    )
    own = "-enc_time_base:v:1 1/30"
    assert encoded(held, "av1", "mkv").endswith(
        " -enc_time_base:v 1/25 -filter:v:0 format=rgb48le,format=gbrp10le"
        + f" {own} -filter:v:2 format=yuv420p -enc_time_base:v:2 1/24"
    )
    vp9 = encoded(held, "vp9", "webm")  # which holds the third's
    assert vp9.endswith(f"format=gbrp10le {own} -enc_time_base:v:2 1/24")
    ffv1 = encoded(held, "ffv1", "mkv")
    assert ffv1.startswith("-map 0:V? -c:v ffv1 ")
    assert ffv1.endswith(
        f"-color_range pc -enc_time_base:v 1/25 {own} -color_range:v:1 unknown"
        + " -enc_time_base:v:2 1/24 -color_range:v:2 pc"
    )
    assert encoded(media(), "h264", "mp4").endswith("-enc_time_base:v demux")


@pytest.fixture
def clear(ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A clear video, one of two pictures, a clear image and an opaque video, in a folder."""
    assert ffmpeg
    monkeypatch.chdir(tmp_path)
    grey = "color=gray:s=64x64:r=10:d=0.2,format"
    for name, pix_fmt in (("in.mkv", "yuva444p12le"), ("opaque.mkv", "yuv444p")):
        _ = tool(*GEN, "-f", "lavfi", "-i", f"{grey}={pix_fmt}", "-c:v", "ffv1", name)
    _ = tool(*GEN, "-i", "in.mkv", "-frames:v", "1", "-pix_fmt", "rgba", "in.png")
    both = ("-i", "opaque.mkv", "-i", "in.mkv", "-map", "0", "-map", "1", "-c", "copy")
    _ = tool(*GEN, *both, "two.mkv")


GONE = "transparency: {} holds none of {}: left out"
ROUNDED = "depth: {} holds {} bits of {}: rounded"
HALVED = "colours: hevc holds a transparency at 4:2:0 alone: {} halved"
MOSH = "--datamosh: the picture's transparency: its MPEG-4 holds none: left out"


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("clear")
@pytest.mark.parametrize(
    ("asked", "notes", "shown"),
    [
        (
            "in.mkv --video-codec h264 -o o.mp4",
            [
                f"the picture's {GONE.format('h264', 'yuva444p12le')}",
                f"the picture's {ROUNDED.format('h264', 10, 'yuva444p12le')}",
            ],
            "-filter:v:0 format=yuv444p12le ",
        ),
        (
            "two.mkv --video-codec av1 -o o.mkv",
            [f"video track 2's {GONE.format('av1', 'yuva444p12le')}"],
            "-filter:v:1 format=yuv444p12le ",
        ),
        ("in.mkv --video-codec ffv1 -o o.mkv", [], "-c:v ffv1 "),
        (
            "in.mkv -w 32 --video-codec av1 -o o.mkv",
            [f"the picture's {GONE.format('av1', 'yuva444p12le')}"],
            ",format=yuv444p12le[v]",
        ),
        (
            "in.png -w 32 -o o.jpg",
            [f"the picture's {GONE.format('a .jpg', 'rgba')}"],
            "-c:v mjpeg ",
        ),
        ("in.png -w 32 -o o.webp", [], "-c:v libwebp "),
        (
            "in.mkv -w 32 -o o.gif",
            ["the picture's transparency: a .gif holds a pixel clear or opaque: the rest rounded"],
            "-c:v gif ",
        ),
        ("opaque.mkv --vfx datamosh -o o.gif", [], "-c:v gif "),
        ("in.mkv --vfx datamosh -o o.gif", [MOSH], "-c:v gif "),
        (  # opaque after the mosh: HEVC's 12 bits and 4:4:4, not the 10 and 4:2:0 of its alpha
            "in.mkv --vfx datamosh --video-codec hevc -o o.mkv",
            [MOSH],
            "format=yuva444p12le,format=yuv444p12le[v]",
        ),
        (
            "in.mkv --vfx invert --video-codec hevc -o o.mkv",
            [
                f"the picture's {HALVED.format('yuva444p12le')}",
                f"the picture's {ROUNDED.format('hevc', 10, 'yuva444p12le')}",
            ],
            ",format=yuva444p12le[v]",
        ),
        ("opaque.mkv -w 32 --video-codec hevc -o o.mkv", [], "setsar=1[v]"),
    ],
)
def test_what_each_output_leaves(
    capsys: pytest.CaptureFixture[str], asked: str, notes: list[str], shown: str
) -> None:
    assert main(["convert", "--dry-run", "-i", *asked.split()]) == 0
    ran = capsys.readouterr()
    told = [line.removeprefix("ffman: ") for line in ran.err.splitlines()]
    assert [line for line in told if "scene cut" not in line] == notes
    assert shown in ran.out


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("clear")
def test_youtubes_h264_has_no_transparency(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "--dry-run", "-i", "in.mkv", "-p", "youtube", "-o", "o.mp4"]) == 0
    assert f"the picture's {GONE.format('h264', 'yuva444p12le')}" in capsys.readouterr().err
