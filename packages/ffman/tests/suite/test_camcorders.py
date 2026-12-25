"""``--vfx camcorder`` by its frames: its marks apart, in their shape, and there to the end."""

import re
from itertools import groupby, pairwise
from pathlib import Path
from typing import Final

import pytest

from tests.support.media import GEN, ff, raw, tool

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("here", "ffmpeg")]
AT: Final = "camcorder:date=1999-12-31,time=11:59:50"
LIT: Final = 200


def stamped(capsys: pytest.CaptureFixture[str], source: str) -> None:
    assert ff(capsys, "-i", source, "--vfx", AT, "-o", "o.mkv", "-y")[0] == 0


def rows(width: int, *filters: str) -> list[bytes]:
    """The stamp's first frame, grey, through ``filters`` to ``width`` across."""
    grey = ("-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-")
    whole = raw(*GEN, "-i", "o.mkv", "-vf", ",".join((*filters, "format=gray")), *grey)
    return [whole[at : at + width] for at in range(0, len(whole), width)]


def lit(lines: list[bytes]) -> list[int]:
    """The columns with a lit pixel in any of ``lines``."""
    return [x for x in range(len(lines[0])) if any(line[x] > LIT for line in lines)]


def runs(columns: list[int]) -> list[tuple[int, int]]:
    """Each stretch of them with no gap, its first and last."""
    held = [
        [x for _, x in group] for _, group in groupby(enumerate(columns), lambda at: at[1] - at[0])
    ]
    return [(stretch[0], stretch[-1]) for stretch in held]


def test_a_tall_pictures_marks_are_apart(capsys: pytest.CaptureFixture[str]) -> None:
    """A phone's 9:20: by its height, the counter covered the triangle and the date SP."""
    tall = "color=black:s=540x1200:r=5:d=0.4"
    _ = tool(*GEN, "-f", "lavfi", "-i", tall, "-c:v", "ffv1", "in.mkv")
    stamped(capsys, "in.mkv")
    shown = rows(540)
    for part in (shown[:200], shown[-40:]):  # PLAY and the counter; SP and the date
        columns = lit(part)
        widest = max(b - a for a, b in pairwise(columns))
        assert widest > 540 // 5


def test_the_marks_are_as_shown_on_any_pixels(capsys: pytest.CaptureFixture[str]) -> None:
    """Of pixels twice as wide, the triangle was twice as long, and its margins twice."""
    made: list[tuple[int, int, int]] = []
    for size, sar in (("1280x720", 1), ("640x720", 2)):
        black = f"color=black:s={size}:r=5:d=0.4,setsar={sar}"
        _ = tool(*GEN, "-f", "lavfi", "-i", black, "-c:v", "ffv1", "in.mkv")
        stamped(capsys, "in.mkv")
        top = lit(rows(1280, "scale=1280:720:flags=neighbor")[:120])
        first, last = runs([x for x in top if x < 640])[-1]  # the triangle
        made.append((top[0], last - first, 1279 - top[-1]))
    square, wide = made
    assert all(abs(a - b) <= 4 for a, b in zip(square, wide, strict=True))


def lasting(capsys: pytest.CaptureFixture[str], source: str, count: int) -> None:
    """The stamp is on each of the ``count`` frames."""
    stamped(capsys, source)
    told = "signalstats,metadata=mode=print:key=lavfi.signalstats.YMAX:file=-"
    peaks = re.findall(
        r"YMAX=(\d+)", raw(*GEN, "-i", "o.mkv", "-vf", told, "-f", "null", "-").decode()
    )
    assert len(peaks) == count
    assert min(map(int, peaks)) > 150


@pytest.mark.parametrize("rate", [5, 15, 50])
def test_a_raw_streams_stamp_lasts(capsys: pytest.CaptureFixture[str], rate: int) -> None:
    """ffprobe tells 25 a second of each: at 15, the stamp was gone after three fifths."""
    black = f"color=black:s=160x90:r={rate}:d=10"
    _ = tool(*GEN, "-f", "lavfi", "-i", black, "-c:v", "libx264", "in.h264")
    lasting(capsys, "in.h264", 10 * rate)


def test_a_live_files_stamp_lasts(capsys: pytest.CaptureFixture[str]) -> None:
    """One of no length, its frames ever slower, its packets with side data: turned a quarter."""
    slower = "color=black:s=160x90:r=25:d=4,setpts='(N+N*N/50)/25/TB'"
    coded = ("-fps_mode", "passthrough", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    _ = tool(*GEN, "-f", "lavfi", "-i", slower, *coded, "up.mp4")
    turned = ("-display_rotation", "90", "-i", "up.mp4", "-c", "copy", "-f", "matroska", "-")
    _ = Path("in.mkv").write_bytes(raw(*GEN, *turned))  # through a pipe: nothing goes back
    lasting(capsys, "in.mkv", 100)


def test_the_stamp_is_white_on_rgb(capsys: pytest.CaptureFixture[str]) -> None:
    """A script that names no matrix is libass's old one's, limited: 235."""
    black = "color=black:s=640x360,format=rgb24"
    _ = tool(*GEN, "-f", "lavfi", "-i", black, "-frames:v", "1", "in.png")
    assert ff(capsys, "-i", "in.png", "--vfx", AT, "-o", "o.png", "-y")[0] == 0
    whole = raw(*GEN, "-i", "o.png", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    assert max(whole) == 255
