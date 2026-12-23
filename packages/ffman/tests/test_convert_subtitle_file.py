"""``convert`` with a subtitle file into another (spec 3.16): the forms, the output, refusals."""

import json
import re
from pathlib import Path
from typing import Final

import pytest
import subverter

from ffman.cli import main
from ffman.options import CONVERT, format_help
from tests.support.media import ff

SRT: Final = "1\n00:00:01,000 --> 00:00:02,500\n<i>Tea</i> & cake\n"
VTT: Final = "WEBVTT\n\n00:00:01.000 --> 00:00:02.500\n<i>Tea</i> &amp; cake\n"
WHISPERX: Final = json.dumps(
    {
        "segments": [
            {
                "start": 1.0,
                "end": 2.0,
                "text": " Hi you",
                "words": [
                    {"word": "Hi", "start": 1.0, "end": 1.4, "score": 0.9},
                    {"word": "you", "start": 1.5, "end": 2.0, "score": 0.9},
                ],
            }
        ],
        "language": "en",
    }
)


@pytest.fixture(autouse=True)
def _no_tools(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """In the folder of its files, no tool on ``PATH``: the job needs none."""
    monkeypatch.setenv("PATH", str(tmp_path / "none"))
    monkeypatch.chdir(tmp_path)


def write(name: str, text: str) -> None:
    _ = Path(name).write_text(text, encoding="utf-8")


def read(name: str) -> str:
    return Path(name).read_text(encoding="utf-8")


def test_a_subrip_into_webvtt_its_text_whole(capsys: pytest.CaptureFixture[str]) -> None:
    """ffmpeg's own conversion left the ``&`` as it was."""
    write("a.srt", SRT)
    status = ff(capsys, "-i", "a.srt", "-o", "sub/a.vtt")
    assert status == (0, "")
    assert read("sub/a.vtt") == VTT


@pytest.mark.parametrize("ext", ["vtt", "ass", "lrc", "csv", "tsv", "json"])
def test_each_format_is_written_and_read_back(capsys: pytest.CaptureFixture[str], ext: str) -> None:
    write("a.srt", SRT)
    assert ff(capsys, "-i", "a.srt", "-o", f"a.{ext}")[0] == 0
    assert ff(capsys, "-i", f"a.{ext}", "-o", "b.txt")[0] == 0
    assert read("b.txt") == "Tea & cake\n"
    assert ff(capsys, "-i", f"a.{ext}", "-o", "b.srt")[0] == 0
    assert read("b.srt").splitlines()[1] == "00:00:01,000 --> 00:00:02,500"


def test_the_path_is_printed_the_notes_apart(capsys: pytest.CaptureFixture[str]) -> None:
    write("a.srt", SRT)
    assert main(["convert", "-i", "a.srt", "-o", "a.csv"]) == 0
    out, err = capsys.readouterr()
    assert out == "a.csv\n"
    assert err == (
        "ffman: 1 texts' bold, colours, fonts or the like left out, CSV holding none: "
        "the first, Tea & cake\n"
    )


def test_the_readers_notes_come_before_the_writers(capsys: pytest.CaptureFixture[str]) -> None:
    _ = Path("a.srt").write_bytes(SRT.replace("cake", "c\0ke").encode())
    status, err = ff(capsys, "-i", "a.srt", "-o", "a.txt")
    assert status == 0
    first, *rest = err.splitlines()
    assert "NUL" in first
    assert rest[-1] == "ffman: times left out, plain text holding none"


@pytest.mark.parametrize(
    ("args", "segments", "words", "err"),
    [
        ((), False, False, "ffman: 2 word timings left out: written by chunk\n"),
        (("-p", "whisper-cli"), False, False, "ffman: 2 word timings left out: written by chunk\n"),
        (("--subs-by", "word"), False, True, ""),
        (("-p", "whisperx"), True, True, ""),
        (("-p", "WhisperX", "--subs-by", "word"), True, True, ""),
        (
            ("-p", "whisperx", "--subs-by", "chunk"),
            True,
            False,
            "ffman: 2 word timings left out: written by chunk\n",
        ),
    ],
)
def test_a_json_is_the_form_its_preset_names(
    capsys: pytest.CaptureFixture[str],
    args: tuple[str, ...],
    segments: bool,
    words: bool,
    err: str,
) -> None:
    write("a.json", WHISPERX)
    assert ff(capsys, "-i", "a.json", "-o", "b.json", *args) == (0, err)
    text = read("b.json")
    assert ('"segments"' in text, '"transcription"' in text) == (segments, not segments)
    assert subverter.read("json", text.encode(), "b.json").has_words is words


def test_by_word_and_by_chunk(capsys: pytest.CaptureFixture[str]) -> None:
    write("a.lrc", "[00:01.00]<00:01.00>Hi <00:01.50>you<00:02.00>\n[00:02.00]\n")
    assert ff(capsys, "-i", "a.lrc", "-o", "w.lrc")[0] == 0  # its own marks, as they were
    assert "<00:01.50>" in read("w.lrc")
    assert ff(capsys, "-i", "a.lrc", "-o", "c.lrc", "--subs-by", "chunk") == (
        0,
        "ffman: 2 word timings left out: written by chunk\n",
    )
    assert "<" not in read("c.lrc")
    assert ff(capsys, "-i", "a.lrc", "-o", "w.tsv", "--subs-by", "word")[0] == 0
    assert read("w.tsv") == "start\tend\ttext\n1000\t1500\tHi\n1500\t2000\tyou\n"


def test_the_default_output_rewrites_it_and_in_place_replaces_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    write("a.srt", SRT.replace("1\n", "7\n", 1))
    assert ff(capsys, "-i", "a.srt") == (0, "")
    assert read("a.ffman.srt") == SRT
    assert ff(capsys, "-i", "a.srt") == (
        1,
        "ffman: error: output exists: a.ffman.srt (use --overwrite to replace it)\n",
    )
    write("a.ffman.srt", "old")
    assert ff(capsys, "-i", "a.srt", "-y") == (0, "")
    assert read("a.ffman.srt") == SRT
    assert ff(capsys, "-i", "a.srt", "--in-place") == (0, "")
    assert read("a.srt") == SRT


def test_in_place_through_a_link_keeps_the_format_named(capsys: pytest.CaptureFixture[str]) -> None:
    """Its target's name says no other: a .txt would have lost the times."""
    write("real.txt", SRT)
    Path("a.srt").symlink_to("real.txt")
    assert ff(capsys, "-i", "a.srt", "--in-place") == (0, "")
    assert (Path("a.srt").is_symlink(), read("real.txt")) == (True, SRT)


def test_dry_run_notes_and_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    write("a.srt", "1\n00:00:01,000 --> 00:00:02,000\nTea\n")
    assert ff(capsys, "-i", "a.srt", "-o", "a.txt", "--dry-run") == (
        0,
        "ffman: times left out, plain text holding none\n",
    )
    assert [p.name for p in Path().iterdir()] == ["a.srt"]


@pytest.mark.parametrize("out", ["o.srt", "o.vtt", "o.ass", "o.csv", "o.json", "o.txt"])
def test_a_file_of_no_cue_is_refused(capsys: pytest.CaptureFixture[str], out: str) -> None:
    write("a.vtt", "WEBVTT\n\nNOTE nothing said\n")
    status, err = ff(capsys, "-i", "a.vtt", "-o", out)
    assert (status, err.splitlines()[-1]) == (1, "ffman: error: no timed text found in: a.vtt")
    assert not Path(out).exists()


def test_a_file_whose_every_cue_is_left_out_is_refused_after_saying_why(
    capsys: pytest.CaptureFixture[str],
) -> None:
    write("a.json", '{"segments": [{"text": "Hi"}]}')
    assert ff(capsys, "-i", "a.json", "-o", "a.vtt") == (
        1,
        "ffman: 1 cues left out: no time read for their start or end: the first, Hi\n"
        + "ffman: error: no timed text found in: a.json\n",
    )
    assert ff(capsys, "-i", "a.json", "-o", "a.txt")[0] == 0  # its words need no time
    assert read("a.txt") == "Hi\n"


@pytest.mark.parametrize(
    "args",
    [
        ("-o", "b.json", "-p", "whisperx", "--subs-by", "chunk"),
        ("-o", "b.ass", "--subs-by", "word"),
    ],
)
def test_no_cue_is_told_by_the_same_choice(
    capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    """A head by word is not one by chunk: WhisperX's ``word_segments``, an ASS's grey."""
    write(
        "a.json", '{"segments": [{"text": "Hi", "words": [{"word": "Hi", "start": 1, "end": 2}]}]}'
    )
    status, err = ff(capsys, "-i", "a.json", *args)
    assert (status, err.splitlines()[-1]) == (1, "ffman: error: no timed text found in: a.json")


@pytest.mark.parametrize(
    ("args", "said"),
    [
        ((), "no timed text found in: a.lrc"),
        (("--subs-by", "word"), "no word timings to write as WebVTT by word: .lrc times none"),
    ],
)
def test_a_refusal_is_told_after_what_the_reader_dropped(
    capsys: pytest.CaptureFixture[str], args: tuple[str, ...], said: str
) -> None:
    write("a.lrc", "[00:01,00]<00:01.00>a <00:02.00>b\n")
    status, err = ff(capsys, "-i", "a.lrc", "-o", "a.vtt", *args)
    first, last = err.splitlines()
    assert status == 1
    assert first.startswith("ffman: 1 LRC lines dropped, opened by no stamp ffman reads nor a tag")
    assert last == f"ffman: error: {said}"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("-i", "no.srt", "-o", "x.vtt"), "no such file: no.srt"),
        (
            ("-i", "a.srt", "-o", "a.srt"),
            "the output is the input: use --in-place to replace it: a.srt",
        ),
        (("-i", "t.txt", "-o", "x.srt"), "a .txt transcript has no timestamps; "),
        (
            ("-i", "a.srt", "-o", "x.vtt", "--subs-by", "word"),
            "no word timings to write as WebVTT by word: .srt times none",
        ),
        (
            ("-i", "a.srt", "-o", "x.txt", "--subs-by", "word"),
            "no word timings to write as plain text: it holds no time",
        ),
        (("-i", "a.json", "-o", "x.vtt"), "not valid JSON: a.json"),
    ],
)
def test_what_cannot_be_read_or_written(
    capsys: pytest.CaptureFixture[str], args: tuple[str, ...], message: str
) -> None:
    write("a.srt", SRT)
    write("t.txt", "Tea\n")
    write("a.json", "{")
    status, err = ff(capsys, *args)
    assert status == 1
    assert err.startswith(f"ffman: error: {message}")
    assert not list(Path().glob("x.*"))


def test_the_help_names_each_format() -> None:
    said = format_help("", "", CONVERT)
    line = next(line for line in said.splitlines() if "--subs-by" in line)
    assert set(subverter.FORMATS) <= set(re.findall(r"\w+", line))
