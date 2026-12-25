"""``--vfx camcorder`` by its frames: its marks apart, in their shape, and there to the end."""

import re
from itertools import groupby, pairwise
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


@pytest.mark.parametrize("rate", ["15", "24", "50"])
def test_a_raw_streams_stamp_lasts(capsys: pytest.CaptureFixture[str], rate: str) -> None:
    """ffprobe tells 25 a second of each: at 15, the stamp was gone after three fifths."""
    black = f"color=black:s=160x90:r={rate}:d=30"
    _ = tool(*GEN, "-f", "lavfi", "-i", black, "-c:v", "libx264", "in.h264")
    stamped(capsys, "in.h264")
    told = "signalstats,metadata=mode=print:key=lavfi.signalstats.YMAX:file=-"
    peaks = re.findall(
        r"YMAX=(\d+)", raw(*GEN, "-i", "o.mkv", "-vf", told, "-f", "null", "-").decode()
    )
    assert len(peaks) == 30 * int(rate)
    assert min(map(int, peaks)) > 150
