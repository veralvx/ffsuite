"""``--vfx datamosh`` by its frames: which scene each is of, and when each is shown."""

from itertools import pairwise
from pathlib import Path
from typing import Final

import pytest

from tests.support.media import GEN, ff, raw, tool

LOSSLESS: Final = ("-c:v", "ffv1", "-pix_fmt", "yuv420p")
SIZE: Final = (160, 96)


def cut(name: str, lengths: tuple[int, ...], rate: str = "25", last: str = "null") -> None:
    """Scenes of ``lengths`` frames, by turns a chart and a fractal, each always moving."""
    size = f"{SIZE[0]}x{SIZE[1]}"
    kinds = (f"testsrc2=s={size}:r={rate}", f"mandelbrot=s={size}:r={rate}")
    parts = [
        f"{kinds[i % 2]},trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
        for i, n in enumerate(lengths)
    ]
    joined = "".join(f"[s{i}]" for i in range(len(lengths)))
    graph = ";".join([*parts, f"{joined}concat=n={len(lengths)},{last}[v]"])
    _ = tool(
        *GEN, "-filter_complex", graph, "-map", "[v]", "-fps_mode", "passthrough", *LOSSLESS, name
    )


def moshed(capsys: pytest.CaptureFixture[str], name: str, spec: str = "datamosh") -> str:
    status, err = ff(capsys, "-i", name, "--vfx", spec, "-o", "o.mkv", "-y")
    assert status == 0
    return err


