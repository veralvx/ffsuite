"""Tags and chapters kept (spec 3.13): the tags an output holds not, told; chapters as Vorbis
comments into Ogg and FLAC, where ffmpeg's muxers write none."""

from fractions import Fraction
from pathlib import Path
from typing import Final
from unittest.mock import Mock

import pytest
from ffmeta.model import Metadata

from ffman.cli import main
from ffman.jobs.convert.output import Trial
from ffman.jobs.convert.tagging import Given, tagging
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
NOTHING: Final = (Metadata(), "ffmetadata")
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
    media = Media(None, None, (), (), None, None)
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
    monkeypatch.setattr("ffman.jobs.convert.tagging.read_input", Mock(return_value=NOTHING))
    # EMPTY: a tag of no text, no loss
    named = {"title": "T", "MOOD": "m", "EMPTY": "", "language": "eng", "ENCODER": "e"}
    named[chapter] = "x" if ext == "flac" else ""
    video = Mock(spec=Video) if picture else None
    tags = tuple(named.items())
    media = Media(video, None, (), (), None, None, tags=tags, tags_on_stream=on_stream)
    runner = Runner(dry_run=True)
    notes = tagging(runner, Given(media, "s.mka"), ["-i", "s"], ext).notes
    assert notes == (f"the tags {missing}: a .{ext} holds them not: left out",)
    trial.assert_called_once_with(runner, ["-i", "s"], ext, read_tags=True, seconds=seconds)


@pytest.mark.parametrize("ext", ["ogg", "oga", "ogv", "spx", "opus"])
def test_an_ogg_holds_any_tag_unasked(monkeypatch: pytest.MonkeyPatch, ext: str) -> None:
    trial = Mock(return_value=Trial(None, frozenset()))
    monkeypatch.setattr("ffman.jobs.convert.output.trial", trial)
    monkeypatch.setattr("ffman.jobs.convert.tagging.read_input", Mock(return_value=NOTHING))
    media = Media(None, None, (), (), None, None, tags=(("MOOD", "m"),))
    assert tagging(Runner(dry_run=True), Given(media, "s.mka"), [], ext).notes == ()
    trial.assert_not_called()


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
