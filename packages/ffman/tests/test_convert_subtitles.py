"""Subtitle streams kept (spec 3.12): each copied, converted, or left out -- noted."""

from pathlib import Path
from subprocess import CompletedProcess
from typing import Final
from unittest.mock import Mock, call

import pytest

from ffman.cli import main
from ffman.errors import FfmanError
from ffman.jobs.convert import output, subtitles
from ffman.media.probe import Media, Subtitle
from ffman.media.run import Runner
from ffman.subs.script import converted
from tests.support.media import tool


@pytest.fixture(scope="module")
def two(ffmpeg: str, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """H.264, AAC, an SRT track in English and an ASS track titled Signs, in Matroska."""
    folder = tmp_path_factory.mktemp("subs")
    srt = folder / "s.srt"
    _ = srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nHi\n")
    lavfi = ["-f", "lavfi", "-i", "testsrc=d=1:s=64x48", "-f", "lavfi", "-i", "sine=d=1"]
    maps = ["-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c:v", "libx264", "-c:a", "aac"]
    tags = [
        "-c:s:0",
        "srt",
        "-c:s:1",
        "ass",
        "-metadata:s:s:0",
        "language=eng",
        "-metadata:s:s:1",
        "title=Signs",
    ]
    path = folder / "two.mkv"
    _ = tool(ffmpeg, "-v", "error", *lavfi, "-i", str(srt), "-i", str(srt), *maps, *tags, str(path))
    return path


def codecs(ffprobe: str, path: Path) -> list[str]:
    return tool(
        ffprobe, "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)
    ).split()


@pytest.mark.parametrize(
    ("ext", "job", "streams", "notes"),
    [
        (
            "mp4",
            (),
            ["h264", "aac", "mov_text", "mov_text"],
            ["subrip converted to mov_text", "ass converted to mov_text"],
        ),
        ("mkv", ("-w", "32"), ["h264", "aac", "subrip", "ass"], []),  # held as they are: ASS as ASS
        (
            "webm",
            ("--video-codec", "vp9", "--audio-codec", "opus"),
            ["vp9", "opus", "webvtt", "webvtt"],
            ["subrip converted to webvtt", "ass converted to webvtt"],
        ),
        (
            "avi",
            ("--video-codec", "ffv1"),
            ["ffv1", "aac"],
            [
                "subrip -- a .avi holds it neither as it is nor as text: left out",
                "ass -- a .avi holds it neither as it is nor as text: left out",
            ],
        ),
    ],
)
@pytest.mark.heavy
def test_each_track_as_the_output_holds_it(
    capsys: pytest.CaptureFixture[str],
    two: Path,
    ffprobe: str,
    tmp_path: Path,
    ext: str,
    job: tuple[str, ...],
    streams: list[str],
    notes: list[str],
) -> None:
    out = tmp_path / f"o.{ext}"
    assert main(["convert", "-i", str(two), "-o", str(out), *job]) == 0
    told = [
        line
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("ffman: subtitle track")
    ]
    names = ["subtitle track 1 (eng)", "subtitle track 2 (Signs)"]
    assert told == [f"ffman: {name}: {note}" for name, note in zip(names, notes, strict=False)]
    assert codecs(ffprobe, out) == streams


def test_a_track_left_out_is_named_as_a_reader_knows_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def holds(_runner: Runner, _args: list[str], _ext: str) -> str | None:
        return "held nowhere"  # nothing held: each track noted

    monkeypatch.setattr(output, "holds", holds)
    tracks = (Subtitle("subrip", "eng", "Commentary"), Subtitle(None, None, None))
    media = Media(None, (), tracks, (), None, None)
    with Runner(dry_run=True, cores=1) as runner:
        done = subtitles.kept(runner, media, "in.mkv", "avi")
    why = "a .avi holds it neither as it is nor as text: left out"
    assert done == output.Kept(
        (),
        (
            f"subtitle track 1 (eng, Commentary): subrip -- {why}",
            f"subtitle track 2: unknown -- {why}",
        ),
    )


def test_one_answer_a_codec_and_the_kept_numbered_in_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, str]] = []

    def holds(_runner: Runner, args: list[str], _ext: str) -> str | None:
        index, codec = args[args.index("-map") + 1], args[args.index("-c:s") + 1]
        asked.append((index, codec))
        return (
            None if codec == "mov_text" and index != "0:s:1" else "not held"
        )  # the DVD track: nowhere

    monkeypatch.setattr(output, "holds", holds)
    tracks = (
        Subtitle("subrip", None, None),
        Subtitle("dvd_subtitle", None, None),
        Subtitle("subrip", None, None),
        Subtitle(None, None, None),
    )
    with Runner(dry_run=True, cores=1) as runner:
        done = subtitles.kept(runner, Media(None, (), tracks, (), None, None), "in.mkv", "mp4")
    trials = [index for index, _ in asked]
    assert (
        trials.count("0:s:0"),
        trials.count("0:s:1"),
        trials.count("0:s:2"),
        trials.count("0:s:3"),
    ) == (2, 5, 0, 2)
    maps = [
        "-map",
        "0:s:0",
        "-c:s:0",
        "mov_text",
        "-map",
        "0:s:2",
        "-c:s:1",
        "mov_text",
        "-map",
        "0:s:3",
        "-c:s:2",
        "mov_text",
    ]
    assert done.args == tuple(maps)  # numbered in turn: the one left out leaves no gap


