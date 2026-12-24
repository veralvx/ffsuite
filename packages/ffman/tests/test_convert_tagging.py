"""Tags and chapters kept (spec 3.13): the tags an output holds not, told; chapters as Vorbis
comments into Ogg and FLAC, where ffmpeg's muxers write none."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from subprocess import CompletedProcess
from typing import Final, cast
from unittest.mock import ANY, Mock, call

import pytest
from ffmeta import vorbis
from ffmeta.convert import convert as between
from ffmeta.model import Chapter, Metadata, Tag

from ffman.cli import main
from ffman.jobs.convert import output
from ffman.jobs.convert.output import Trial
from ffman.jobs.convert.tagging import Given, Tagging, tagging
from ffman.media import flac
from ffman.media.probe import Media, Video, read
from ffman.media.run import Runner
from tests.support.media import metadata_seen, tool

SOURCE = (
    ";FFMETADATA1\ntitle=Song\nMOOD=calm\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1700\ntitle=One\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=1700\nEND=2500\ntitle=Two\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=2500\nEND=3000\ntitle=Three\n"
)
type Streams = tuple[frozenset[tuple[str, str]], ...]
BARE: Final = frozenset[tuple[str, str]]()  # a stream of no tags
CHAPTERS = [(Fraction(0), "One"), (Fraction(17, 10), "Two"), (Fraction(5, 2), "Three")]


@pytest.fixture(scope="module")
def sound(ffmpeg: str, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Three seconds of FLAC in Matroska: a title, a custom tag, three chapters (1.7 s: Opus' fault)."""
    folder = tmp_path_factory.mktemp("tagged")
    tags = folder / "m.ffmeta"
    _ = tags.write_text(SOURCE)
    path = folder / "src.mka"
    _ = tool(
        ffmpeg,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=d=3",
        "-i",
        str(tags),
        "-map",
        "0",
        "-map_metadata",
        "1",
        "-map_chapters",
        "1",
        "-c:a",
        "flac",
        str(path),
    )
    return path


def convert(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, list[str]]:
    status = main(["convert", *argv])
    return status, [
        line for line in capsys.readouterr().err.splitlines() if line.startswith("ffman: ")
    ]


@pytest.mark.parametrize(
    ("ext", "codec", "notes"),
    [
        ("mp4", "aac", ["ffman: the tags MOOD: a .mp4 holds them not: left out"]),  # iTunes atoms
        ("mkv", "flac", []),  # any key: unread, held
    ],
)
@pytest.mark.heavy
def test_a_tag_the_output_holds_not_is_noted(
    capsys: pytest.CaptureFixture[str],
    sound: Path,
    ffprobe: str,
    tmp_path: Path,
    ext: str,
    codec: str,
    notes: list[str],
) -> None:
    out = tmp_path / f"o.{ext}"
    assert convert(capsys, "-i", str(sound), "-o", str(out), "--audio-codec", codec) == (0, notes)
    tags, _, chapters = metadata_seen(ffprobe, str(out))
    assert tags.get("title") == "Song"
    assert [(start, chapter.get("title")) for start, _, chapter in chapters] == CHAPTERS


@pytest.mark.parametrize(("ext", "codec"), [("opus", "opus"), ("ogg", "vorbis"), ("flac", "flac")])
@pytest.mark.heavy
def test_chapters_into_ogg_and_flac_as_comments(
    capsys: pytest.CaptureFixture[str],
    sound: Path,
    ffprobe: str,
    tmp_path: Path,
    ext: str,
    codec: str,
) -> None:
    out = tmp_path / f"o.{ext}"
    assert convert(capsys, "-i", str(sound), "-o", str(out), "--audio-codec", codec) == (
        0,
        [],
    )  # ends implied
    _, _, chapters = metadata_seen(ffprobe, str(out))
    assert [
        (start, chapter.get("title")) for start, _, chapter in chapters
    ] == CHAPTERS  # none late, none lost


