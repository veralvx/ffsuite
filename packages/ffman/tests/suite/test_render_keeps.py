"""What a render keeps of its source: colours, sync, pixels' shape, range, tags, each stream's own.

Each measured on the output file, against what the source was made with.
"""

import json
import math
import zlib
from itertools import pairwise
from pathlib import Path
from typing import cast

import pytest

from ffman.effects import VIDEO
from tests.support.media import ff, frames, probe, raw, tool
from tests.support.pictures import turned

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
    # its own 10 frames from its own start, as every effect's: nothing fills the time before
    assert packets(ffprobe, "o.mkv") == 10
    start = float(probe(ffprobe, "o.mkv", "stream=start_time"))
    assert start == 0.52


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


def alphas(path: str, part: str = "null") -> set[int]:
    """The alpha of a picture's pixels, of a part of it."""
    whole = raw(
        *GEN, "-i", path, "-vf", part, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"
    )
    return set(whole[3::4])


@pytest.mark.parametrize("effect", [e.name for e in VIDEO if e.name != "datamosh"])
def test_an_effect_keeps_a_pictures_transparency(
    capsys: pytest.CaptureFixture[str], effect: str
) -> None:
    half = "color=red:s=64x64,format=rgba,geq=r=200:g=100:b=30:a='if(lt(X,32),0,255)'"
    _ = tool(*GEN, "-f", "lavfi", "-i", half, "-frames:v", "1", "in.png")
    _ = converted(capsys, "-i", "in.png", "--vfx", effect, "-o", "o.png")
    drawn = effect == "camcorder"  # its stamp seen on the clear half too, partly clear itself
    # the edge between, softened (auto: a sigma of 0.64), or its next pixel by a hundredth moved, or
    # glowing (a sigma of 1.6); or, on tape, late by 9 in the last row
    near = {"blur": 8, "chromatic-aberration": 1, "halation": 8, "vhs": 9, "crt": 1}.get(effect, 0)
    assert alphas("o.png", f"crop={32 - near}:64:{32 + near}:0") == {255}
    assert alphas("o.png", f"crop={32 - near}:64:0:0") == {0} or drawn


def test_a_mosh_tells_of_a_transparency_it_loses(capsys: pytest.CaptureFixture[str]) -> None:
    _ = tool(*GEN, *CLIP, "-pix_fmt", "yuva420p", "-c:v", "ffv1", "in.mkv")
    said = "ffman: --datamosh: the picture's transparency: its MPEG-4 holds none: left out\n"
    assert said in converted(capsys, "-i", "in.mkv", "--vfx", "datamosh", "-o", "o.mkv")
    assert said not in converted(capsys, "-i", "in.mkv", "--vfx", "invert", "-o", "i.mkv")


def test_a_gif_keeps_a_pictures_transparency(capsys: pytest.CaptureFixture[str]) -> None:
    half = "color=red:s=64x64,format=rgba,geq=r=200:g=100:b=30:a='if(lt(X,32),0,255)'"
    _ = tool(*GEN, "-f", "lavfi", "-i", half, "-frames:v", "1", "in.png")
    _ = converted(capsys, "-i", "in.png", "-w", "32", "-o", "o.gif")
    assert alphas("o.gif") == {0, 255}


@pytest.mark.parametrize("effect", ["invert", "chromatic-aberration", "halation", "blur"])
def test_an_effect_keeps_a_pictures_depth(capsys: pytest.CaptureFixture[str], effect: str) -> None:
    ramp = "color=black:s=1024x32:d=0.04,format=gray10le,geq=lum=X,format=gbrp10le"
    _ = tool(*GEN, "-f", "lavfi", "-i", ramp, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--vfx", effect, "-o", "o.mkv")
    grey = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "gray16le", "-")
    assert len({grey[i : i + 2] for i in range(0, 2048, 2)}) > 800  # of 1024: 8 bits hold 256