def frames(name: str) -> list[bytes]:
    grey = ("-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
    whole, one = raw(*GEN, "-i", name, "-map", "0:v:0", *grey), SIZE[0] * SIZE[1]
    return [whole[at : at + one] for at in range(0, len(whole), one)]


def unlike(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def repeated(shown: list[bytes]) -> list[int]:
    return [n for n, (a, b) in enumerate(pairwise(shown), 1) if a == b]


def times(ffprobe: str, name: str) -> list[float]:
    shown = ("-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0")
    return sorted(float(line) for line in tool(ffprobe, "-v", "error", *shown, name).split())


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
@pytest.mark.parametrize(("rate", "at"), [("30000/1001", 37), ("24000/1001", 38), ("60", 40)])
def test_a_cut_melts_at_any_rate(capsys: pytest.CaptureFixture[str], rate: str, at: int) -> None:
    """The keyframe was forced a frame late where the cut's time as text fell past it: none melted."""
    cut("in.mkv", (at, 6), rate)
    _ = moshed(capsys, "in.mkv")
    source, shown = frames("in.mkv"), frames("o.mkv")
    assert (len(shown), repeated(shown)) == (len(source), [at])  # the frame before held
    assert all(unlike(shown[n], source[n]) > 40 for n in range(at, at + 6))


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_long_scene_is_left_whole(capsys: pytest.CaptureFixture[str]) -> None:
    """ffmpeg's own keyframe, at 600 frames, was dropped too: a stutter, with no cut there."""
    cut("in.mkv", (610, 5))
    _ = moshed(capsys, "in.mkv")
    assert repeated(frames("o.mkv")) == [610]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_mosh_is_not_healed_by_the_one_before(capsys: pytest.CaptureFixture[str]) -> None:
    """Cuts at 20 and 30, each to last 15 frames: the first's end healed the second at 35."""
    cut("in.mkv", (20, 10, 30))
    _ = moshed(capsys, "in.mkv", "datamosh:0.6")
    source, shown = frames("in.mkv"), frames("o.mkv")
    assert unlike(shown[44], source[44]) > 10
    assert unlike(shown[45], source[45]) < 2


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_hundred_heals_and_more(capsys: pytest.CaptureFixture[str]) -> None:
    """ffmpeg's expressions nest 100 deep: it refused to begin."""
    cut("in.mkv", (6,) * 120)
    _ = moshed(capsys, "in.mkv", "datamosh:0.1")
    assert repeated(frames("o.mkv")) == [*range(6, 720, 6)]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_frames_at_a_varying_rate_keep_their_times(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """60 a second, then 10: re-timed to the average, an MP4 of them lost a third."""
    slow = "settb=1/1000,setpts='if(lt(N,60),N*1000/60,1000+(N-60)*100)'"
    cut("in.mkv", (30, 90), "60", slow)
    _ = moshed(capsys, "in.mkv")
    was = times(ffprobe, "in.mkv")
    assert times(ffprobe, "o.mkv") == [at for n, at in enumerate(was) if n != 30]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_pixels_keep_their_shape(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    """MPEG-4's aspect has terms to 255: 427:320 came out 255:191."""
    cut("in.mkv", (5, 5), last="setsar=427/320:max=427")
    _ = moshed(capsys, "in.mkv")
    shape = ("-show_entries", "stream=sample_aspect_ratio", "-of", "csv=p=0")
    assert tool(ffprobe, "-v", "error", *shape, "o.mkv").strip() == "427:320"


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_picture_with_no_cut_is_left_as_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    """It went through the MPEG-4 all the same."""
    cut("in.mkv", (12,))
    assert "no scene cut found, so nothing melts" in moshed(capsys, "in.mkv")
    assert frames("o.mkv") == frames("in.mkv")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
@pytest.mark.parametrize(("source", "apart"), [("in.mkv", "0"), ("in.mp4", "0.000003")])
def test_two_frames_at_one_time(
    ffprobe: str, capsys: pytest.CaptureFixture[str], source: str, apart: str
) -> None:
    """MPEG-4 refuses them, and those it counts as one: the second goes, shown for no time."""
    cut("apart.mkv", (10, 10))
    moved = f"settb=1/1000000,setpts='(N/25-eq(N,5)*(1/25-{apart}))/TB'"
    ticks = ("-fps_mode", "passthrough", "-enc_time_base:v", "1/1000000", "-c:v", "ffv1")
    scale = ("-video_track_timescale", "1000000") if source == "in.mp4" else ()
    _ = tool(*GEN, "-i", "apart.mkv", "-vf", moved, *ticks, *scale, source)
    was = times(ffprobe, source)
    assert was[5] - was[4] == pytest.approx(float(apart))
    _ = moshed(capsys, source)
    kept = [round(at, 3) for n, at in enumerate(was) if n not in {5, 10}]
    assert times(ffprobe, "o.mkv") == kept


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_picture_begins_with_its_first_frame(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A broadcast's begins amid a scene: what comes before its first keyframe is not shown."""
    cut("in.mkv", (30, 30))
    coded = (
        "-c:v",
        "libx264",
        "-g",
        "20",
        "-keyint_min",
        "20",
        "-sc_threshold",
        "0",
        "-c:a",
        "aac",
    )
    _ = tool(*GEN, "-i", "in.mkv", "-f", "lavfi", "-i", "sine=d=2.4", *coded, "whole.ts")
    whole = Path("whole.ts").read_bytes()
    _ = Path("in.ts").write_bytes(whole[len(whole) // 188 // 5 * 188 :])
    _ = moshed(capsys, "in.ts", "invert")
    begun = times(ffprobe, "o.mkv")
    _ = moshed(capsys, "in.ts")
    assert begun[0] > 0
    assert times(ffprobe, "o.mkv") == begun


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_a_raw_stream_keeps_its_rate(capsys: pytest.CaptureFixture[str]) -> None:
    """ffprobe tells 25 and 60 of a raw H.264 of 30: the cut's place was not filled."""
    cut("in.mkv", (10, 10), "30")
    _ = tool(*GEN, "-i", "in.mkv", "-c:v", "libx264", "-bf", "0", "in.h264")
    _ = moshed(capsys, "in.h264")
    assert len(frames("o.mkv")) == 20


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("here", "ffmpeg")
def test_cuts_past_an_arguments_length(capsys: pytest.CaptureFixture[str]) -> None:
    """Linux gives one argument 128 KiB, some 11,000 cuts."""
    flashing = "color=black:s=16x16:r=25:d=1040,drawbox=c=white:t=fill:enable='mod(n,4)-lt(mod(n,4),2)*mod(n,4)'"
    _ = tool(*GEN, "-f", "lavfi", "-i", flashing, "-c:v", "ffv1", "-g", "1", "in.mkv")
    _ = moshed(capsys, "in.mkv")
