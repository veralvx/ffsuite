"""Data streams, second pictures and stills: carried where held, else told (spec 3.11)."""

import json
from fractions import Fraction
from pathlib import Path
from typing import cast

import pytest
from ffmeta.model import Chapter

from ffman.jobs.convert import output
from ffman.media.probe import Data, Media, parse
from ffman.media.run import Runner
from tests.support.media import ff, tool

GEN = ("ffmpeg", "-v", "error", "-y")
CLIP = ("-f", "lavfi", "-i", "testsrc2=s=160x90:r=25:d=0.4")
X264 = ("-c:v", "libx264", "-pix_fmt", "yuv420p")
TIMECODE = "01:00:00:00"
CHAPTER = ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=400\ntitle=one\n"


def media(*data: Data, others: int = 0, chapters: bool = False) -> Media:
    held = parse('{"streams": [{"codec_type": "video"}]}').video
    assert held is not None
    marks = (Chapter(Fraction(0), None),) if chapters else ()
    more = (held,) * others
    return Media(held, (), (), (), None, None, others=more, chapters=marks, data=data)


TMCD, GPMD = Data("unknown", "tmcd"), Data("bin_data", "gpmd")
CHAPTERS, KLV = Data("bin_data", "text"), Data("klv", "KLVA")


def test_what_a_probe_says_of_data() -> None:
    told = (
        '{"streams": [{"codec_type": "video", "codec_name": "h264"}, {"codec_type": "data",'
        ' "codec_name": "klv", "codec_tag_string": "KLVA"}, {"codec_type": "data"}]}'
    )
    assert parse(told).data == (KLV, Data(None, None))


def held(
    monkeypatch: pytest.MonkeyPatch, given: Media, *refused: str, ext: str = "mp4"
) -> output.Kept:
    """``output.data`` of an ffmpeg refusing the streams at ``refused``."""

    flags = ("-movflags", "+faststart") if ext == "mp4" else ()

    def holds(_runner: Runner, args: list[str], asked: str) -> str | None:
        assert asked == ext
        assert args[:2] == ["-i", "file:a.mp4"]
        assert (args[2], *args[4:]) == ("-map", "-c:d", "copy", *flags)
        return "no" if args[3].removeprefix("0:d:") in refused else None

    monkeypatch.setattr(output, "holds", holds)
    with Runner(dry_run=True, cores=1) as runner:
        return output.data(runner, given, "file:a.mp4", ext)


def test_each_data_stream_as_the_output_holds_it(monkeypatch: pytest.MonkeyPatch) -> None:
    assert held(monkeypatch, media()) == output.Kept()
    both = ("-map", "0:d:0", "-map", "0:d:1", "-c:d", "copy")
    assert held(monkeypatch, media(KLV, GPMD)) == output.Kept(both)
    told = ("data track 1 (klv): a .mp4 holds it not: left out",)
    second = ("-map", "0:d:1", "-c:d", "copy")
    assert held(monkeypatch, media(KLV, GPMD), "0") == output.Kept(second, told)
    named = ("data track 1 (gpmd): a .mp4 holds it not: left out",)
    assert held(monkeypatch, media(GPMD), "0") == output.Kept((), named)
    bare = ("data track 1 (unknown): a .mp4 holds it not: left out",)
    assert held(monkeypatch, media(Data(None, None)), "0") == output.Kept((), bare)
    private = Data("bin_data", "[6][0][0][0]")  # a TS's: movenc would name it gpmd
    left = ("data track 1 ([6][0][0][0]): a .mp4 holds it not: left out",)
    assert held(monkeypatch, media(private)) == output.Kept((), left)
    # and one of an MP4's kind: AVI and TS would hold it as nothing named
    for ext in ("avi", "ts", "m2ts", "mkv"):
        gone = (f"data track 1 (gpmd): a .{ext} holds it not: left out",)
        assert held(monkeypatch, media(GPMD), ext=ext) == output.Kept((), gone)
        assert held(monkeypatch, media(TMCD), ext=ext) == output.Kept()
    one = output.Kept(("-map", "0:d:0", "-c:d", "copy"))
    assert held(monkeypatch, media(private), ext="ts") == held(monkeypatch, media(TMCD)) == one
    assert held(monkeypatch, media(KLV), ext="ts") == one
    assert held(monkeypatch, media(private), ext="avi").args == ()
    unnamed = ("data track 1 (unknown): a .mp4 holds it not: left out",)  # a kind of no name
    assert held(monkeypatch, media(Data(None, None))) == output.Kept((), unnamed)
    after = ("-map", "0:d:1", "-c:d", "copy")
    assert held(monkeypatch, media(CHAPTERS, KLV, chapters=True)) == output.Kept(after)
    # what the muxer writes anew: a timecode from its tag, chapters' text -- but text of none
    assert held(monkeypatch, media(TMCD), "0") == output.Kept()
    assert held(monkeypatch, media(CHAPTERS, chapters=True)) == output.Kept()
    copied = output.Kept(("-map", "0:d:0", "-c:d", "copy"))
    assert held(monkeypatch, media(CHAPTERS)) == copied