SOURCE: Final = "file:in.mkv"
ARGS: Final = ["-i", SOURCE, "-f", "ffmetadata", "-i", "m", "-map", "0:s:0", "-c:s:0", "mov_text"]
TRACK: Final = b"[Script Info]\n[V4+ Styles]\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,None,,0,0,0,,a {x}b\n"


def extracting(runner: Runner, data: bytes | None, status: int = 0) -> tuple[Runner, Mock]:
    """ffmpeg's copy of a track, stood in for: ``data`` in the file it names last."""

    def ffmpeg(argv: list[str]) -> CompletedProcess[str]:
        if data is not None:
            _ = Path(argv[-1]).write_bytes(data)
        return CompletedProcess(argv, status, "", "")

    capture = Mock(side_effect=ffmpeg)
    return Mock(spec=Runner, workdir=runner.workdir, capture=capture), capture


def test_an_ass_track_converted_is_read_first() -> None:
    tracks = (
        Subtitle("subrip", None, None),
        Subtitle("ass", "por", None, ("default", "forced"), (("FOO", "bar"),)),
        Subtitle("ssa", None, "Signs"),
        Subtitle("ass", None, None),  # left out: not mapped
    )
    args = ["-i", SOURCE, "-map", "0:s:0", "-c:s:0", "mov_text", "-map", "0:s:1", "-c:s:1"]
    args += ["mov_text", "-map", "0:s:2", "-c:s:2", "webvtt", "-y"]
    with Runner(dry_run=True) as runner:
        ffmpeg, capture = extracting(runner, TRACK)
        read = subtitles.read_first(ffmpeg, Media(None, (), tracks, (), None, None), SOURCE, args)
        one, two = runner.workdir / "track1.ass", runner.workdir / "track2.ass"
        inputs = ["-f", "ass", "-i", f"file:{one}", "-f", "ass", "-i", f"file:{two}"]
        first = ["-map", "1:s:0", "-c:s:1", "mov_text", "-metadata:s:s:1", "language=por"]
        first += ["-metadata:s:s:1", "FOO=bar"]
        second = ["-map", "2:s:0", "-c:s:2", "webvtt", "-metadata:s:s:2", "title=Signs"]
        assert read == [
            *("-i", SOURCE, *inputs, "-map", "0:s:0", "-c:s:0", "mov_text"),
            *(*first, "-disposition:s:1", "default+forced"),
            *(*second, "-disposition:s:2", "0", "-y"),
        ]
        copy = ["-map", "0:s:1", "-c", "copy", "-f", "ass", str(one)]
        whole = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", SOURCE, *copy]
        assert call(whole) in capture.mock_calls
        assert one.read_bytes() == converted(TRACK, None, "mov_text", muxed=True).data
        assert two.read_bytes() == converted(TRACK, None, "webvtt", muxed=True).data