@pytest.mark.heavy
def test_flacs_comments_in_order(
    capsys: pytest.CaptureFixture[str], sound: Path, metaflac: str, tmp_path: Path
) -> None:
    out = tmp_path / "o.flac"
    assert convert(capsys, "-i", str(sound), "-o", str(out))[0] == 0
    names = [
        line.split("=", 1)[0]
        for line in tool(metaflac, "--export-tags-to=-", str(out)).splitlines()
    ]
    chapters = [
        "CHAPTER000",
        "CHAPTER000NAME",
        "CHAPTER001",
        "CHAPTER001NAME",
        "CHAPTER002",
        "CHAPTER002NAME",
    ]
    assert names == ["title", "MOOD", *chapters, "encoder"]  # encoder= first: no title moved


@pytest.mark.heavy
def test_an_end_that_says_more_is_noted(
    capsys: pytest.CaptureFixture[str], sound: Path, tmp_path: Path
) -> None:
    gap = tmp_path / "gap.ffmeta"
    _ = gap.write_text(
        ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=1000\ntitle=A\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=2000\nEND=3000\ntitle=B\n"
    )
    status, notes = convert(
        capsys,
        "-i",
        str(sound),
        "-o",
        str(tmp_path / "o.opus"),
        "--audio-codec",
        "opus",
        "--metadata",
        str(gap),
    )
    assert (status, notes) == (
        0,
        [
            "ffman: chapter ends: Vorbis comments hold none (a chapter ends where the next begins): left out"
        ],
    )


@pytest.mark.parametrize(
    ("ext", "held", "missing"),
    [
        # as ffprobe 9 reads each back (measured): Vorbis' names by ffmpeg's generic keys
        ("flac", {"disc_subtitle", "album_artist", "comment", "été"}, ""),
        ("flac", {"disc_subtitle", "comment", "été"}, "ALBUMARTIST"),
        ("flac", {"disc_subtitle", "comment", "album_artist"}, "ÉTÉ"),
        # iTunes' atoms, each its own: a comment held is no description
        ("mp4", {"comment"}, "DISCSUBTITLE, ALBUMARTIST, DESCRIPTION, ÉTÉ"),
        ("mkv", None, ""),
    ],
)
def test_a_tag_is_missing_unless_read_back_by_its_name_or_ffmpegs_for_it(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ext: str,
    held: set[str] | None,
    missing: str,
) -> None:
    given = tmp_path / "m.ffmeta"
    text = ";FFMETADATA1\nDISCSUBTITLE=a\nALBUMARTIST=b\nDESCRIPTION=c\nÉTÉ=d\nEncoder=e\n"
    _ = given.write_text(text, encoding="utf-8")
    tags = None if held is None else frozenset(held)

    trial = Mock(return_value=Trial(None, tags))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    media = Media(None, (), (), (), None, None)
    notes = tagging(Runner(dry_run=True), Given(media, "s.mka", given), [], ext).notes
    line = f"the tags {missing}: a .{ext} holds them not: left out"
    assert notes == ((line,) if missing else ())


@pytest.mark.parametrize(
    ("ext", "picture", "on_stream", "seconds", "missing"),
    [
        ("m4a", False, True, "1", "MOOD"),  # an Ogg's language: its stream's still
        ("mp4", False, False, "1", "MOOD, language"),
        ("mp4", True, False, "0", "MOOD, language"),  # a picture's trial reads back whole
        ("flac", False, False, "0", "MOOD, language"),  # CHAPTER001: held, read as a chapter
    ],
)
def test_the_medias_tags_asked_of_a_trial(
    monkeypatch: pytest.MonkeyPatch,
    ext: str,
    picture: bool,
    on_stream: bool,
    seconds: str,
    missing: str,
) -> None:
    chapter = "CHAPTER001" if ext == "flac" else "EMPTY"
    trial = Mock(return_value=Trial(None, frozenset({"title"})))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    # EMPTY: a tag of no text, no loss
    named = {"title": "T", "MOOD": "m", "EMPTY": "", "language": "eng", "ENCODER": "e"}
    named[chapter] = "x" if ext == "flac" else ""
    video = Mock(spec=Video) if picture else None
    tags = tuple(named.items())
    media = Media(video, (), (), (), None, None, tags=tags, tags_on_stream=on_stream)
    runner = Runner(dry_run=True)
    notes = tagging(runner, Given(media, "s.mka"), ["-i", "s"], ext).notes
    assert notes == (f"the tags {missing}: a .{ext} holds them not: left out",)
    names = ("title", "MOOD")
    raised = [arg for name in names for arg in ("-metadata", f"{name}={named[name]}")]
    held = ["-i", "s", *raised] if on_stream else ["-i", "s"]
    trial.assert_called_once_with(runner, held, ext, read_tags=True, seconds=seconds)


