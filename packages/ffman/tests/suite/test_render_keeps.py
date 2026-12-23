"""What a render keeps of its source: colours, sync, pixels' shape, range, tags, each stream's own.

Each measured on the output file, against what the source was made with.
"""

import json
from pathlib import Path
from typing import cast

import pytest

from tests.support.media import ff, frames, probe, raw, tool, turned

GEN = ("ffmpeg", "-v", "error", "-y")
CLIP = ("-f", "lavfi", "-i", "testsrc2=s=160x90:r=25:d=0.4")
X264 = ("-c:v", "libx264", "-pix_fmt", "yuv420p")

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("place")]


@pytest.fixture
def place(ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty folder, the pinned ffmpeg checked."""
    assert ffmpeg
    monkeypatch.chdir(tmp_path)


def converted(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    """``ffman convert``'s notes; it must succeed."""
    status, err = ff(capsys, *argv)
    assert status == 0, err
    return err


def packets(ffprobe: str, path: str) -> int:
    """How many packets the picture, no cover, holds: its frames."""
    counted = (
        "-count_packets",
        "-select_streams",
        "V:0",
        "-show_entries",
        "stream=nb_read_packets",
    )
    return int(tool(ffprobe, "-v", "error", *counted, "-of", "csv=p=0", path))


def rgb(path: str) -> list[int]:
    """A one-colour picture's first pixel."""
    return list(
        raw(*GEN, "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")[:3]
    )


def test_chromatic_aberration_keeps_each_colour(capsys: pytest.CaptureFixture[str]) -> None:
    colour = "color=0xC8641E:s=64x64"  # 200, 100, 30: gave 30, 200, 100
    _ = tool(*GEN, "-f", "lavfi", "-i", colour, "-frames:v", "1", "-pix_fmt", "rgb24", "c.png")
    _ = converted(capsys, "-i", "c.png", "--vfx", "chromatic-aberration", "-o", "o.png")
    assert rgb("o.png") == rgb("c.png")


def test_a_mosh_keeps_a_late_pictures_start(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    late = ("-f", "lavfi", "-i", "sine=d=1", "-itsoffset", "0.52", *CLIP)
    _ = tool(*GEN, *late, "-map", "1:v", "-map", "0:a", *X264, "-c:a", "aac", "late.mkv")
    _ = converted(capsys, "-i", "late.mkv", "--vfx", "datamosh", "-o", "o.mkv")
    # a constant rate: the 13 frames of 0.52 s before its 10 are filled (it had 10, from 0)
    assert packets(ffprobe, "o.mkv") == 23
    assert float(probe(ffprobe, "o.mkv", "stream=start_time")) == 0


def text_width(path: str) -> int:
    """The columns the burned text covers, white on black."""
    grey = ("-f", "rawvideo", "-pix_fmt", "gray", "-")
    width = 1280 if path == "square.mkv" else 640
    whole = raw(*GEN, "-ss", "0.2", "-i", path, "-frames:v", "1", *grey)
    lit = [x for x in range(width) if max(whole[x::width]) > 128]
    return lit[-1] - lit[0] + 1


def test_burned_text_has_the_displays_shape(capsys: pytest.CaptureFixture[str]) -> None:
    _ = Path("s.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nmany words of text\n")
    for name, size, sar in (("wide", "640x720", "2"), ("square", "1280x720", "1")):
        black = ("-f", "lavfi", "-i", f"color=black:s={size}:r=25:d=0.4", "-vf", f"setsar={sar}")
        _ = tool(*GEN, *black, *X264, f"{name}-in.mkv")
        _ = converted(capsys, "-i", f"{name}-in.mkv", "--burn-subs", "s.srt", "-o", f"{name}.mkv")
    # each of its pixels shown two wide: half as many (they were as many, drawn twice as wide)
    assert 2 * text_width("wide.mkv") == pytest.approx(text_width("square.mkv"), rel=0.02)


def test_ffv1_keeps_a_full_range(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    ramp = "color=black:s=256x64:r=25:d=0.12,format=yuv420p,geq=lum=X:cb=128:cr=128"
    full = ("-vf", "setparams=range=pc", "-color_range", "pc", "-c:v", "ffv1")
    _ = tool(*GEN, "-f", "lavfi", "-i", ramp, *full, "full.mkv")
    for extra in ((), ("--vfx", "invert")):
        _ = converted(
            capsys, "-i", "full.mkv", "--video-codec", "ffv1", *extra, "-y", "-o", "o.mkv"
        )
        assert probe(ffprobe, "o.mkv", "stream=color_range") == "pc"
        grey = raw(
            *GEN, "-i", "o.mkv", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"
        )
        assert len(set(grey[:256])) >= 250  # 256 levels: 220 once squeezed into the limited range


def test_av1_is_lossless_on_moving_pictures(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    moving = ("-f", "lavfi", "-i", "mandelbrot=s=320x180:r=25", "-t", "0.6")
    ten = ("-pix_fmt", "yuv420p10le", "-c:v", "libx264", "-crf", "20")
    _ = tool(*GEN, *moving, *ten, "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--video-codec", "av1", "-o", "o.mkv")
    assert frames(ffmpeg, "-i", "o.mkv") == frames(ffmpeg, "-i", "in.mkv")


def boxes(held: bytes) -> list[bytes]:
    """An MP4's boxes, or a box's own: each its 32-bit size and name, then what it holds."""
    found: list[bytes] = []
    while held:
        size = int.from_bytes(held[:4], "big")
        found.append(held[:size])
        held = held[size:]
    return found


def test_a_cover_before_the_picture_is_not_drawn(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    red = ("-f", "lavfi", "-i", "color=red:s=64x64:r=25:d=0.04")
    both = ("-map", "0:v", "-map", "1:v", "-c:v:0", "mjpeg", "-disposition:v:0", "attached_pic")
    _ = tool(*GEN, *red, *CLIP, *both, "-c:v:1", "libx264", "-pix_fmt:v:1", "yuv420p", "last.mp4")
    # ffmpeg writes the cover's box last: others write it first, and ffmpeg numbers streams by it
    whole = boxes(Path("last.mp4").read_bytes())
    at = next(i for i, box in enumerate(whole) if box[4:8] == b"moov")
    inner = sorted(boxes(whole[at][8:]), key=lambda box: box[4:8] != b"udta")
    whole[at] = whole[at][:8] + b"".join(inner)
    _ = Path("in.mp4").write_bytes(b"".join(whole))
    assert probe(ffprobe, "in.mp4", "stream_disposition=attached_pic", "v").split() == ["1", "0"]
    _ = converted(capsys, "-i", "in.mp4", "-w", "80", "-o", "o.mkv")
    shown = probe(ffprobe, "o.mkv", "stream=width,height", "V:0")
    assert (shown, packets(ffprobe, "o.mkv")) == ("80x46", 10)


def test_a_photos_orientation_is_its_shape(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _ = tool(*GEN, *CLIP, "-frames:v", "1", "flat.jpg")
    _ = Path("turned.jpg").write_bytes(turned(Path("flat.jpg").read_bytes()))
    _ = converted(capsys, "-i", "turned.jpg", "-w", "45", "-o", "o.png")
    assert probe(ffprobe, "o.png", "stream=width,height") == "45x80"  # 90x160 shown: was 45x25


def test_an_images_name_is_no_pattern(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    for size, name in (("100x60", "a%d.png"), ("64x64", "a1.png")):
        source = ("-f", "lavfi", "-i", f"color=red:s={size}", "-frames:v", "1", "-update", "1")
        _ = tool(*GEN, *source, "t.png")
        _ = Path("t.png").rename(name)
    _ = converted(capsys, "-i", "a%d.png", "-w", "50", "-o", "o%d.png")
    assert probe(ffprobe, "concat:file:o%d.png|", "stream=width,height") == "50x30"
    assert not Path("o1.png").exists()


def test_each_sound_at_its_own_bitrate(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    tones = ("-f", "lavfi", "-i", "anoisesrc=d=2:c=pink", "-filter_complex")
    split = "[1:a]asplit[a][b];[a]aformat=channel_layouts=5.1[a];[b]aformat=channel_layouts=mono[b]"
    kept = ("-map", "0:v", "-map", "[a]", "-map", "[b]", *X264, "-c:a", "flac")
    _ = tool(*GEN, *CLIP, *tones, split, *kept, "in.mkv")
    # the 5.1's 1536 kbps on the mono, past libopus's 510 a stereo pair's: the job failed
    _ = converted(capsys, "-i", "in.mkv", "-w", "80", "--audio-codec", "opus", "-o", "o.mkv")
    assert probe(ffprobe, "o.mkv", "stream=channels", "a").split() == ["6", "1"]


def test_the_pictures_own_tags_and_marks(ffprobe: str, capsys: pytest.CaptureFixture[str]) -> None:
    own = (
        "-metadata:s:v",
        "language=jpn",
        "-metadata:s:v",
        "title=Main",
        "-disposition:v",
        "forced",
    )
    _ = tool(*GEN, *CLIP, *X264, *own, "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "-w", "80", "-o", "o.mkv")
    shown = tool(ffprobe, "-v", "error", "-show_streams", "-of", "json", "o.mkv")
    (stream,) = cast("dict[str, list[dict[str, dict[str, object]]]]", json.loads(shown))["streams"]
    assert (stream["tags"]["language"], stream["tags"]["title"]) == ("jpn", "Main")
    assert (stream["disposition"]["forced"], stream["disposition"]["default"]) == (1, 0)