def test_a_tracks_texts_past_an_mp4s_most_are_told(capsys: pytest.CaptureFixture[str]) -> None:
    media = Media(None, (), (Subtitle("ass", None, None),), (), None, None)
    crowd = TRACK.replace(b"a {x}b", b"x" * 65535) + TRACK.splitlines(keepends=True)[-1]
    with Runner(dry_run=True) as runner:
        _ = subtitles.read_first(extracting(runner, crowd)[0], media, SOURCE, ARGS)
    said = capsys.readouterr().err
    assert said.startswith("ffman: 1 texts shown with others past that: ")
    assert said.endswith(": the first, a b\n")


def test_a_tracks_tag_too_long_for_a_command_is_told(capsys: pytest.CaptureFixture[str]) -> None:
    """Linux gives an argument 128 KiB: the job failed, "Argument list too long"."""
    tracks = (Subtitle("ass", "eng", "t" * 131072),)
    media = Media(None, (), tracks, (), None, None)
    with Runner(dry_run=True) as runner:
        read = subtitles.read_first(extracting(runner, TRACK)[0], media, SOURCE, ARGS)
    assert "language=eng" in read
    assert not any(arg.startswith("title=") for arg in read)
    why = "the tags title: 128 KiB or longer: left out"
    title = "t" * 57 + "..."
    assert capsys.readouterr().err == f"ffman: subtitle track 1 (eng, {title}): ass: {why}\n"


def test_a_track_not_read_ends_no_reading(capsys: pytest.CaptureFixture[str]) -> None:
    """Its events in the standard order, whatever its header says (``assenc.c``)."""
    custom = TRACK.replace(b"[Events]\n", b"[Events]\nFormat: Layer, Start, End, Text\n")
    ass = Subtitle("ass", None, None)
    media = Media(None, (), (ass, ass, ass), (), None, None)
    args = ["-i", SOURCE, "-map", "0:s:0", "-c:s:0", "copy", "-map", "0:s:1", "-c:s:1", "mov_text"]
    args += ["-map", "0:s:2", "-c:s:2", "mov_text"]
    with Runner(dry_run=True) as runner:
        ffmpeg, capture = extracting(runner, custom)
        capture.side_effect = [CompletedProcess([], 1, "", ""), CompletedProcess([], 0, "", "")]
        _ = (runner.workdir / "track2.ass").write_bytes(custom)
        read = subtitles.read_first(ffmpeg, media, SOURCE, args)
        assert (runner.workdir / "track2.ass").read_text().endswith(",Default,,0,0,0,,a b\n")
    assert "1:s:0" in read
    assert "0:s:1" in read
    assert capsys.readouterr().err == ""