@pytest.mark.parametrize(
    ("ext", "streams", "noted", "seconds"),
    [
        ("m4a", (frozenset({("language", "deu")}),), False, "1"),
        ("mov", (frozenset({("handler_name", "x")}), BARE), True, "1"),  # not QuickTime's
        ("mp4", (), False, "1"),  # none read: no loss known
        ("mka", (frozenset({("language", "deu")}),), False, "0"),
    ],
)
def test_an_oggs_language_is_its_streams(
    monkeypatch: pytest.MonkeyPatch, ext: str, streams: Streams, noted: bool, seconds: str
) -> None:
    trial = Mock(return_value=Trial(None, frozenset(), streams))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    tags = (("Language", "deu"),)
    media = Media(Mock(spec=Video), (), (), (), None, None, tags, tags_on_stream=True)
    told = tagging(Runner(dry_run=True), Given(media, "s.opus"), [], ext)
    line = f"the tags Language: a .{ext} holds them not: left out"
    assert told == Tagging((), (line,) if noted else ())
    trial.assert_called_once_with(ANY, [], ext, read_tags=True, seconds=seconds)


def test_a_lost_language_adds_to_the_tags_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    trial = Mock(return_value=Trial(None, frozenset(), (BARE,)))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    tags = (("MOOD", "m"), ("language", "deu"))
    media = Media(None, (), (), (), None, None, tags, tags_on_stream=True)
    told = tagging(Runner(dry_run=True), Given(media, "s.opus"), [], "mov")
    assert told.notes == ("the tags MOOD, language: a .mov holds them not: left out",)


def test_a_tag_past_an_argument_is_not_given(monkeypatch: pytest.MonkeyPatch) -> None:
    # Linux takes an argument of 131072 bytes, its NUL among them: "l=" and 131069 more are the most
    longest, past = ("l", "é" * 65534 + "x"), ("p", "é" * 65535)
    trial = Mock(return_value=Trial(None, frozenset({"l", "t"})))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    media = Media(None, (), (), (), None, None, (longest, past, ("t", "a=b")), tags_on_stream=True)
    told = tagging(Runner(dry_run=True), Given(media, "s.opus"), [], "m4a")
    assert told.args == ("-metadata", "=".join(longest), "-metadata", "t=a=b")
    assert told.notes == ("the tags p: a .m4a holds them not: left out",)


def test_a_chapter_past_an_argument_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ffman.jobs.convert.output.trial", Mock(return_value=Trial(None)))
    chapters = (Chapter(Fraction(0), None, (Tag("title", "x" * 131072),)),)
    media = Media(None, (), (), (), None, None, chapters=chapters)
    told = tagging(Runner(dry_run=True), Given(media, "s.opus"), [], "ogg")
    assert told.args[-2:] == ("-metadata", "CHAPTER000=00:00:00.000")
    assert told.notes == ("the tags CHAPTER000NAME: 128 KiB or longer: left out",)


def test_a_chapter_of_an_argument_s_bytes_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """The longest tag given is a byte under them, its NUL among them; each past it is named."""
    monkeypatch.setattr("ffman.jobs.convert.output.trial", Mock(return_value=Trial(None)))
    at, under = 131072 - len("CHAPTER000NAME="), 131071 - len("CHAPTER000NAME=")
    chapters = tuple(
        Chapter(Fraction(k), None, (Tag("title", "x" * size),))
        for k, size in enumerate((at, under, at))
    )
    media = Media(None, (), (), (), None, None, chapters=chapters)
    told = tagging(Runner(dry_run=True), Given(media, "s.opus"), [], "ogg")
    assert told.args[-2:] == ("-metadata", "CHAPTER002=00:00:02.000")
    assert f"CHAPTER001NAME={'x' * under}" in told.args
    left = "the tags CHAPTER000NAME, CHAPTER002NAME: 128 KiB or longer: left out"
    assert told.notes == (left,)


