import json
import subprocess
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Literal, final
from unittest.mock import Mock

import pytest
from ffmeta import Chapter, Tag

from ffman.errors import FfmanError
from ffman.media.probe import (
    Audio,
    Media,
    Rational,
    Subtitle,
    Video,
    parse,
    read,
    stream_tags,
    tag_names,
)

FIXTURES = Path(__file__).parent / "fixtures" / "probe"


def media(name: str) -> Media:
    return parse((FIXTURES / f"{name}.json").read_text())


def video(name: str) -> Video:
    found = media(name).video
    assert found is not None
    return found


def audio(name: str) -> Audio:
    found = media(name).audio
    assert found is not None
    return found


# What each file was made with (record.sh), not what the parser returns.
def test_plain_file() -> None:
    v, a = video("h264_aac.mp4"), audio("h264_aac.mp4")
    assert (v.codec, v.width, v.height, v.rotation, v.sar, v.pix_fmt) == (
        "h264",
        640,
        360,
        None,
        Rational(1, 1),
        "yuv420p",
    )
    rate = Rational(25, 1)
    assert (v.avg_frame_rate, v.r_frame_rate, v.field_order) == (rate, rate, "progressive")
    assert (a.codec, a.profile, a.channels, a.sample_rate) == ("aac", "LC", 2, 48000)
    assert media("h264_aac.mp4").creation_time == "2019-06-01T12:34:56.000000Z"
    # the format's "1.000000": bash's pq .format.duration
    assert media("h264_aac.mp4").duration == 1
    assert media("image.png").duration is None


def test_rotation_is_the_display_matrix_as_text() -> None:
    v = video("rotated.mp4")
    assert (v.width, v.height, v.rotation) == (640, 360, "90")  # stored size; geometry turns it


def test_anamorphic_sar_and_ntsc_rate() -> None:
    v = video("anamorphic.mkv")
    assert (v.width, v.height, v.sar, v.r_frame_rate) == (
        720,
        480,
        Rational(32, 27),
        Rational(30000, 1001),
    )


def test_cover_art_is_no_picture() -> None:
    m = media("cover_art.m4a")
    assert m.video is None
    assert m.audio is not None


def test_subtitle_tracks_are_read_attachments_counted() -> None:
    m = media("subs_attach.mkv")
    assert len(m.attachments) == 1  # recorded
    assert m.subtitles == (Subtitle("subrip", "por", None),)
    assert (media("h264_aac.mp4").subtitles, media("h264_aac.mp4").attachments) == ((), ())


def test_hdr_tags() -> None:
    v = video("hdr10.mkv")
    assert (v.pix_fmt, v.color_primaries, v.color_transfer, v.color_space, v.color_range) == (
        "yuv420p10le",
        "bt2020",
        "smpte2084",
        "bt2020nc",
        "tv",
    )


def test_interlaced_and_images() -> None:
    assert video("interlaced.mp4").field_order == "tt"
    assert (video("image.png").codec, video("anim.gif").codec) == ("png", "gif")
    assert media("image.png").audio is None


def stream(**fields: object) -> dict[str, object]:
    return {"codec_type": "video", "width": 4, "height": 2, **fields}


def probed(*streams: dict[str, object], fmt: object = None) -> Media:
    root: dict[str, object] = {"streams": list(streams)}
    if fmt is not None:
        root["format"] = fmt
    return parse(json.dumps(root))


# The edges no recorded file has, each as bash's jq read it.
@pytest.mark.parametrize(
    ("fields", "rotation"),
    [
        ({"side_data_list": [{"rotation": -90}]}, "-90"),
        (
            {"side_data_list": [{"rotation": 0}]},
            "0",
        ),  # 0 is a value (jq's // takes only null, false)
        ({"side_data_list": [{"x": 1}, {"rotation": 270}]}, "270"),  # the first number
        (
            {"side_data_list": [{"rotation": "90"}], "tags": {"rotate": "180"}},
            "180",
        ),  # not a number: the tag
        (
            {"side_data_list": [{"rotation": 90}], "tags": {"rotate": "180"}},
            "90",
        ),  # the matrix first
        ({"tags": {"rotate": "90"}}, "90"),
        ({"side_data_list": [{"rotation": True}]}, None),  # jq's numbers: no booleans
        ({}, None),
    ],
)
def test_rotation_as_bash(fields: dict[str, object], rotation: str | None) -> None:
    v = probed(stream(**fields)).video
    assert v is not None
    assert v.rotation == rotation