@pytest.fixture(scope="module")
def signed(ffmpeg: str, tmp_path_factory: pytest.TempPathFactory) -> str:
    """A second of picture and an ASS track, in Matroska."""
    folder = tmp_path_factory.mktemp("signed")
    _ = (folder / "t.ass").write_bytes(TRACK)
    lavfi = ("-f", "lavfi", "-i", "color=d=1:s=64x48:r=5", "-i", str(folder / "t.ass"))
    coded = ("-map", "0", "-map", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:s", "copy")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *coded, str(folder / "s.mkv"))
    return str(folder / "s.mkv")


@pytest.mark.parametrize(
    "how", [(), ("-w", "32"), ("--preset", "youtube"), ("--add-subs", "{signed}.srt")]
)
def test_every_flow_reads_a_track_it_converts(
    capsys: pytest.CaptureFixture[str], signed: str, how: tuple[str, ...]
) -> None:
    _ = Path(f"{signed}.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nNew\n")
    out = str(Path(signed).with_suffix(".mp4"))
    argv = ["convert", "-i", signed, *(arg.format(signed=signed) for arg in how), "-o", out]
    assert main([*argv, "--dry-run"]) == 0
    assert "/track0.ass" in capsys.readouterr().out


def test_a_track_of_no_text_is_told(capsys: pytest.CaptureFixture[str]) -> None:
    media = Media(None, (), (Subtitle("ass", "por", None),), (), None, None)
    drawing = TRACK.replace(b"a {x}b", rb"{\p1}m 0 0")
    with Runner(dry_run=True) as runner:
        for data in (TRACK, drawing):
            _ = subtitles.read_first(extracting(runner, data)[0], media, SOURCE, ARGS)
    told = "subtitle track 1 (por): ass of no text (drawings alone, or nothing): kept empty"
    assert capsys.readouterr().err == f"ffman: {told}\n"


@pytest.mark.heavy
def test_a_source_s_ass_beside_one_added_is_as_drawn(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, tmp_path: Path
) -> None:
    track, source, out = tmp_path / "t.ass", tmp_path / "s.mkv", tmp_path / "o.mp4"
    _ = track.write_bytes(TRACK)
    srt = tmp_path / "n.srt"
    _ = srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nNew\n")
    lavfi = ("-f", "lavfi", "-i", "testsrc2=d=3:s=128x96:r=10", "-f", "ass", "-i", str(track))
    coded = ("-map", "0", "-map", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:s", "copy")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *coded, str(source))
    assert main(["convert", "-i", str(source), "--add-subs", str(srt), "-o", str(out)]) == 0
    _ = capsys.readouterr()
    for index, text in enumerate(("a b", "New")):
        one = ("-map", f"0:s:{index}", "-f", "ass", "-")
        assert tool(ffmpeg, "-v", "error", "-i", str(out), *one).splitlines()[-1].endswith(text)


@pytest.mark.parametrize(
    ("data", "status", "codec"),
    [
        (TRACK, 1, "mov_text"),
        (None, 0, "mov_text"),
        (b"[Script Info]\n\xe9", 0, "mov_text"),  # not UTF-8
        (TRACK, 0, "copy"),
        (TRACK, 0, "srt"),
    ],
)
def test_a_track_not_read_is_as_it_was(data: bytes | None, status: int, codec: str) -> None:
    media = Media(None, (), (Subtitle("ass", None, None),), (), None, None)
    args = [*ARGS[:-1], codec]
    with Runner(dry_run=True) as runner:
        ffmpeg, capture = extracting(runner, data, status)
        assert subtitles.read_first(ffmpeg, media, SOURCE, args) == args
        assert capture.call_count == (codec == "mov_text")


@pytest.mark.heavy
@pytest.mark.parametrize("how", [(), ("-w", "64"), ("--preset", "youtube")])
def test_a_source_s_ass_into_an_mp4_is_as_drawn(
    capsys: pytest.CaptureFixture[str],
    ffmpeg: str,
    ffprobe: str,
    tmp_path: Path,
    how: tuple[str, ...],
) -> None:
    track, source, out = tmp_path / "t.ass", tmp_path / "s.mkv", tmp_path / "o.mp4"
    _ = track.write_bytes(TRACK)
    lavfi = ("-f", "lavfi", "-i", "testsrc2=d=3:s=128x96:r=10", "-f", "ass", "-i", str(track))
    named = ("-metadata:s:s:0", "language=por", "-metadata:s:s:0", "title=Signs")
    coded = ("-map", "0", "-map", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:s", "copy")
    marks = ("-disposition:s:0", "forced")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *coded, *named, *marks, str(source))
    assert main(["convert", "-i", str(source), *how, "-o", str(out)]) == 0
    assert "(por, Signs): ass converted to mov_text" in capsys.readouterr().err
    text = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s", "-f", "ass", "-")
    assert text.splitlines()[-1].endswith(",,a b")
    shown = ("-show_entries", "stream=codec_name:stream_tags=language,name", "-of", "csv=p=0")
    assert tool(ffprobe, "-v", "error", "-select_streams", "s", *shown, str(out)) == (
        "mov_text,por,Signs\n"
    )


_REVERSED: Final = "1\n00:00:01,000 --> 00:00:02,000\nok\n\n2\n00:00:05,000 --> 00:00:04,000\nrev\n"


@pytest.mark.ffmpeg
@pytest.mark.parametrize("source", ["srt", "vtt"])
@pytest.mark.parametrize("ext", ["mp4", "webm", "mkv"])
def test_a_cue_ending_before_it_begins_is_left_out_of_a_container(
    capsys: pytest.CaptureFixture[str], ffprobe: str, tmp_path: Path, source: str, ext: str
) -> None:
    """The last cue so, ffmpeg refused the MP4 and wrote a WebM of 1193 hours."""
    text = _REVERSED if source == "srt" else "WEBVTT\n\n" + _REVERSED.replace(",", ".")
    name, out = tmp_path / f"a.{source}", tmp_path / f"o.{ext}"
    _ = name.write_text(text)
    assert main(["convert", "-i", str(name), "-o", str(out)]) == 0
    assert "1 cues left out: ending before they begin, or by 0: the first, rev" in (
        capsys.readouterr().err
    )
    shown = tool(
        ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)
    )
    assert float(shown) == pytest.approx(2, abs=0.1)


def _forwards(tmp_path: Path, name: str, text: str) -> tuple[Path, str]:
    """The input a job is given for ``text``, and what it holds."""
    path = tmp_path / name
    _ = path.write_text(text)
    with Runner(dry_run=False, cores=1) as runner:
        found = Path(subtitles.forwards(str(path), runner))
        return found, found.read_text()


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.srt", "1\n00:00:01,000 --> 00:00:01,000\nof no length\n"),
        ("a.vtt", "no signature: ffmpeg's to read\n"),
        ("a.lrc", "[00:01.00]a\n"),
    ],
)
def test_any_other_input_is_as_it_is(tmp_path: Path, name: str, text: str) -> None:
    assert _forwards(tmp_path, name, text) == (tmp_path / name, text)