def test_a_flac_s_chapters_are_its_comments_whatever_its_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    held = Mock(return_value=(("CHAPTER000", "00:00:01.000"), ("CHAPTER000NAME", "One")))
    monkeypatch.setattr(flac, "comments", held)
    monkeypatch.setattr("ffman.jobs.convert.output.trial", Mock(return_value=Trial(None)))
    source = str(tmp_path / "misnamed.oga")
    told = tagging(
        Runner(dry_run=True), Given(Media(None, (), (), (), None, None), source), [], "ogg"
    )
    held.assert_called_once_with(source)
    assert told.args[-4:] == (
        "-metadata",
        "CHAPTER000=00:00:01.000",
        "-metadata",
        "CHAPTER000NAME=One",
    )


OGGS: Final = ("ogg", "oga", "ogv", "spx", "opus")


def ogg(
    monkeypatch: pytest.MonkeyPatch, given: Given, *trials: Streams, ext: str = "ogg"
) -> tuple[Tagging, Mock]:
    """An Ogg's tagging, its trials' streams ``trials``."""
    trial = Mock(side_effect=[Trial(None, frozenset(), streams) for streams in trials])
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    return tagging(Runner(dry_run=True), given, ["-i", "s"], ext), trial


@pytest.mark.parametrize("ext", OGGS)
def test_an_oggs_lone_stream_takes_the_medias_tags(
    monkeypatch: pytest.MonkeyPatch, ext: str
) -> None:
    tags = (("title", "Song"), ("ALBUMARTIST", "A"), ("EMPTY", ""), ("encoder", "e"))
    media = Media(None, (), (), (), None, None, tags)
    own = frozenset({("title", "Stereo"), ("album_artist", "A")})
    fixed = frozenset({("title", "Song"), ("album_artist", "A")})
    told, trial = ogg(monkeypatch, Given(media, "s.mka"), (own,), (fixed,), ext=ext)
    given = ("-metadata:s", "title=Song")
    assert told == Tagging(given, ())
    asked = [call(ANY, ["-i", "s", *a], ext, read_tags=True, seconds="1") for a in ((), given)]
    assert trial.mock_calls == asked


@pytest.mark.parametrize(
    ("streams", "notes"),
    [
        ((frozenset({("title", "One")}), frozenset({("title", "Two")})), True),
        ((frozenset({("title", "One")}), frozenset({("title", "Song")})), False),
        ((), False),  # none read: no loss known
    ],
)
def test_an_ogg_of_streams_keeps_their_own(
    monkeypatch: pytest.MonkeyPatch, streams: Streams, notes: bool
) -> None:
    media = Media(None, (), (), (), None, None, (("title", "Song"),))
    told, _ = ogg(monkeypatch, Given(media, "s.mka"), streams)
    line = "the tags title: the .ogg's streams have their own: left out"
    assert told == Tagging((), (line,) if notes else ())


def test_a_tags_name_is_matched_by_its_lower_case(monkeypatch: pytest.MonkeyPatch) -> None:
    media = Media(None, (), (), (), None, None, (("ß", "1"), ("SS", "2")))  # one, upper-cased
    told, trial = ogg(monkeypatch, Given(media, "s.mka"), (BARE,), (BARE,))
    assert told.notes == ("the tags ß, SS: the .ogg's streams have their own: left out",)
    runner = cast("Runner", trial.mock_calls[1].args[0])
    assert isinstance(runner, Runner)


@pytest.mark.parametrize(
    ("status", "text", "read_back"),
    [
        (0, '{"format": {}, "streams": [{"tags": {"A": "b"}}]}', (frozenset({("a", "b")}),)),
        (1, '{"format": {}, "streams": [{"tags": {"A": "b"}}]}', ()),
        (0, "none", ()),
    ],
)
def test_a_trial_not_read_has_no_streams(status: int, text: str, read_back: Streams) -> None:
    done = [CompletedProcess([], 0, "", ""), CompletedProcess([], status, text, "")]
    runner = Mock(spec=Runner, capture=Mock(side_effect=done))
    names = frozenset[str]() if read_back else None
    assert output.trial(runner, [], "ogg", read_tags=True) == Trial(None, names, read_back)