@pytest.mark.parametrize(
    ("disposition", "picture"),
    [
        (None, True),
        ({"attached_pic": 0}, True),
        ({"attached_pic": False}, True),
        ({"attached_pic": 1}, False),
        ({"attached_pic": True}, False),
    ],
)
def test_attached_pictures_are_skipped(disposition: object, picture: bool) -> None:
    first = stream(width=1) if disposition is None else stream(width=1, disposition=disposition)
    v = probed(first, stream(width=2)).video
    assert v is not None
    assert (v.width == 1) is picture


def test_absent_null_empty_and_mistyped_fields_are_none() -> None:
    v = probed(stream(width=None, height="360", pix_fmt="", codec_name=5, channels=True)).video
    assert v is not None
    assert (v.width, v.height, v.pix_fmt, v.codec) == (None, None, None, None)


def test_a_file_without_streams() -> None:
    m = probed(fmt={"tags": {"creation_time": ""}})
    assert (m.video, m.audio, m.subtitles, m.attachments) == (None, None, (), ())
    assert (m.duration, m.creation_time) == (None, None)
    assert parse("[]") == Media(None, (), (), (), None, None)


@final
class FakeRunner:
    """probe.Capturing: what the command would print, and its status."""

    def __init__(self, stdout: str, status: int = 0) -> None:
        self.stdout = stdout
        self.status = status
        self.argv: list[str] = []

    def capture(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.argv = list(argv)
        return subprocess.CompletedProcess(argv, self.status, self.stdout, "")


def test_read_runs_bashs_ffprobe_command(tmp_path: Path) -> None:
    source = tmp_path / "a:b.mp4"
    _ = source.write_bytes(b"x")
    runner = FakeRunner((FIXTURES / "h264_aac.mp4.json").read_text())
    assert read(str(source), runner).video is not None
    assert runner.argv == [
        "ffprobe", "-v", "error", "-show_streams", "-show_stream_groups", "-show_format", "-show_chapters",
        "-of", "json", "--", f"file:{source}",
    ]  # fmt: skip


def test_a_photos_orientation_is_its_first_frames(tmp_path: Path) -> None:
    source = tmp_path / "p.jpg"
    _ = source.write_bytes(b"x")

    def turned(frame: str, **fields: object) -> tuple[str | None, list[str]]:
        answers, asked = [json.dumps({"streams": [stream(**fields)]}), frame], list[list[str]]()

        def capture(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
            asked.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, answers.pop(0), "")

        found = read(str(source), Mock(capture=capture)).video
        assert found is not None
        return found.rotation, [arg for argv in asked[1:] for arg in argv]

    asked = "interlaced_frame,top_field_first,color_transfer,color_primaries"
    right = '{"frames": [{"side_data_list": [{}, {"rotation": -90}]}]}'
    assert turned(right, codec_name="mjpeg") == (
        "-90",
        [
            *("ffprobe", "-v", "error", "-select_streams", "V:0", "-read_intervals", "%+#1"),
            "-show_entries",
            f"frame={asked}:frame_side_data=rotation",
            *("-of", "json", "--", f"file:{source}"),
        ],
    )
    for none in ("", "{}", '{"frames": []}', '{"frames": [{"side_data_list": [{"x": 1}]}]}'):
        assert turned(none, codec_name="png")[0] is None
    assert turned(right, codec_name="h264") == (None, [])  # a video's is its stream's
    told = turned(right, codec_name="png", side_data_list=[{"rotation": 180}])
    assert told == ("180", [])


@pytest.mark.parametrize(
    ("codec", "order", "frame", "found"),
    [
        ("dvvideo", None, {"interlaced_frame": 1, "top_field_first": 0}, "bb"),
        ("mpeg4", "unknown", {"interlaced_frame": 1, "top_field_first": 1}, "tt"),
        ("dnxhd", None, {"interlaced_frame": 0, "top_field_first": 0}, None),
        ("mjpeg", "unknown", {}, "unknown"),
        ("mpeg4", "progressive", {"interlaced_frame": 1}, "progressive"),  # its stream's word
        ("vp9", None, {"interlaced_frame": 1}, None),  # never of fields: not asked
    ],
)
def test_the_fields_a_stream_does_not_name_are_its_first_frames(
    tmp_path: Path, codec: str, order: str | None, frame: dict[str, int], found: str | None
) -> None:
    source = tmp_path / "v.avi"
    _ = source.write_bytes(b"x")
    named = {"codec_name": codec} | ({} if order is None else {"field_order": order})
    answers = [json.dumps({"streams": [stream(**named)]}), json.dumps({"frames": [frame]})]

    def capture(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, answers.pop(0), "")

    picture = read(str(source), Mock(capture=capture)).video
    assert picture is not None
    assert picture.field_order == found


@pytest.mark.parametrize(
    ("brand", "told", "frame", "found"),
    [
        ("avif", "unknown", ("iec61966-2-1", "bt709"), ("iec61966-2-1", "bt709")),
        ("heic", None, ("smpte2084", None), ("smpte2084", "unknown")),
        ("hevc", None, ("iec61966-2-1", None), ("iec61966-2-1", "unknown")),
        ("avis", "reserved", (None, None), ("reserved", "unknown")),
        ("avif", "bt709", ("smpte2084", "bt2020"), ("bt709", "unknown")),  # its stream's word
        ("isom", "unknown", ("smpte2084", "bt2020"), ("unknown", "unknown")),  # a video
    ],
)
def test_the_colours_an_avifs_stream_does_not_name_are_its_frames(
    tmp_path: Path,
    brand: str,
    told: str | None,
    frame: tuple[str | None, str | None],
    found: tuple[str, str],
) -> None:
    source = tmp_path / "i.avif"
    _ = source.write_bytes(b"x")
    names = ("color_transfer", "color_primaries")
    held = {"codec_name": "av1", "color_primaries": "unknown"} | (
        {"color_transfer": told} if told else {}
    )
    shape = {"tags": {"major_brand": brand}}
    seen = {name: value for name, value in zip(names, frame, strict=True) if value}
    answers = [
        json.dumps({"streams": [stream(**held)], "format": shape}),
        json.dumps({"frames": [seen]}),
    ]

    def capture(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, 0, answers.pop(0), "")

    picture = read(str(source), Mock(capture=capture)).video
    assert picture is not None
    assert (picture.color_transfer, picture.color_primaries) == found
    assert picture.heif == (brand != "isom")


def test_a_pictures_tags_and_marks() -> None:
    held = stream(
        tags={"language": "jpn", "ENCODER": "x", "DURATION": "1", "BPS": "9", "rotate": "0"},
        disposition={"default": 0, "forced": 1, "attached_pic": 0},
    )
    v = probed(held).video
    assert v is not None
    assert (v.tags, v.marks) == ((("language", "jpn"),), ("forced",))
    plain = probed(stream()).video
    assert plain is not None
    assert (plain.tags, plain.marks) == ((), ())


def test_each_sound_at_its_index() -> None:
    sound = {"codec_type": "audio"}
    m = probed(stream(index=0), {**sound, "index": 1, "channels": 6}, {**sound, "index": 3})
    assert [(a.index, a.channels) for a in m.sounds] == [(1, 6), (3, None)]
    assert m.audio == m.sounds[0]


def _chapter(start: object, end: object, base: str = "1/1000", **tags: str) -> dict[str, object]:
    return {"time_base": base, "start": start, "end": end, "tags": tags}


def test_chapters_exact_counted_from_the_files_start() -> None:
    held = [
        _chapter(0, 400, title="over before it"),
        _chapter(0, 500, title="over at it"),
        _chapter(499, 1500, title="begun before it", X="y"),
        _chapter(33075, 66151, "1/44100", title="exact"),
        _chapter(3, 7, "2/1"),
    ]
    text = json.dumps({"chapters": held, "format": {"start_time": "0.500000"}})
    assert parse(text).chapters == (
        Chapter(Fraction(0), Fraction(0), (Tag("title", "over at it"),)),
        Chapter(Fraction(0), Fraction(1), (Tag("title", "begun before it"), Tag("X", "y"))),
        Chapter(Fraction(1, 4), Fraction(66151 - 22050, 44100), (Tag("title", "exact"),)),
        Chapter(Fraction(6), Fraction(14)),  # half a second: under half of its 2 s
    )
    unmoved = parse(json.dumps({"chapters": [_chapter(500, 400)]})).chapters
    assert unmoved == (Chapter(Fraction(1, 2), Fraction(1, 2)),)  # no start time: 0


@pytest.mark.parametrize(
    "held",
    [
        _chapter("0", 1),
        _chapter(0, None),
        _chapter(0, 1, "0/1"),
        _chapter(0, 1, "1/0"),
        _chapter(0, 1, "x"),
        "not an object",
    ],
)
def test_a_chapter_of_no_time_is_none(held: object) -> None:
    text = json.dumps({"chapters": [held, _chapter(0, 1)]})
    assert parse(text).chapters == (Chapter(Fraction(0), Fraction(1, 1000)),)


def test_read_refuses_as_bash(tmp_path: Path) -> None:
    with pytest.raises(FfmanError, match=r"^no such file: /nonexistent\.mp4$"):
        _ = read("/nonexistent.mp4", FakeRunner(""))
    source = tmp_path / "junk.mp4"
    _ = source.write_bytes(b"x")
    for runner in (FakeRunner("", status=1), FakeRunner("not json")):
        with pytest.raises(FfmanError) as error:
            _ = read(str(source), runner)
        assert str(error.value) == f"ffprobe cannot read: {source}"


@pytest.mark.parametrize(
    ("text", "sep", "parsed"),
    [
        ("30000/1001", "/", Rational(30000, 1001)),
        ("32:27", ":", Rational(32, 27)),
        ("0/0", "/", Rational(0, 0)),  # unknown: kept, not None
        ("50/-1", "/", Rational(50, -1)),  # %d prints a sign
        ("01/25", "/", None),  # %d prints no leading zero
        ("-0/1", "/", None),  # nor -0
        ("1:1", "/", None),  # the other separator
        ("25", "/", None),
        ("N/A", "/", None),
        ("", "/", None),
        (None, "/", None),
    ],
)
def test_a_ratio_is_ffprobes_text_exactly(
    text: str | None, sep: Literal["/", ":"], parsed: Rational | None
) -> None:
    """%d{sep}%d (avtext_print_rational, n8.1.2): its language, and nothing else."""
    assert Rational.parse(text, sep) == parsed


def test_a_ratios_text_is_as_printed() -> None:
    assert (Rational(2, 50).text(), Rational(0, 0).text()) == ("2/50", "0/0")  # not reduced


@pytest.mark.parametrize(
    ("duration", "seconds"),
    [
        ("1.000000", Fraction(1)),  # ffprobe's %f
        ("0.040000", Fraction(1, 25)),
        ("-0.500000", Fraction(-1, 2)),
        ("16", Fraction(16)),  # any decimal, as awk read it
        ("1e3", None),
        ("N/A", None),
        (".5", None),
    ],
)
def test_a_duration_is_any_decimal_exactly(duration: str, seconds: Fraction | None) -> None:
    assert parse(json.dumps({"format": {"duration": duration}})).duration == seconds


@pytest.mark.parametrize(
    ("rate", "hz"), [("48000", 48000), ("0", 0), ("048000", None), ("-1", None), ("4.8e4", None)]
)
def test_a_sample_rate_is_ffprobes_unsigned_integer(rate: str, hz: int | None) -> None:
    stream = {"codec_type": "audio", "sample_rate": rate}
    audio = parse(json.dumps({"streams": [stream]})).audio
    assert audio is not None
    assert audio.sample_rate == hz


def test_a_frame_time_from_the_rate_its_frames_come_at() -> None:
    """The average rate; ffprobe's 0/0 for it, the base rate; neither known, none."""
    v = video("h264_aac.mp4")
    ntsc = replace(v, avg_frame_rate=Rational(30000, 1001))
    assert ntsc.frame_time() == Fraction(1001, 30000)  # exactly: 33.3667 ms
    unset = replace(v, avg_frame_rate=Rational(0, 0), r_frame_rate=Rational(25, 1))
    assert (unset.frame_rate(), unset.frame_time()) == (Rational(25, 1), Fraction(1, 25))
    assert replace(v, avg_frame_rate=None, r_frame_rate=None).frame_time() is None
    assert (
        replace(v, avg_frame_rate=Rational(0, 0), r_frame_rate=Rational(0, 0)).frame_time() is None
    )


def test_covers_are_read_apart_from_the_pictures() -> None:
    m = media("cover_art.m4a")
    assert (len(m.covers), m.pictures) == (1, ())  # recorded: a cover, no other picture


def test_format_tag_names_are_lower_cased_none_where_not_ffprobes_shape() -> None:
    assert tag_names('{"format": {"tags": {"TITLE": "x", "Artist": "y"}}}') == {"title", "artist"}
    assert tag_names('{"format": {}}') == frozenset()  # tagless
    assert tag_names("{}") == frozenset()
    for text in ("", "no JSON", "[]"):
        assert tag_names(text) is None
    assert tag_names('{"format": null}') is None
    assert tag_names('{"format": {"tags": ["title"]}}') is None


@pytest.mark.parametrize(
    ("rate", "seconds"),
    [
        (Rational(1, 1), Fraction(1)),
        (Rational(2, 3), Fraction(3, 2)),
        (Rational(0, 1), None),
        (Rational(1, 0), None),
        (Rational(-1, 1), None),
        (Rational(1, -1), None),
    ],
)
def test_a_frame_time_needs_a_positive_rate(rate: Rational, seconds: Fraction | None) -> None:
    v = replace(video("h264_aac.mp4"), avg_frame_rate=rate, r_frame_rate=rate)
    assert v.frame_time() == seconds


def test_a_subtitles_other_tags_are_kept() -> None:
    tags = {"LANGUAGE": "por", "title": "T", "FOO": "bar"}
    track = stream(codec_type="subtitle", codec_name="ass", tags=tags)
    assert probed(track).subtitles == (Subtitle("ass", "por", "T", (), (("FOO", "bar"),)),)


def test_a_subtitles_marks_are_its_dispositions_set() -> None:
    marks = {"default": 1, "forced": 0, "comment": 1}
    track = stream(codec_type="subtitle", codec_name="ass", disposition=marks)
    assert probed(track).subtitles == (Subtitle("ass", None, None, ("default", "comment")),)


def test_an_oggs_tags_are_its_first_streams_covers_apart() -> None:
    cover = stream(disposition={"attached_pic": 1}, tags={"comment": "Cover (front)"})
    sound = stream(codec_type="audio", tags={"title": "T", "creation_time": "2020"})
    other = stream(codec_type="audio", tags={"title": "U"})
    ogg = probed(cover, sound, other, fmt={"format_name": "ogg"})
    assert (ogg.tags, ogg.tags_on_stream) == ((("title", "T"), ("creation_time", "2020")), True)
    assert ogg.creation_time == "2020"
    flac = probed(sound, fmt={"format_name": "flac", "tags": {"title": "F"}})
    assert (flac.tags, flac.tags_on_stream) == ((("title", "F"),), False)
    assert probed(cover, fmt={"format_name": "ogg"}).tags == ()


def test_an_oggs_tags_are_every_streams_the_first_of_a_name() -> None:
    skeleton = stream(codec_type="data")  # an Ogg Skeleton's: no tags, first in its file
    picture = stream(codec_type="video", tags={"encoder": "x", "title": "Seen"})
    one = stream(codec_type="audio", tags={"Title": "One", "DURATION": "00:00:03.008000000"})
    two = stream(codec_type="audio", tags={"TITLE": "Two", "album": "A", "DURATION": "3 s"})
    ogg = probed(skeleton, picture, one, two, fmt={"format_name": "ogg"})
    assert ogg.tags == (("Title", "One"), ("album", "A"), ("DURATION", "3 s"), ("encoder", "x"))


def test_each_streams_tags_in_a_trial() -> None:
    text = '{"streams": [{"tags": {"Title": "T", "MOOD": "m"}}, {}], "format": {}}'
    assert stream_tags(text) == (frozenset({("title", "T"), ("mood", "m")}), frozenset())
    assert stream_tags("{}") == ()