@pytest.mark.parametrize("reversed_text", ["<u>c</u>", "a <u>b</u>", "rev"])
def test_a_highlighted_ones_words_stay_cues(tmp_path: Path, reversed_text: str) -> None:
    """The reversed one another's word, or one of theirs: judged by the file's cues."""
    lit = (
        "1\n00:00:01,000 --> 00:00:02,000\n<u>a</u> b\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\na <u>b</u>\n"
    )
    rest = f"\n3\n00:00:03,000 --> 00:00:02,500\n{reversed_text}\n"
    path, text = _forwards(tmp_path, "a.srt", lit + rest)
    assert (path.name, text) == ("forwards.srt", lit)


def test_a_highlighted_webvtts_cues_and_blocks_are_as_they_are(tmp_path: Path) -> None:
    lit = (
        "WEBVTT\n\nSTYLE\n::cue(u) { color: red }\n\n"
        "00:00:01.000 --> 00:00:02.000 align:left\n<u>a</u> b\n\n"
        "00:00:02.000 --> 00:00:03.000\na <u>b</u>\n"
    )
    rest = "\n00:00:05.000 --> 00:00:04.000\nrev\n"
    path, text = _forwards(tmp_path, "a.vtt", lit + rest)
    assert (path.name, text) == ("forwards.vtt", lit)


def test_an_input_of_no_other_cue_is_refused(tmp_path: Path) -> None:
    text = "1\n00:00:05,000 --> 00:00:04,000\nrev\n"
    with pytest.raises(FfmanError, match=r"^no timed text found in: .*a\.srt$") as refused:
        _ = _forwards(tmp_path, "a.srt", text)
    assert refused.value.notes == (
        "1 cues left out: ending before they begin, or by 0: the first, rev",
    )