@pytest.mark.parametrize(
    ("comment", "streams", "lost"),
    [
        ("c", (frozenset({("comment", "c;d;1")}),), ""),  # joined, in ffmpeg's order
        ("c", (frozenset({("comment", "c")}), frozenset({("comment", "d;1")})), ""),
        ("c", (frozenset({("comment", "c")}), frozenset({("comment", "x")})), "description"),
        ("c", (frozenset({("comment", "x;c")}), BARE), "description, COMMENT"),
    ],
)
def test_the_values_of_one_name_are_read_joined(
    monkeypatch: pytest.MonkeyPatch, comment: str, streams: Streams, lost: str
) -> None:
    tags = (("description", "d;1"), ("COMMENT", comment))
    media = Media(None, (), (), (), None, None, tags)
    told, _ = ogg(monkeypatch, Given(media, "s.mka"), streams, streams)
    line = f"the tags {lost}: the .ogg's streams have their own: left out"
    assert told.notes == ((line,) if lost else ())


@pytest.mark.parametrize(
    ("own", "given"), [("language", ()), ("mood", ("-metadata:s", "LANGUAGE=eng"))]
)
def test_a_streams_language_is_the_true_one(
    monkeypatch: pytest.MonkeyPatch, own: str, given: tuple[str, ...]
) -> None:
    media = Media(None, (), (), (), None, None, (("LANGUAGE", "eng"),))
    told, _ = ogg(
        monkeypatch,
        Given(media, "s.mka"),
        (frozenset({(own, "por")}),),
        (frozenset({("language", "eng")}),),
    )
    assert told == Tagging(given, ())


def test_a_file_replaces_an_oggs_tags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    given = tmp_path / "m.ffmeta"
    _ = given.write_text(";FFMETADATA1\ntitle=New\nMOOD=m\nCHAPTER009URL=u\n")
    tags = (("title", "Old"), ("artist", "A"), ("Language", "eng"), ("ENCODER", "e"))
    media = Media(None, (), (), (), None, None, tags, tags_on_stream=True)
    lost = (frozenset({("title", "New")}),)
    told, trial = ogg(monkeypatch, Given(media, "s.ogg", given), lost)
    cleared = ("-metadata:s", "title=", "-metadata:s", "artist=")
    args = (*cleared, "-metadata:s", "title=New", "-metadata:s", "MOOD=m")
    assert told == Tagging(args, ("the tags MOOD: the .ogg's streams have their own: left out",))
    trial.assert_called_once()
    # another's stream keeps its own but for the file's
    other = replace(media, tags_on_stream=False)
    told, _ = ogg(monkeypatch, Given(other, "s.mka", given), ())
    assert told.args == args[4:]


@pytest.mark.parametrize("ext", ["flac", "ogg"])
def test_a_tag_of_a_chapters_name_gives_way_noted(
    monkeypatch: pytest.MonkeyPatch, ext: str
) -> None:
    chapters = (
        Chapter(Fraction(0), None, (Tag("title", "One"),)),
        Chapter(Fraction(1), None, (Tag("title", "Two"),)),
    )
    trial = Mock(return_value=Trial(None, frozenset({"title"}), (frozenset({("title", "T")}),)))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    pairs, _ = vorbis.comments(between(Metadata(chapters=chapters), "ffmetadata", "vorbis").meta)
    (first, at), (name, _title), (second, _at), *_ = pairs
    mine = ((name.lower(), "Mine"), (second, "Mine"))
    tags = (("title", "T"), (first, at), *mine, ("CHAPTER077URL", "u"))
    media = Media(None, (), (), (), None, None, tags, chapters=chapters)
    told = tagging(Runner(dry_run=True), Given(media, "s.mka"), [], ext)
    why = f"the tags {name.lower()}, {second}: the chapters are written by these names: left out"
    cleared = [
        arg
        for flag in ("-metadata", "-metadata:s")
        for tag in (first, name.lower(), second)
        for arg in (flag, f"{tag}=")
    ]
    written = [arg for tag in pairs for arg in ("-metadata", "=".join(tag))]
    assert told.args == ("-map_chapters", "-1", "-metadata", "encoder=", *cleared, *written)
    assert told.notes == (why,)