def test_an_interlaced_picture_is_deinterlaced_before_its_scale(
    ffprobe: str, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    bar = "color=black:s=320x240:r=50:d=0.4,format=gray,geq=lum='255*between(X,N*8,N*8+40)'"
    fields = ("-vf", "tinterlace=mode=interleave_top,setfield=tff,format=yuv420p")
    _ = tool(*GEN, "-f", "lavfi", "-i", bar, *fields, "-c:v", "ffv1", "in.mkv")
    assert probe(ffprobe, "in.mkv", "stream=field_order") == "tb"
    for name, size in (("size", ("-w", "160")), ("effect", ("--vfx", "invert"))):
        note = converted(capsys, "-i", "in.mkv", *size, "-o", f"{name}.mkv")
        assert "ffman: interlaced: deinterlaced, a frame a pair of fields" in note
        assert probe(ffprobe, f"{name}.mkv", "stream=field_order") == "progressive"
    # the whole combed: each row beside the next, the bar 8 px on
    grey = raw(
        ffmpeg,
        "-v",
        "error",
        "-i",
        "effect.mkv",
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    )
    rows = [grey[i : i + 320] for i in range(320 * 100, 320 * 140, 320)]
    columns = ([row[x] for row in rows] for x in range(320))
    assert max(sum(a != b for a, b in pairwise(column)) for column in columns) <= 2


def pq_light(signal: float) -> float:
    """SMPTE ST 2084's curve: a signal's light, of 10,000 nits."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    root = math.pow(signal, 1 / m2)
    return math.pow(max(root - c1, 0) / (c2 - c3 * root), 1 / m1)


def test_a_blur_averages_an_hdr_pictures_light(capsys: pytest.CaptureFixture[str]) -> None:
    lines = "color=black:s=64x64:r=25:d=0.04,format=gbrp10le,geq=r='X':g='300+400*mod(X,2)':b='X'"
    tags = "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=gbr"
    _ = tool(*GEN, "-f", "lavfi", "-i", f"{lines},{tags}", "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--vfx", "blur:4", "-o", "o.mkv")
    middle = "extractplanes=g,crop=1:1:32:32"
    level = raw(*GEN, "-i", "o.mkv", "-vf", middle, "-f", "rawvideo", "-pix_fmt", "gray10le", "-")
    mean = (pq_light(300 / 1023) + pq_light(700 / 1023)) / 2  # by the display's 2.4: 18% less
    assert pq_light(int.from_bytes(level, "little") / 1023) == pytest.approx(mean, rel=0.02)


@pytest.mark.parametrize(("transfer", "white"), [("smpte2084", 143), ("arib-std-b67", 180)])
def test_text_on_an_hdr_picture_is_as_bright_as_a_page(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], transfer: str, white: int
) -> None:
    _ = Path("s.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\n\u2588\u2588\u2588\u2588\n")
    tags = f"setparams=color_trc={transfer}:color_primaries=bt2020:colorspace=bt2020nc:range=tv"
    black = f"color=black:s=640x360:r=25:d=0.2,format=yuv420p,{tags}"
    _ = tool(*GEN, "-f", "lavfi", "-i", black, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--burn-subs", "s.srt", "-o", "o.mkv")
    luma = raw(
        ffmpeg,
        "-v",
        "error",
        "-i",
        "o.mkv",
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "yuv420p",
        "-",
    )
    assert max(luma[: 640 * 360]) == pytest.approx(white, abs=1)  # 235, the picture's peak


def test_a_reversed_gif_holds_each_frame_as_long(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    varying = ("-vf", "select='lt(n,5)+not(mod(n,5))'", "-fps_mode", "vfr", *X264)
    clip = ("-f", "lavfi", "-i", "testsrc2=s=64x64:r=25:d=0.96")
    _ = tool(*GEN, *clip, *varying, "in.mkv")  # 5 frames 40 ms apart, then 200 ms apart
    _ = converted(capsys, "-i", "in.mkv", "-w", "32", "--loop-reverse", "-o", "o.gif")
    shown = tool(
        ffprobe, "-v", "error", "-show_entries", "packet=duration", "-of", "csv=p=0", "o.gif"
    )
    forward, back = [4, 4, 4, 4, 4, 20, 20, 20, 4], [20, 20, 20, 4, 4, 4, 4]
    assert [int(n) for n in shown.split()] == forward + back  # back: 4, 4, 4, 20, 20, 20, 4


def test_a_gif_is_no_faster_than_browsers_play(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    clip = ("-f", "lavfi", "-i", "testsrc2=s=64x64:r=60:d=1")
    _ = tool(*GEN, *clip, *X264, "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "-w", "32", "-o", "o.gif")
    shown = tool(
        ffprobe, "-v", "error", "-show_entries", "packet=duration", "-of", "csv=p=0", "o.gif"
    )
    assert {int(n) for n in shown.split()} == {2}  # some 1: shown for 10


def test_a_raw_streams_camcorder_counts_to_its_end(
    ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    clip = ("-f", "lavfi", "-i", "color=black:s=320x240:r=25:d=3")
    _ = tool(*GEN, *clip, *X264, "in.h264")  # it holds no length
    _ = converted(capsys, "-i", "in.h264", "--vfx", "camcorder", "-o", "o.mkv")
    last = raw(
        ffmpeg,
        "-v",
        "error",
        "-i",
        "o.mkv",
        "-vf",
        "select=eq(n\\,70)",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    )
    assert max(last) > 200  # gone after a second


def test_sizes_a_filter_refuses(capsys: pytest.CaptureFixture[str]) -> None:
    for name, size in (("dot", "1x1"), ("row", "40x1"), ("wide", "1000x2")):
        _ = tool(*GEN, "-f", "lavfi", "-i", f"color=red:s={size}", "-frames:v", "1", f"{name}.png")
    for effect in ("blur", "halation", "vhs"):  # ffmpeg aborted: its gblur wrote past its memory
        _ = converted(capsys, "-i", "dot.png", "--vfx", effect, "-o", f"{effect}.png")
    _ = converted(capsys, "-i", "dot.png", "-w", "1", "-H", "1", "-b", "-o", "b.png")
    _ = converted(capsys, "-i", "row.png", "--vfx", "vhs", "-o", "o.png")
    status, err = ff(capsys, "-i", "wide.png", "-w", "100", "-H", "100", "-o", "p.png")
    assert (status, "a fit of 1000x2 into 100x100 leaves no picture" in err) == (1, True)


def test_an_odd_full_colour_video_for_youtube(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    clip = ("-f", "lavfi", "-i", "testsrc2=s=161x91:r=25:d=0.4,format=yuv444p")
    _ = tool(*GEN, *clip, "-c:v", "ffv1", "in.mkv")
    assert probe(ffprobe, "in.mkv", "stream=width,height") == "161x91"
    _ = converted(capsys, "-i", "in.mkv", "-p", "youtube", "-o", "o.mp4")  # x264 refused it
    assert probe(ffprobe, "o.mp4", "stream=width,height") == "160x90"


def composited(ffmpeg: str, path: str) -> bytes:
    """The transparent left half of a picture, over black: its light."""
    over = "color=black:s=640x360[b];[b][0:v]overlay=format=auto,crop=320:360:0:0"
    return raw(
        ffmpeg,
        "-v",
        "error",
        "-i",
        path,
        "-filter_complex",
        over,
        "-frames:v",
        "1",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "-",
    )


@pytest.mark.parametrize("effects", [(), ("--vfx", "invert")], ids=["alone", "with an effect"])
@pytest.mark.parametrize("pix_fmt", ["yuva420p", "gbrap16le"])
def test_a_caption_is_seen_on_a_transparent_part(
    ffmpeg: str, capsys: pytest.CaptureFixture[str], effects: tuple[str, ...], pix_fmt: str
) -> None:
    half = "color=red:s=640x360:d=0.2,format=gbrap,geq=r=0:g=0:b=0:a='if(lt(X,320),0,255)'"
    _ = tool(*GEN, "-f", "lavfi", "-i", half, "-pix_fmt", pix_fmt, "-c:v", "ffv1", "in.mkv")
    _ = Path("s.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nWWWWWWWWWWWWWWWW\n")
    burn = ("--burn-subs", "s.srt", *effects)
    _ = converted(capsys, "-i", "in.mkv", *burn, "-o", "o.mkv")
    assert max(composited(ffmpeg, "o.mkv")) > 200
    _ = converted(capsys, "-i", "in.mkv", "--vfx", "camcorder", "-o", "c.mkv")
    assert max(composited(ffmpeg, "c.mkv")) > 200


@pytest.mark.parametrize("effects", [(), ("--vfx", "invert")], ids=["alone", "with an effect"])
@pytest.mark.parametrize("pix_fmt", ["yuva420p", "gbrap16le"])
def test_a_half_clear_box_over_an_alpha(
    capsys: pytest.CaptureFixture[str], effects: tuple[str, ...], pix_fmt: str
) -> None:
    ramp = "color=red:s=640x360:d=0.04,format=gbrap,geq=r=0:g=0:b=0:a='if(lt(X,320),0,if(lt(X,480),100,255))'"
    _ = tool(*GEN, "-f", "lavfi", "-i", ramp, "-pix_fmt", pix_fmt, "-c:v", "ffv1", "in.mkv")
    box = r"{\p1\an7\pos(0,0)\bord0\shad0\1a&H80&}m 0 0 l 640 0 640 360 0 360"
    _ = Path("s.ass").write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n"
        + "[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: S,DejaVu Sans,20\n\n"
        + "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + f"Dialogue: 0,0:00:00.00,0:00:09.00,S,,0,0,0,,{box}\n"
    )
    _ = converted(capsys, "-i", "in.mkv", "--burn-subs", "s.ass", *effects, "-o", "o.mkv")
    assert alphas("o.mkv", "crop=100:360:500:0") == {255}
    for left, held in ((0, 0), (340, 100)):  # what neither covers shows through both
        want = 255 - (255 - held) * 128 / 255
        found = alphas("o.mkv", f"crop=100:300:{left}:20")
        assert max(abs(a - want) for a in found) <= 2, found


@pytest.mark.parametrize("pix_fmt", ["yuv420p", "yuv420p10le", "gray16le", "gbrap16le"])
def test_halation_leaves_black_black(capsys: pytest.CaptureFixture[str], pix_fmt: str) -> None:
    black = ("-f", "lavfi", "-i", "color=black:s=64x64:d=0.04", "-pix_fmt", pix_fmt)
    _ = tool(*GEN, *black, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--vfx", "halation", "-o", "o.mkv")
    assert max(raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "gray", "-")) <= 1


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_an_hdr_whites_blurred_bars_are_as_bright(
    capsys: pytest.CaptureFixture[str], transfer: str
) -> None:
    tagged = f"setparams=color_trc={transfer}:color_primaries=bt2020:colorspace=bt2020nc"
    white = (
        f"color=white:s=192x108:d=0.04,scale=out_color_matrix=bt2020nc,format=yuv420p10,{tagged}"
    )
    _ = tool(*GEN, "-f", "lavfi", "-i", white, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "-w", "100", "-H", "100", "--bblur", "5", "-o", "o.mkv")
    first = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-")[:2]
    assert abs(int.from_bytes(first, "little") - 940) <= 4  # limited range's white, in the bar


@pytest.mark.parametrize(
    ("effect", "pix_fmt"),
    [("invert", "yuva444p10le"), ("blur", "yuva420p"), ("chromatic-aberration", "yuv420p10le")],
)
def test_planes_merged_keep_their_colours_names(
    ffprobe: str, capsys: pytest.CaptureFixture[str], effect: str, pix_fmt: str
) -> None:
    tagged = "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc"
    source = ("-f", "lavfi", "-i", f"testsrc2=s=64x64:d=0.04,format={pix_fmt},{tagged}")
    _ = tool(*GEN, *source, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "--vfx", effect, "-o", "o.mkv")
    assert probe(ffprobe, "o.mkv", "stream=color_transfer,color_primaries") == "smpte2084xbt2020"


@pytest.mark.parametrize("ext", ["avi", "mov", "nut"])
def test_fields_no_stream_names_are_deinterlaced(
    capsys: pytest.CaptureFixture[str], ext: str
) -> None:
    fields = ("-vf", "tinterlace=interleave_top,setfield=tff", "-flags", "+ildct+ilme")
    source = ("-f", "lavfi", "-i", "testsrc2=s=720x576:r=50:d=0.2", *fields)
    _ = tool(
        *GEN,
        *source,
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "ffv1" if ext == "nut" else "dvvideo",
        f"in.{ext}",
    )
    lossless = ("--video-codec", "ffv1")
    said = converted(capsys, "-i", f"in.{ext}", "--vfx", "invert", *lossless, "-o", "o.mkv")
    assert "ffman: interlaced: deinterlaced, a frame a pair of fields\n" in said


@pytest.mark.parametrize("ext", ["webp", "tiff", "png", "jpg"])
@pytest.mark.parametrize("size", [("-w", "40"), ("-w", "41", "-H", "23", "--resize-mode", "cover")])
def test_a_stills_odd_size_is_its_own(
    ffprobe: str, capsys: pytest.CaptureFixture[str], ext: str, size: tuple[str, ...]
) -> None:
    _ = tool(
        *GEN,
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=160x90",
        "-pix_fmt",
        "yuvj420p",
        "-frames:v",
        "1",
        "in.jpg",
    )
    _ = converted(capsys, "-i", "in.jpg", *size, "-o", f"o.{ext}")
    assert probe(ffprobe, f"o.{ext}", "stream=width,height") == f"{size[1]}x23"


@pytest.mark.parametrize("ext", ["avi", "ts", "mkv"])
def test_a_timecode_track_is_no_other_containers(
    ffprobe: str, capsys: pytest.CaptureFixture[str], ext: str
) -> None:
    _ = tool(
        *GEN, *CLIP, "-timecode", "01:00:00:00", "-c:v", "libx264", "-pix_fmt", "yuv420p", "in.mp4"
    )
    _ = converted(capsys, "-i", "in.mp4", "-o", f"o.{ext}")
    kinds = tool(
        ffprobe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", f"o.{ext}"
    )
    assert set(kinds.split()) == {"video"}


@pytest.mark.parametrize(
    "job",
    [
        ("--vfx", "invert"),
        ("--vfx", "blur"),
        ("--vfx", "chromatic-aberration"),
        ("--burn-subs", "s.srt"),
    ],
    ids=["invert", "blur", "planes", "burn"],
)
def test_a_deep_clear_pictures_rows_are_whole(
    capsys: pytest.CaptureFixture[str], job: tuple[str, ...]
) -> None:
    grey = "color=gray:s=640x360:d=0.04,format=gbrap16le,colorchannelmixer=aa=0.5"
    _ = tool(*GEN, "-f", "lavfi", "-i", grey, "-c:v", "ffv1", "in.mkv")
    _ = Path("s.srt").write_text("1\n00:00:05,000 --> 00:00:06,000\nlate\n")
    _ = converted(capsys, "-i", "in.mkv", *job, "-o", "o.mkv")
    planes = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "rgba64le", "-")
    levels = {int.from_bytes(planes[i : i + 2], "little") for i in range(0, len(planes), 8)}
    assert max(levels) - min(levels) <= 0x200, levels  # one grey, no black row


def test_deep_clear_bars_rows_are_whole(capsys: pytest.CaptureFixture[str]) -> None:
    grey = "color=gray:s=320x360:d=0.04,format=gbrap16le"
    _ = tool(*GEN, "-f", "lavfi", "-i", grey, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "-w", "640", "-H", "360", "--bblur", "5", "-o", "o.mkv")
    planes = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "rgba64le", "-")
    levels = {int.from_bytes(planes[i : i + 2], "little") for i in range(0, len(planes), 8)}
    assert max(levels) - min(levels) <= 0x200, levels


@pytest.mark.parametrize(
    ("ranged", "matrix"),
    [("tv", "unknown"), ("tv", "bt709"), ("pc", "bt709"), ("tv", "ycgco"), ("tv", "bt2020c")],
)
@pytest.mark.parametrize("pix_fmt", ["yuva420p", "yuva444p10le", "yuva420p16le", "gbrap12le"])
def test_a_transparent_frame_without_a_caption_is_the_sources(
    ffprobe: str, capsys: pytest.CaptureFixture[str], pix_fmt: str, ranged: str, matrix: str
) -> None:
    named = "" if pix_fmt.startswith("gbr") else f",setparams=colorspace={matrix}"
    shown = f"testsrc2=s=160x90:r=10:d=0.4,format=gbrap16le,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='X*409',format={pix_fmt}{named}"
    kept = ("-color_range", ranged, "-c:v", "ffv1", "in.mkv")
    _ = tool(*GEN, "-f", "lavfi", "-i", shown, *kept)
    _ = Path("s.srt").write_text("1\n00:00:00,000 --> 00:00:00,100\nWWW\n")
    _ = converted(capsys, "-i", "in.mkv", "--burn-subs", "s.srt", "-o", "o.mkv")
    was, now = (
        raw(*GEN, "-i", f, "-pix_fmt", pix_fmt, "-f", "rawvideo", "-") for f in ("in.mkv", "o.mkv")
    )
    size = len(was) // 4
    assert now[size:] == was[size:]
    assert now[:size] != was[:size]
    was, now = (probe(ffprobe, f, "stream=color_range,color_space") for f in ("in.mkv", "o.mkv"))
    assert now == was


@pytest.mark.parametrize("pix_fmt", ["gbrp10le", "gbrp12le", "gbrap10le", "gbrp"])
def test_blurred_bars_are_as_bright_at_every_depth(
    capsys: pytest.CaptureFixture[str], pix_fmt: str
) -> None:
    grey = ("-f", "lavfi", "-i", f"color=gray:s=192x108:d=0.04,format={pix_fmt}")
    _ = tool(*GEN, *grey, "-c:v", "ffv1", "in.mkv")
    _ = converted(capsys, "-i", "in.mkv", "-w", "100", "-H", "100", "--bblur", "3", "-o", "o.mkv")
    bright = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "gbrp", "-")
    assert all(abs(at - 128) <= 1 for at in bright[:10000])  # the green plane, the bars in it


@pytest.mark.parametrize("asked", [("--lossless",), ("--vfx", "invert")], ids=["alone", "effect"])
@pytest.mark.parametrize(
    ("pix_fmt", "codec", "held"),
    [
        ("gbrap10le", "av1", "gbrp10le"),
        ("yuva444p", "vp9", "yuv444p"),
        ("yuva422p10le", "h264", "yuv422p10le"),
        ("yuva420p", "vp9", "yuv420p"),
    ],
)
def test_a_codec_of_no_alpha_keeps_the_colours_whole(
    ffprobe: str,
    capsys: pytest.CaptureFixture[str],
    pix_fmt: str,
    codec: str,
    held: str,
    asked: tuple[str, ...],
) -> None:
    grey = f"color=gray:s=640x72:d=0.04,format={pix_fmt},colorchannelmixer=aa=0.5"
    _ = tool(*GEN, "-f", "lavfi", "-i", grey, "-pix_fmt", pix_fmt, "-c:v", "ffv1", "in.mkv")
    ran = converted(capsys, "-i", "in.mkv", *asked, "--video-codec", codec, "-o", "o.mkv")
    assert probe(ffprobe, "o.mkv", "stream=pix_fmt") == held
    assert ("transparency" in ran) == (pix_fmt != "yuva420p")
    seen = raw(*GEN, "-i", "o.mkv", "-f", "rawvideo", "-pix_fmt", "gray", "-")
    assert max(seen) - min(seen) <= 1  # no row lost


def test_each_pictures_transparency_is_left_out(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    grey = "color=gray:s=640x72:d=0.1:r"
    sources = (
        "-f",
        "lavfi",
        "-i",
        f"{grey}=25",
        "-f",
        "lavfi",
        "-i",
        f"{grey}=30,format=gbrap10le",
    )
    _ = tool(*GEN, *sources, "-map", "0", "-map", "1", "-c:v", "ffv1", "in.mkv")
    for codec in ("vp9", "av1"):
        told = converted(capsys, "-i", "in.mkv", "--video-codec", codec, "-o", "o.mkv", "-y")
        assert f"video track 2's transparency: {codec}" in told
        assert "the picture's transparency" not in told
        assert probe(ffprobe, "o.mkv", "stream=pix_fmt", "v:1") == "gbrp10le"
        second = ("-map", "0:v:1", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        seen = raw(*GEN, "-i", "o.mkv", *second)
        assert max(seen) - min(seen) <= 1  # no row lost


def test_each_pictures_times_and_range_are_its_own(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    grey = "color=gray:s=64x64:d=0.2:r"
    sources = ("-f", "lavfi", "-i", f"{grey}=25", "-f", "lavfi", "-i", f"{grey}=30")
    coded = ("-c:v", "libx264", "-pix_fmt", "yuv420p")
    ranges = ("-color_range:v:0", "pc", "-color_range:v:1", "tv")
    _ = tool(*GEN, *sources, "-map", "0", "-map", "1", *coded, *ranges, "in.mp4")
    _ = converted(capsys, "-i", "in.mp4", "--video-codec", "ffv1", "-o", "o.mkv")
    held = [probe(ffprobe, "o.mkv", "stream=color_range", stream) for stream in ("v:0", "v:1")]
    assert held == ["pc", "tv"]
    _ = converted(capsys, "-i", "in.mp4", "--video-codec", "h264", "-o", "o.mp4")
    was, now = (
        [float(at) for at in probe(ffprobe, f, "packet=pts_time", "v:1").split()]
        for f in ("in.mp4", "o.mp4")
    )
    assert sorted(now) == pytest.approx(sorted(was), abs=1e-5)


def test_what_a_gif_and_a_mosh_leave_of_a_transparency(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    clear = "testsrc2=s=160x90:r=10:d=0.4,format=yuva444p,colorchannelmixer=aa=0.5"
    _ = tool(*GEN, "-f", "lavfi", "-i", clear, "-pix_fmt", "yuva444p", "-c:v", "ffv1", "in.mkv")
    told = converted(capsys, "-i", "in.mkv", "-w", "80", "-o", "o.gif")
    assert "the picture's transparency: a .gif holds a pixel clear or opaque" in told
    mosh = ("--vfx", "datamosh", "--video-codec")
    for codec in ("hevc", "h264"):
        told = converted(capsys, "-i", "in.mkv", *mosh, codec, "-o", "m.mkv", "-y")
        assert told.count("transparency") == 1  # the mosh's
        assert probe(ffprobe, "m.mkv", "stream=pix_fmt") == "yuv444p"


def _reserved(picture: str) -> None:
    """``said.png``: ``picture``, its primaries and transfer called H.273's value 3."""
    whole = Path(picture).read_bytes()
    chunk = b"cICP" + bytes((3, 3, 0, 1))  # after the header, 33 bytes
    said = (4).to_bytes(4) + chunk + zlib.crc32(chunk).to_bytes(4)
    _ = Path("said.png").write_bytes(whole[:33] + said + whole[33:])


@pytest.mark.parametrize("asked", [(), ("-w", "32")])
def test_a_videos_reserved_colour_tag_is_none(
    ffprobe: str, capsys: pytest.CaptureFixture[str], asked: tuple[str, ...]
) -> None:
    """Refused as if the file held no H.264, for the encode tried first kept the tag."""
    _ = tool(*GEN, "-f", "lavfi", "-i", "testsrc2=s=64x48", "-frames:v", "1", "in.png")
    _reserved("in.png")
    _ = tool(*GEN, "-loop", "1", "-i", "said.png", "-t", "0.2", "-c", "copy", "said.mov")
    assert probe(ffprobe, "said.mov", "stream=color_transfer") == "reserved"
    _ = converted(capsys, "-i", "said.mov", *asked, "--video-codec", "h264", "-o", "o.mp4")
    assert probe(ffprobe, "o.mp4", "stream=color_transfer") == "unknown"


@pytest.mark.parametrize("asked", [("-w", "32"), ("--vfx", "blur"), ("--vfx", "invert")])
def test_a_reserved_colour_tag_is_none(
    ffprobe: str, capsys: pytest.CaptureFixture[str], asked: tuple[str, ...]
) -> None:
    """ffmpeg's filters refuse a frame whose transfer, or primaries, are H.273's value 3."""
    _ = tool(*GEN, "-f", "lavfi", "-i", "testsrc2=s=64x48", "-frames:v", "1", "in.png")
    _reserved("in.png")
    assert probe(ffprobe, "said.png", "stream=color_transfer") == "reserved"
    _ = converted(capsys, "-i", "said.png", *asked, "-o", "o.png")
    assert probe(ffprobe, "o.png", "stream=color_transfer") == "unknown"