def test_what_a_render_leaves_out() -> None:
    assert output.unrendered(media(TMCD)) == ()
    assert output.unrendered(media(CHAPTERS, TMCD, chapters=True)) == ()
    data = "not carried by a render: left out"
    assert output.unrendered(media(CHAPTERS, others=1)) == (
        "the second video track: one picture is rendered: left out",
        f"data track 1 (text): {data}",
    )
    assert output.unrendered(media(TMCD, KLV, others=2)) == (
        "the 2 video tracks after the first: one picture is rendered: left out",
        f"data track 2 (klv): {data}",
    )


@pytest.fixture
def place(ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An MP4 of a timecode and a chapter, and a cue, in an empty folder."""
    assert ffmpeg
    monkeypatch.chdir(tmp_path)
    _ = Path("m.txt").write_text(CHAPTER)
    _ = Path("s.srt").write_text("1\n00:00:00,000 --> 00:00:00,300\nhi\n")
    _ = tool(*GEN, *CLIP, "-timecode", TIMECODE, *X264, "t.mp4")
    marked = ("-i", "m.txt", "-map", "0:v", "-map_metadata", "1", "-c", "copy")
    _ = tool(*GEN, "-i", "t.mp4", *marked, "in.mp4")


def tags(ffprobe: str, path: str) -> list[str]:
    shown = tool(ffprobe, "-v", "error", "-show_streams", "-of", "json", path)
    streams = cast("dict[str, list[dict[str, str]]]", json.loads(shown))["streams"]
    return [stream["codec_tag_string"] for stream in streams]


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("place")
def test_an_mp4_of_a_timecode_and_chapters(
    ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its muxer copies neither track, and writes both anew: every such job was refused."""
    assert tags(ffprobe, "in.mp4") == ["avc1", "text", "tmcd"]
    asked = ("-i", "in.mp4", "--metadata", "m.txt")
    assert ff(capsys, *asked, "-o", "o.mp4") == (0, "")
    assert tags(ffprobe, "o.mp4") == ["avc1", "text", "tmcd"]
    assert ff(capsys, "-i", "in.mp4", "--add-subs", "s.srt", "-o", "a.mp4") == (0, "")
    assert tags(ffprobe, "a.mp4") == ["avc1", "tx3g", "text", "tmcd"]
    code = ("-show_entries", "stream_tags=timecode", "-select_streams", "v", "-of", "csv=p=0")
    for made in ("o.mp4", "a.mp4"):
        assert set(tool(ffprobe, "-v", "error", *code, made).split()) == {TIMECODE}


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("place")
def test_a_second_picture_is_told(capsys: pytest.CaptureFixture[str]) -> None:
    _ = tool(*GEN, *CLIP, "-map", "0", "-map", "0", *X264, "two.mkv")
    status, err = ff(capsys, "-i", "two.mkv", "-w", "80", "-o", "o.mkv")
    said = "ffman: the second video track: one picture is rendered: left out\n"
    assert (status, err) == (0, said)


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("place")
def test_a_still_is_no_remux(capsys: pytest.CaptureFixture[str]) -> None:
    _ = tool(*GEN, *CLIP, "-frames:v", "1", "i.png")
    status, err = ff(capsys, "-i", "i.png", "-o", "o.mp4")
    said = "an image cannot be resized into a video (.mp4)"
    assert (status, err) == (1, f"ffman: error: {said}\n")  # a one-frame "video" was made
    status, err = ff(capsys, "-i", "i.png", "-o", "o.jpg")
    said = "convert: a .jpg is a picture made anew: give a size (-w, -H, -a) or an effect"
    assert (status, err) == (1, f"ffman: error: {said}\n")


@pytest.mark.ffmpeg
@pytest.mark.usefixtures("place")
def test_no_sound_asked_is_no_codec_unheld(capsys: pytest.CaptureFixture[str]) -> None:
    _ = tool(*GEN, "-f", "lavfi", "-i", "sine=d=0.4", "-c:a", "flac", "s.mka")
    status, err = ff(capsys, "-i", "s.mka", "--audio-codec", "none", "-o", "o.mka")
    assert status == 1
    assert err.startswith("ffman: error: a .mka holds not these streams together: ")
    assert "none" not in err