@pytest.mark.heavy
@pytest.mark.parametrize("applied", [False, True])
def test_an_oggs_tags_read_back(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, tmp_path: Path, applied: bool
) -> None:
    source, out, meta = tmp_path / "s.mka", tmp_path / "o.opus", tmp_path / "m.ffmeta"
    lavfi = ("-f", "lavfi", "-i", "sine=d=1", "-c:a", "libopus")
    named = ("-metadata", "title=Song", "-metadata", "MOOD=m", "-metadata:s:a", "title=Stereo")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *named, str(source))
    assert convert(capsys, "-i", str(source), "-o", str(out)) == (0, [])
    held = dict(read(str(out), Runner(dry_run=True)).tags)
    assert (held["title"], held["MOOD"]) == ("Song", "m")
    if applied:  # an Ogg's own tags replaced, whole
        _ = meta.write_text(";FFMETADATA1\ntitle=New\n")
        again = tmp_path / "again.ogg"
        asked = ("-i", str(out), "--metadata", str(meta), "-o", str(again))
        assert convert(capsys, *asked) == (0, [])
        held = dict(read(str(again), Runner(dry_run=True)).tags)
        assert (held["title"], "MOOD" in held) == ("New", False)


@pytest.mark.heavy
def test_an_oggs_untagged_stream_stays_so(
    capsys: pytest.CaptureFixture[str], ffmpeg: str, ffprobe: str, tmp_path: Path
) -> None:
    source, out = tmp_path / "s.ogg", tmp_path / "o.oga"
    lavfi = ("-f", "lavfi", "-i", "sine=d=1", "-map", "0", "-map", "0", "-c:a", "libopus")
    named = ("-metadata:s:0", "language=eng", "-metadata:s:0", "title=English")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *named, str(source))
    assert convert(capsys, "-i", str(source), "-o", str(out)) == (0, [])
    shown = ("-show_entries", "stream_tags=language,title", "-of", "csv=p=0")
    assert tool(ffprobe, "-v", "error", *shown, str(out)).split() == ["eng,English"]


@pytest.mark.heavy
@pytest.mark.parametrize("codec", ["libopus", "libvorbis"])
@pytest.mark.parametrize(
    ("ext", "to", "notes"),
    [
        ("flac", "flac", []),
        ("m4a", "aac", ["ffman: the tags MOOD: a .m4a holds them not: left out"]),
        ("mka", "copy", []),
    ],
)
def test_an_oggs_tags_kept(
    capsys: pytest.CaptureFixture[str],
    ffmpeg: str,
    tmp_path: Path,
    codec: str,
    ext: str,
    to: str,
    notes: list[str],
) -> None:
    source, out = tmp_path / "s.ogg", tmp_path / f"o.{ext}"
    tags = ("-metadata", "title=T", "-metadata", "MOOD=m", "-metadata", "DISCSUBTITLE=D")
    lavfi = ("-f", "lavfi", "-i", "sine=d=1")
    _ = tool(ffmpeg, "-v", "error", *lavfi, *tags, "-c:a", codec, str(source))
    assert convert(capsys, "-i", str(source), "--audio-codec", to, "-o", str(out)) == (0, notes)
    held = {name.lower(): value for name, value in read(str(out), Runner(dry_run=True)).tags}
    asked = {"title": "T", "disc_subtitle": "D"} | ({} if ext == "m4a" else {"mood": "m"})
    assert asked.items() <= held.items()
    assert main(["meta", "-i", str(source), "-o", "-"]) == 0
    assert {"title=T", "MOOD=m"} <= set(capsys.readouterr().out.splitlines())


@pytest.mark.heavy
def test_a_flac_holds_what_vorbis_renames_unnoted(
    capsys: pytest.CaptureFixture[str], sound: Path, ffmpeg: str, tmp_path: Path
) -> None:
    source, out = tmp_path / "s.mka", tmp_path / "o.flac"
    tags = ("-metadata", "DISCSUBTITLE=v", "-metadata", "ALBUMARTIST=w")
    _ = tool(ffmpeg, "-v", "error", "-i", str(sound), "-c", "copy", *tags, str(source))
    assert convert(capsys, "-i", str(source), "-o", str(out)) == (0, [])
    assert {"DISCSUBTITLE=v", "ALBUMARTIST=w"} <= {
        f"{name}={value}" for name, value in flac.comments(str(out)) or ()
    }


@pytest.mark.heavy
def test_no_chapters_no_comments(
    capsys: pytest.CaptureFixture[str], cd_flac: Path, ffprobe: str, tmp_path: Path
) -> None:
    out = tmp_path / "o.ogg"
    assert convert(capsys, "-i", str(cd_flac), "-o", str(out), "--audio-codec", "vorbis") == (0, [])
    assert metadata_seen(ffprobe, str(out))[2] == []


@pytest.mark.heavy
def test_add_subs_notes_a_tag_too(
    capsys: pytest.CaptureFixture[str], sound: Path, tmp_path: Path
) -> None:
    srt = tmp_path / "s.srt"
    _ = srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nHi\n")
    status, notes = convert(
        capsys, "-i", str(sound), "-o", str(tmp_path / "o.mp4"), "--add-subs", str(srt)
    )
    assert (status, "ffman: the tags MOOD: a .mp4 holds them not: left out" in notes) == (0, True)


@pytest.mark.heavy
def test_copied_ogg_keeps_its_chapters_unremarked(
    capsys: pytest.CaptureFixture[str], sound: Path, ffprobe: str, tmp_path: Path
) -> None:
    ogg = tmp_path / "s.ogg"
    assert convert(capsys, "-i", str(sound), "-o", str(ogg), "--audio-codec", "vorbis")[0] == 0
    copied = tmp_path / "s.oga"  # another extension, nothing asked: copied
    assert convert(capsys, "-i", str(ogg), "-o", str(copied)) == (
        0,
        [],
    )  # its last end the duration's, rounded
    assert [
        (start, chapter.get("title"))
        for start, _, chapter in metadata_seen(ffprobe, str(copied))[2]
    ] == CHAPTERS


@pytest.mark.heavy
def test_a_title_arrives_as_it_is(
    capsys: pytest.CaptureFixture[str], sound: Path, metaflac: str, tmp_path: Path
) -> None:
    titles = [
        "a=b; café",
        "a\\b",
        "line\none",
    ]  # -metadata takes values raw: no form's escape in them
    chapters = "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={n * 1000}\nEND={n * 1000 + 1000}\ntitle={t.replace(chr(92), chr(92) * 2).replace(chr(10), chr(92) + chr(10))}\n"
        for n, t in enumerate(titles)
    )
    given = tmp_path / "m.ffmeta"
    _ = given.write_text(";FFMETADATA1\n" + chapters, encoding="utf-8")
    out = tmp_path / "o.flac"
    assert convert(capsys, "-i", str(sound), "-o", str(out), "--metadata", str(given))[0] == 0
    raw = tool(metaflac, "--export-tags-to=-", str(out))
    assert all(f"NAME={title}\n" in raw for title in titles)


@pytest.mark.heavy
def test_malformed_chapter_comments_read_as_ffmpeg_reads_them(
    capsys: pytest.CaptureFixture[str], cd_flac: Path, metaflac: str, tmp_path: Path
) -> None:
    bad = tmp_path / "bad.flac"
    _ = bad.write_bytes(cd_flac.read_bytes())
    _ = tool(metaflac, "--set-tag=CHAPTER000=notatime", str(bad))
    status, notes = convert(
        capsys, "-i", str(bad), "-o", str(tmp_path / "o.ogg"), "--audio-codec", "vorbis"
    )
    why = f"{bad}:1: a chapter's time is HH:MM:SS.mmm: notatime"
    assert (status, notes) == (
        0,
        [f"ffman: the source's chapter comments: {why}: read as ffmpeg reads them"],
    )


@pytest.mark.heavy
def test_a_title_survives_a_chain_of_conversions(
    capsys: pytest.CaptureFixture[str], sound: Path, tmp_path: Path
) -> None:
    given = tmp_path / "m.ffmeta"
    _ = given.write_text(
        ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=line\\\none \\\\ two\n",
        encoding="utf-8",
    )
    first, second = tmp_path / "one.flac", tmp_path / "two.flac"
    assert convert(capsys, "-i", str(sound), "-o", str(first), "--metadata", str(given))[0] == 0
    assert convert(capsys, "-i", str(first), "-o", str(second), "--audio-codec", "flac")[0] == 0
    titles = [
        [value for name, value in flac.comments(str(path)) or () if name.endswith("NAME")]
        for path in (first, second)
    ]
    assert titles == [
        ["line\none \\ two"],
        ["line\none \\ two"],
    ]  # a line break and a backslash, each hop
