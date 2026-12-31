import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
from importlib import resources
from pathlib import Path
from typing import Final, cast
from unittest.mock import Mock

import pytest

from ffman.cli import main
from ffman.graph.resize import Picture
from ffman.graph.sizes import Displayed, Target
from ffman.jobs.convert.burn import detection_chain, font_metrics
from ffman.jobs.convert.options import validate
from ffman.jobs.convert.output import encoders
from ffman.media.probe import Video
from ffman.media.run import Runner, note
from ffman.options import CONVERT, parse
from ffman.subs import script
from ffman.subs.ass import FONT_FILES, Style
from ffman.subs.layout import CROPDETECT
from tests.support.fonts import font
from tests.support.measures import frames
from tests.support.media import tool
from tests.support.terminal import Terminal
from tests.support.transcripts import HOSTILE

pytestmark = pytest.mark.ffmpeg


def make(ffmpeg: str, *args: str) -> None:
    _ = subprocess.run([ffmpeg, "-v", "error", *args], check=True)  # noqa: S603 -- ffmpeg, checked by the fixture


def streams(ffprobe: str, path: Path) -> list[dict[str, object]]:
    command = [ffprobe, "-v", "error", "-show_streams", "-of", "json", str(path)]
    out = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603 -- the pinned ffprobe
    return cast("list[dict[str, object]]", json.loads(out.stdout)["streams"])


@pytest.fixture
def clip(tmp_path: Path, ffmpeg: str) -> Path:
    """A second of 640x360 video, stereo audio and a subtitle track, in Matroska."""
    srt = tmp_path / "s.srt"
    _ = srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    path = tmp_path / "clip.mkv"
    lavfi = [
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=640x360:r=25:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=d=1:r=48000",
    ]
    streams_ = [
        "-map",
        "0",
        "-map",
        "1",
        "-map",
        "2",
        "-ac",
        "2",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-c:s",
        "srt",
    ]
    make(ffmpeg, *lavfi, "-i", str(srt), *streams_, "-shortest", str(path))
    return path


@pytest.mark.heavy
def test_a_resize_writes_the_output_and_says_where(
    clip: Path, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["convert", "-i", str(clip), "-w", "321"]) == 0
    out, err = capsys.readouterr()
    written = clip.with_name("clip.ffman.mkv")
    assert out.endswith(f"{written}\n")
    assert "ffman: rounded to 322x180: video dimensions must be even" in err  # 321*360/640 = 180.56
    found = streams(ffprobe, written)
    kinds = {(s["codec_type"], s.get("codec_name")) for s in found}
    assert kinds == {
        ("video", "h264"),
        ("audio", "aac"),
        ("subtitle", "subrip"),
    }  # audio copied, track carried
    assert next(s for s in found if s["codec_type"] == "video")["width"] == 322
    assert not list(clip.parent.glob(".ffman.*"))  # no partial left


@pytest.mark.heavy
def test_the_notes_of_a_resize(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = str(clip.with_name("o.mp4"))
    assert (
        main(["convert", "-i", str(clip), "-w", "320", "-H", "320", "-b", "auto", "-o", out]) == 0
    )
    err = capsys.readouterr().err
    assert "ffman: --bblur auto: sigma 9.2 for 640x360 into 320x320 (set it with --bblur N)" in err
    assert (
        "ffman: subtitle track 1: subrip converted to mov_text\n" in err
    )  # kept, as MP4's text (3.12)


@pytest.mark.heavy
def test_a_dry_run_writes_nothing(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["convert", "-i", str(clip), "-w", "320", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "-filter_complex '[0:V:0]scale=320:180:" in out
    assert f"{clip.parent}/.ffman.XXXXXX.mkv" in out
    assert not clip.with_name("clip.ffman.mkv").exists()


def count(ffprobe: str, path: Path) -> str:
    """codec,frames of the first video stream, the frames decoded and counted."""
    entries = [
        "-count_frames",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name,nb_read_frames",
    ]
    command = [ffprobe, "-v", "error", *entries, "-of", "csv=p=0", str(path)]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603 -- the pinned ffprobe


@pytest.mark.parametrize("loop", [[], ["--loop"], ["--loop-reverse"]])
@pytest.mark.heavy
def test_a_gif(
    clip: Path, ffprobe: str, loop: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    out = clip.with_name("a.gif")
    assert main(["convert", "-i", str(clip), "-w", "160", "-o", str(out), *loop]) == 0
    assert capsys.readouterr().out.endswith(f"{out}\n")
    n = int(count(ffprobe, clip).split(",")[1])
    # n frames; reversed, forward then back without repeating either end: 2n - 2
    assert count(ffprobe, out) == f"gif,{2 * n - 2 if loop == ['--loop-reverse'] else n}"


@pytest.mark.parametrize(("ext", "codec"), [("png", "png"), ("jpg", "mjpeg"), ("webp", "webp")])
@pytest.mark.heavy
def test_an_image(tmp_path: Path, ffmpeg: str, ffprobe: str, ext: str, codec: str) -> None:
    png = tmp_path / "a.png"
    make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(png))
    out = tmp_path / f"b.{ext}"
    assert main(["convert", "-i", str(png), "-w", "33", "-o", str(out)]) == 0
    video = next(s for s in streams(ffprobe, out) if s["codec_type"] == "video")
    assert (video["codec_name"], video["width"], video["height"]) == (
        codec,
        33,
        33,
    )  # an image keeps odd sizes


def test_an_image_format_ffman_cannot_write(
    tmp_path: Path, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    png = tmp_path / "a.png"
    make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(png))
    assert main(["convert", "-i", str(png), "-w", "32", "-o", str(tmp_path / "b.bmp")]) == 1
    assert (
        capsys.readouterr().err
        == "ffman: error: unsupported image output '.bmp' (png, jpg, webp, avif, tiff)\n"
    )


@pytest.mark.heavy
def test_a_failing_optimiser_ends_the_job(
    tmp_path: Path, ffmpeg: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = tmp_path / "bin"
    fake.mkdir()
    oxipng = fake / "oxipng"
    _ = oxipng.write_text("#!/bin/sh\nexit 3\n")
    oxipng.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    png = tmp_path / "a.png"
    make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(png))
    assert main(["convert", "-i", str(png), "-w", "32", "-o", str(tmp_path / "b.png")]) == 1
    assert capsys.readouterr().err == "ffman: error: oxipng failed (its message is above)\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "bin"]  # no output, no partial


@pytest.mark.heavy
def test_the_written_path_to_a_terminal_escapes_its_control_characters(
    clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = clip.with_name("o\x1b[31m.mkv")
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)
    assert main(["convert", "-i", str(clip), "-w", "160", "-o", str(target)]) == 0
    assert terminal.getvalue() == f"{clip.parent}/o\\x1b[31m.mkv\n"
    assert target.exists()


def test_a_dry_run_prints_the_optimiser_too(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(
            [
                "convert",
                "-i",
                str(clip),
                "-w",
                "160",
                "-o",
                str(clip.with_name("a.gif")),
                "--dry-run",
            ]
        )
        == 0
    )
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == f"gifsicle -b -O3 -- {clip.parent}/.ffman.XXXXXX.gif"


@pytest.mark.parametrize(
    ("argv", "ext"),
    [
        (["--vfx", "pixelate:8"], "mkv"),  # no size: the frame as it is
        (["-w", "320", "--vfx", "crt"], "mkv"),
        (["-w", "160", "--vfx", "vhs", "--vfx", "invert"], "gif"),
    ],
)
@pytest.mark.heavy
def test_effects_render(clip: Path, ffprobe: str, argv: list[str], ext: str) -> None:
    out = clip.with_name(f"fx.{ext}")
    assert main(["convert", "-i", str(clip), *argv, "-o", str(out), "-y"]) == 0
    video = next(s for s in streams(ffprobe, out) if s["codec_type"] == "video")
    assert video["codec_name"] == {"mkv": "h264", "gif": "gif"}[ext]


def test_encoders_honour_ffman_no_fdk(monkeypatch: pytest.MonkeyPatch) -> None:
    with Runner(dry_run=True, cores=1) as runner:
        found = encoders(runner)
        monkeypatch.setenv("FFMAN_NO_FDK", "1")
        assert encoders(runner) == found - {"libfdk_aac"}
    assert "libx264" in found


def test_note(capsys: pytest.CaptureFixture[str]) -> None:
    note("hello")
    assert capsys.readouterr().err == "ffman: hello\n"


@pytest.mark.parametrize("spec", ["datamosh:0.5", "camcorder:date=2020-02-29,time=23:59:30"])
@pytest.mark.heavy
def test_mosh_and_camcorder_render(tmp_path: Path, ffmpeg: str, ffprobe: str, spec: str) -> None:
    # a cut at 1 s (black to bars), so the mosh has something to melt
    cut = tmp_path / "cut.mkv"
    two = [
        "-f",
        "lavfi",
        "-i",
        "color=black:s=320x180:r=10:d=1",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=10:d=1",
    ]
    make(
        ffmpeg,
        *two,
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1[v]",
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        str(cut),
    )
    out = tmp_path / "out.mkv"
    assert main(["convert", "-i", str(cut), "--vfx", spec, "--vfx", "vhs", "-o", str(out)]) == 0
    assert (
        next(s for s in streams(ffprobe, out) if s["codec_type"] == "video")["codec_name"] == "h264"
    )


def test_a_dither_to_eight_colours(tmp_path: Path, ffmpeg: str) -> None:
    png = tmp_path / "a.png"
    make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(png))
    out = tmp_path / "d8.png"
    assert main(["convert", "-i", str(png), "--vfx", "dither:8", "-o", str(out)]) == 0
    raw = [ffmpeg, "-v", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    pixels = subprocess.run(raw, capture_output=True, check=True).stdout  # noqa: S603 -- the pinned ffmpeg
    assert len({pixels[i : i + 3] for i in range(0, len(pixels), 3)}) <= 8


def test_a_mosh_without_a_cut_says_so(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = clip.with_name("still.mkv")
    assert main(["convert", "-i", str(clip), "--vfx", "datamosh", "-o", str(out), "--dry-run"]) == 0
    assert "ffman: --datamosh: no scene cut found, so nothing melts" in capsys.readouterr().err


def probe_video() -> Video:
    return Video(
        "h264",
        640,
        360,
        None,
        None,
        None,
        None,
        None,
        None,
        "yuv420p",
        None,
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize("extra", [["-b", "20"], ["--vfx", "invert"], []])
def test_the_bar_is_found_on_the_picture_as_ffmpeg_reads_it(ffmpeg: str, extra: list[str]) -> None:
    # bash's det: the head without its input label, -vf's; a blurred-bars head is several chains
    o = validate(
        parse("convert", CONVERT, ["-i", "a.mp4", "-a", "9:16", "--burn-subs", "s.srt", *extra])
    )
    picture = Picture(
        Displayed(640, 360, 640, 360, Fraction(1)),
        Target(360, 640, None),
        probe_video(),
        moving=True,
    )
    chain = detection_chain(o, picture, probe_video(), clear=False, whole=False)
    assert chain.endswith(",")
    assert "[0:v:0]" not in chain
    assert "negate" not in chain  # the resize alone: an effect recolours the bar, not moves it
    assert "gblur" not in chain  # a blurred bar filled black: detection sees it
    source = ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=5:d=1"]
    ran = subprocess.run(  # noqa: S603 -- the pinned ffmpeg
        [ffmpeg, "-v", "error", *source, "-vf", f"{chain}{CROPDETECT}", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr


def test_multiplied_colours_are_measured_divided() -> None:
    """An EXR's come multiplied by their alpha: shown without it, they are what they were."""
    video = replace(probe_video(), codec="exr", pix_fmt="gbrapf32le")
    o = validate(parse("convert", CONVERT, ["-i", "a.mov", "--burn-subs", "s.srt"]))
    chain = detection_chain(o, None, video, clear=False, whole=False)
    assert chain.startswith("format=pix_fmts=gbrapf32le:alpha_modes=straight,")
    assert "premultiply" not in chain


SRT = str(Path(__file__).parent / "fixtures" / "transcripts" / "regular.srt")
OWN: Final = (  # one's own script: an event, for none is refused
    "[Script Info]\nScriptType: v4.00+\n[Events]\n"
    "Dialogue: 0,0:00:00.00,0:00:00.50,Default,,0,0,0,,Hi\n"
)


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        (["-w", "181"], "ffman: rounded to 182x102: video dimensions must be even"),
        (
            ["-a", "9:16", "-b"],
            "ffman: --bblur auto: sigma 18.5 for 640x360 into 360x640 (set it with --bblur N)",
        ),
        (["--font-size", "1000"], "wrap past the top of the frame at --font-size 1000"),
    ],
)
@pytest.mark.heavy
def test_a_burn_says_what_it_did(
    clip: Path, capsys: pytest.CaptureFixture[str], extra: list[str], said: str
) -> None:
    out = clip.with_name("b.mkv")
    assert (
        main(["convert", "-i", str(clip), "--burn-subs", SRT, *extra, "-o", str(out), "--dry-run"])
        == 0
    )
    assert said in capsys.readouterr().err


def test_a_burn_of_ones_own_ass(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    own = clip.with_name("own.ass")
    _ = own.write_text(OWN)
    out = clip.with_name("b.mkv")
    assert (
        main(["convert", "-i", str(clip), "--burn-subs", str(own), "-o", str(out), "--dry-run"])
        == 0
    )
    printed = capsys.readouterr()
    assert "subs.ass" in printed.out + printed.err  # the script the burn gives libass
    assert "black bar" not in printed.err  # its own placement: no detection


@pytest.mark.heavy
def test_a_burn_refuses(
    clip: Path,
    tmp_path: Path,
    ffmpeg: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    png = tmp_path / "a.png"
    make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=64x64", "-frames:v", "1", str(png))
    assert main(["convert", "-i", str(png), "--burn-subs", SRT]) == 1
    assert f"--burn-subs needs a video, not an image: {png}" in capsys.readouterr().err
    monkeypatch.setenv("FFMAN_FONTS_DIR", "/fonts/with space")
    assert (
        main(
            [
                "convert",
                "-i",
                str(clip),
                "--burn-subs",
                SRT,
                "-o",
                str(tmp_path / "b.mkv"),
                "--dry-run",
            ]
        )
        == 1
    )
    said = "FFMAN_FONTS_DIR has characters ffmpeg's filter syntax would split on: /fonts/with space"
    assert said in capsys.readouterr().err


OPENAI = str(Path(__file__).parent / "fixtures" / "transcripts" / "openai.json")
_CHUNK_WORD: Final = "--overlay-mode chunk-word needs word timings (whisper-cli -ojf JSON; OpenAI whisper --word_timestamps True or WhisperX: JSON, or srt/vtt with --highlight_words True); OpenAI whisper JSON has none"
_WORD: Final = "--overlay-mode word needs word timings or one word per cue; OpenAI whisper JSON has neither (whisper-cli -sow -ml 1 or -ojf; OpenAI whisper --word_timestamps True or WhisperX: JSON, or srt/vtt with --highlight_words True)"


@pytest.mark.parametrize(
    ("mode", "said"), [("chunk-word", _CHUNK_WORD), ("word", _WORD)], ids=["chunk-word", "word"]
)
def test_a_burn_without_word_timings_names_its_transcript_and_what_holds_them(
    clip: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str, said: str
) -> None:
    """OpenAI whisper's own JSON without --word_timestamps (its WriteJSON's): named so."""
    argv = ["convert", "-i", str(clip), "--burn-subs", OPENAI, "--overlay-mode", mode]
    assert main([*argv, "-o", str(tmp_path / "b.mkv"), "--dry-run"]) == 1
    assert f"error: {said}\n" in capsys.readouterr().err


WORDS = str(Path(__file__).parent / "fixtures" / "transcripts" / "openai-words.srt")


def test_a_highlighted_cue_a_word_is_word_level_to_chunk_word(
    clip: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """OpenAI whisper's --max_words_per_line 1: its words read, word-level -- before, `none`."""
    argv = ["convert", "-i", str(clip), "--burn-subs", WORDS, "-o", str(tmp_path / "b.mkv")]
    assert main([*argv, "--overlay-mode", "word", "--dry-run"]) == 0
    assert main([*argv, "--overlay-mode", "chunk-word", "--dry-run"]) == 1
    source = "OpenAI whisper or WhisperX --highlight_words .srt"
    why = "--overlay-mode chunk-word needs sentences with their words"
    said = f"error: this {source} is word-level (e.g. whisper-cli -sow/-ml 1): {why}\n"
    assert said in capsys.readouterr().err


@pytest.mark.heavy
def test_openai_api_verbose_json_burns_in_word_modes(
    clip: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """OpenAI API verbose_json: segments+words in chunk-word; words-only in word, refused in chunk-word."""
    both = tmp_path / "both.json"
    _ = both.write_text(
        json.dumps(
            {
                "task": "transcribe",
                "language": "english",
                "duration": 1.0,
                "text": "Hello world",
                "segments": [{"id": 0, "start": 0.0, "end": 1.0, "text": " Hello world"}],
                "words": [
                    {"word": "Hello", "start": 0.05, "end": 0.45},
                    {"word": "world", "start": 0.5, "end": 0.95},
                ],
            }
        ),
        encoding="utf-8",
    )
    out = str(tmp_path / "b.mkv")
    assert (
        main(
            [
                "convert",
                "-i",
                str(clip),
                "--burn-subs",
                str(both),
                "--overlay-mode",
                "chunk-word",
                "-o",
                out,
                "--dry-run",
            ]
        )
        == 0
    )
    words_only = tmp_path / "words.json"
    _ = words_only.write_text(
        json.dumps(
            {
                "task": "transcribe",
                "language": "english",
                "duration": 1.0,
                "text": "Hello world",
                "words": [
                    {"word": "Hello", "start": 0.05, "end": 0.45},
                    {"word": "world", "start": 0.5, "end": 0.95},
                ],
            }
        ),
        encoding="utf-8",
    )
    argv = ["convert", "-i", str(clip), "--burn-subs", str(words_only), "-o", out, "--dry-run"]
    assert main([*argv, "--overlay-mode", "word"]) == 0
    assert main([*argv, "--overlay-mode", "chunk-word"]) == 1
    why = "--overlay-mode chunk-word needs sentences with their words"
    assert (
        f"error: this OpenAI API verbose_json is word-level (e.g. whisper-cli -sow/-ml 1): {why}\n"
        in capsys.readouterr().err
    )


@pytest.mark.parametrize(
    "text", ["今日は良い天気で", "今日は良\nい天気で"], ids=["one line", "wrapped"]
)
@pytest.mark.heavy
def test_a_cjk_cue_is_one_word_to_word_mode_wrapped_or_not(
    clip: Path, tmp_path: Path, text: str
) -> None:
    """No space in it, its line break read as none (Line breaks read) -- before, wrapped, refused."""
    srt = tmp_path / "ja.srt"
    _ = srt.write_text(f"1\n00:00:01,000 --> 00:00:02,550\n{text}\n", encoding="utf-8")
    argv = ["convert", "-i", str(clip), "--burn-subs", str(srt), "-o", str(tmp_path / "b.mkv")]
    assert main([*argv, "--overlay-mode", "word", "--dry-run"]) == 0


GAPS = str(Path(__file__).parent / "fixtures" / "transcripts" / "wx-gaps.json")

# ffman's own entry, in a fresh Python: its argv the command line
_FFMAN: Final = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"


@pytest.mark.parametrize("flag", ["--burn-subs", "--add-subs"])
@pytest.mark.heavy
def test_the_ass_and_srt_ffman_writes_are_utf8_whatever_the_locale(clip: Path, flag: str) -> None:
    # libass and ffmpeg read UTF-8: in the C locale, without UTF-8 mode, the locale's is ASCII
    srt = clip.with_name("s.srt")
    _ = srt.write_bytes("1\n00:00:00,000 --> 00:00:00,500\ncafé\n".encode())
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    env |= {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
    argv = ["convert", "-i", str(clip), flag, str(srt), "-o", str(clip.with_name("o.mkv"))]
    done = subprocess.run(  # noqa: S603 -- the test's own interpreter
        [sys.executable, "-X", "utf8=0", "-c", _FFMAN, *argv, "--dry-run"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert (done.returncode, "Traceback" in done.stderr) == (0, False), done.stderr


@pytest.mark.parametrize(
    ("track", "out_ext", "copied"),
    [
        ("own.ass", "mkv", ["-c:s:1", "ass"]),  # styled, where Matroska can keep it
        ("own.ass", "mp4", ["-c:s", "mov_text"]),  # across families: every subtitle converted
        (SRT, "mp4", ["-c:s", "mov_text"]),
    ],
)
def test_a_track_is_added(
    clip: Path, capsys: pytest.CaptureFixture[str], track: str, out_ext: str, copied: list[str]
) -> None:
    if track == "own.ass":
        own = clip.with_name("own.ass")
        _ = own.write_text(OWN)
        track = str(own)
    out = clip.with_name(f"t.{out_ext}")
    assert main(["convert", "-i", str(clip), "--add-subs", track, "-o", str(out), "--dry-run"]) == 0
    printed = capsys.readouterr().out
    assert " ".join(copied) in printed
    assert "-map 1:s:0" in printed


def test_a_scripts_own_order_is_its_header_s(clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subs = clip.with_name("s.ass")
    _ = subs.write_text(OWN)
    made = Mock(wraps=script.converted)
    monkeypatch.setattr("ffman.subs.script.converted", made)
    argv = ["convert", "-i", str(clip), "--add-subs", str(subs), "-o", str(clip.with_name("n.mp4"))]
    assert main([*argv, "--dry-run"]) == 0
    assert made.call_args.kwargs == {"muxed": False}  # no track ffmpeg copied out


def test_texts_past_an_mp4s_most_are_told(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    subs = clip.with_name("s.ass")
    _ = subs.write_text(OWN.replace("Hi", "x" * 65535) + OWN.splitlines()[-1] + "\n")
    argv = ["convert", "-i", str(clip), "--add-subs", str(subs), "-o", str(clip.with_name("n.mp4"))]
    assert main([*argv, "--dry-run"]) == 0
    assert "ffman: 1 texts shown with others past that: " in capsys.readouterr().err


@pytest.mark.parametrize(
    ("name", "ext"), [("s.srt", "mkv"), ("s.srt", "mp4"), ("s.ass", "mkv"), ("s.ass", "mp4")]
)
def test_a_track_of_nothing_shown_is_told(
    clip: Path, capsys: pytest.CaptureFixture[str], name: str, ext: str
) -> None:
    subs = clip.with_name(name)
    late = "1\n01:00:00,000 --> 01:00:01,000\nHi\n"
    for text, told in (
        (OWN.replace("0:00:00.", "1:00:00."), True) if name == "s.ass" else (late, True),
        (OWN if name == "s.ass" else late.replace("01:", "00:"), False),
    ):
        _ = subs.write_text(text)
        out = str(clip.with_name(f"n.{ext}"))
        argv = ["convert", "-i", str(clip), "--add-subs", str(subs), "-o", out, "--dry-run"]
        assert main(argv) == 0
        why = f"ffman: {subs}: no text of it before the media's end: its track is empty\n"
        assert (why in capsys.readouterr().err) is told


@pytest.fixture(params=["utf-8", "utf-16"])  # UTF-16's: recoded, its U+0000 a NUL then
def nul_ass(request: pytest.FixtureRequest, tmp_path: Path, ffmpeg: str) -> tuple[Path, Path]:
    """0.4 s of black, 320x180 at 25 fps; an ASS holding a NUL, its events 0.2 s each."""
    black = tmp_path / "black.mp4"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", str(black))
    own = tmp_path / "nul.ass"
    codec = cast("str", request.param)
    _ = own.write_bytes(cast("str", HOSTILE["nul.ass"]).encode(codec))  # utf-16: its BOM first
    return black, own


_ASS_NUL_NOTE: Final = "ffman: 1 NULs read as U+FFFD, as the W3C reads them: the first in line 12"


@pytest.mark.heavy
def test_an_ass_nul_is_burned_as_u_fffd_every_event_drawn(
    nul_ass: tuple[Path, Path], ffmpeg: str, ffprobe: str, capsys: pytest.CaptureFixture[str]
) -> None:
    black, own = nul_ass
    out = black.with_name("b.mp4")
    assert main(["convert", "-i", str(black), "--burn-subs", str(own), "-o", str(out)]) == 0
    assert _ASS_NUL_NOTE in capsys.readouterr().err
    seen = frames(ffmpeg, ffprobe, str(out))
    lit = [sum(p > 128 for p in frame) for frame in seen.pixels]  # text on black
    assert len(lit) == 10  # 0.4 s at 25 fps
    assert all(lit), lit  # libass read on: kept, the NUL ended its script -- the second none


@pytest.mark.heavy
def test_an_ass_nul_is_attached_as_u_fffd(
    nul_ass: tuple[Path, Path], ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    black, own = nul_ass
    out = black.with_name("a.mkv")
    assert main(["convert", "-i", str(black), "--add-subs", str(own), "-o", str(out)]) == 0
    assert _ASS_NUL_NOTE in capsys.readouterr().err
    track = tool(
        ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:0", "-c", "copy", "-f", "ass", "-"
    )
    texts = [
        line.rsplit(",,", 1)[-1] for line in track.splitlines() if line.startswith("Dialogue:")
    ]
    assert texts == ["fi\ufffdrst", "second"]  # kept, ffmpeg's reader cut its line there: fi


_FFFE_SRT_NOTE: Final = (
    "ffman: 1 U+FFFE noncharacters read as U+FFFD (ffmpeg's decoders reject U+FFFE): "
    r"the first, a\ufffeb"
)
_FFFE_ASS_NOTE: Final = (
    "ffman: 1 U+FFFE noncharacters read as U+FFFD (ffmpeg's decoders reject U+FFFE): "
    "the first in line 13"
)


@pytest.mark.parametrize(
    ("ext", "codec_args"),
    [
        ("mkv", ("-c:v", "libx264")),
        ("mp4", ("-c:v", "libx264")),
        ("webm", ("-c:v", "libvpx-vp9")),
    ],
)
@pytest.mark.heavy
def test_u_fffe_srt_is_attached_as_u_fffd_every_cue_kept(
    tmp_path: Path,
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    ext: str,
    codec_args: tuple[str, ...],
) -> None:
    src = tmp_path / f"black.{ext}"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", *codec_args, str(src))
    subs = tmp_path / "fffe.srt"
    _ = subs.write_text(cast("str", HOSTILE["fffe.srt"]), encoding="utf-8")
    out = tmp_path / f"out.{ext}"
    assert main(["convert", "-i", str(src), "--add-subs", str(subs), "-o", str(out)]) == 0
    assert _FFFE_SRT_NOTE in capsys.readouterr().err
    back = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-")
    assert "first" in back
    assert "a\ufffdb" in back  # before: utf8_check dropped the second cue silently


@pytest.mark.heavy
def test_single_cue_u_fffe_srt_is_attached_as_u_fffd(
    clip: Path, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    subs = clip.with_name("one.srt")
    _ = subs.write_text("1\n00:00:00,000 --> 00:00:00,400\na\ufffeb\n", encoding="utf-8")
    out = clip.with_name("one.mkv")
    assert main(["convert", "-i", str(clip), "--add-subs", str(subs), "-o", str(out)]) == 0
    assert _FFFE_SRT_NOTE in capsys.readouterr().err
    back = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:1", "-f", "srt", "-")
    assert "a\ufffdb" in back  # before: ffmpeg failed rc=69 (100% decode error rate)


@pytest.mark.parametrize("codec", ["utf-8", "utf-16"])
@pytest.mark.parametrize(
    ("out_ext", "codec_args"),
    [
        ("mkv", ("-c:v", "libx264")),
        ("mp4", ("-c:v", "libx264")),
        ("webm", ("-c:v", "libvpx-vp9")),
    ],
)
@pytest.mark.heavy
def test_u_fffe_ass_is_attached_as_u_fffd_every_event_kept(
    tmp_path: Path,
    ffmpeg: str,
    capsys: pytest.CaptureFixture[str],
    codec: str,
    out_ext: str,
    codec_args: tuple[str, ...],
) -> None:
    black = tmp_path / f"black.{out_ext}"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", *codec_args, str(black))
    own = tmp_path / "fffe.ass"
    _ = own.write_bytes(cast("str", HOSTILE["fffe.ass"]).encode(codec))
    out = tmp_path / f"out.{out_ext}"
    assert main(["convert", "-i", str(black), "--add-subs", str(own), "-o", str(out)]) == 0
    assert _FFFE_ASS_NOTE in capsys.readouterr().err
    # decoded back (not -c copy): proves utf8_check accepts every event in MKV, MP4 and WebM alike
    back = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-")
    assert "first" in back
    assert "a\ufffdb" in back


@pytest.mark.heavy
def test_u_fffe_in_ass_style_name_is_attached_as_u_fffd(
    tmp_path: Path, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    black = tmp_path / "black.mp4"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", str(black))
    own = tmp_path / "style.ass"
    styled = (
        cast("str", HOSTILE["fffe.ass"])
        .replace("Default", "Def\ufffe")
        .replace("a\ufffeb", "second")
    )
    _ = own.write_text(styled, encoding="utf-8")
    out = tmp_path / "out.mp4"
    assert main(["convert", "-i", str(black), "--add-subs", str(own), "-o", str(out)]) == 0
    assert (
        "ffman: 3 U+FFFE noncharacters read as U+FFFD (ffmpeg's decoders reject U+FFFE): "
        "the first in line 8"
    ) in capsys.readouterr().err
    back = tool(ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:0", "-f", "srt", "-")
    assert "first" in back
    assert "second" in back  # before: style name failed utf8_check on every event, rc=69


@pytest.mark.parametrize(
    ("name", "expected_note"),
    [("fffe.srt", _FFFE_SRT_NOTE), ("fffe.ass", _FFFE_ASS_NOTE)],
)
@pytest.mark.heavy
def test_u_fffe_is_burned_as_u_fffd_every_event_drawn(
    tmp_path: Path,
    ffmpeg: str,
    ffprobe: str,
    capsys: pytest.CaptureFixture[str],
    name: str,
    expected_note: str,
) -> None:
    black = tmp_path / "black.mp4"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", str(black))
    raw = cast("str", HOSTILE[name])
    subs = tmp_path / name
    _ = subs.write_text(raw, encoding="utf-8")
    ref_subs = tmp_path / f"ref_{name}"
    _ = ref_subs.write_text(raw.replace("\ufffe", "\ufffd"), encoding="utf-8")
    out = tmp_path / "burned.mp4"
    ref_out = tmp_path / "ref.mp4"
    assert main(["convert", "-i", str(black), "--burn-subs", str(subs), "-o", str(out)]) == 0
    assert expected_note in capsys.readouterr().err
    assert (
        main(["convert", "-i", str(black), "--burn-subs", str(ref_subs), "-o", str(ref_out)]) == 0
    )
    _ = capsys.readouterr()
    seen = frames(ffmpeg, ffprobe, str(out))
    ref = frames(ffmpeg, ffprobe, str(ref_out))
    lit = [sum(p > 128 for p in frame) for frame in seen.pixels]
    assert len(lit) == 10
    assert all(lit), lit  # every event drawn, not empty black frames
    assert seen.pixels == ref.pixels  # pixel-identical to U+FFFD, not libass's unmapped U+FFFE gap


@pytest.mark.parametrize("flag", ["--burn-subs", "--add-subs"])
def test_an_ass_not_utf_8_is_refused_burned_or_attached(
    clip: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    own = clip.with_name("cp1252.ass")
    _ = own.write_bytes(cast("bytes", HOSTILE["cp1252.ass"]))
    out = clip.with_name("o.mkv")
    assert main(["convert", "-i", str(clip), flag, str(own), "-o", str(out), "--dry-run"]) == 1
    assert f"ffman: error: not UTF-8: {own} (line 12)" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--burn-subs", "--add-subs"])
def test_an_ass_that_is_no_script_is_refused_burned_or_attached(
    clip: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    own = clip.with_name("lower.ass")
    _ = own.write_text(cast("str", HOSTILE["lower.ass"]))
    out = clip.with_name("o.mkv")
    assert main(["convert", "-i", str(clip), flag, str(own), "-o", str(out), "--dry-run"]) == 1
    why = "its first line is not [Script Info]"
    assert f"ffman: error: not an ASS file: {own} ({why})" in capsys.readouterr().err


@pytest.mark.heavy
def test_an_ass_after_a_mib_of_blank_lines_is_attached_with_its_events(
    tmp_path: Path, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # past ffmpeg's probe (1 MiB): its demuxer named, as libass reads it (and _script)
    black = tmp_path / "black.mp4"
    make(ffmpeg, "-f", "lavfi", "-i", "color=black:s=320x180:r=25:d=0.4", str(black))
    own = tmp_path / "late.ass"
    _ = own.write_text("\n" * 1_048_600 + cast("str", HOSTILE["late.ass"]))
    out = tmp_path / "l.mkv"
    assert main(["convert", "-i", str(black), "--add-subs", str(own), "-o", str(out)]) == 0
    _ = capsys.readouterr()
    track = tool(
        ffmpeg, "-v", "error", "-i", str(out), "-map", "0:s:0", "-c", "copy", "-f", "ass", "-"
    )
    texts = [
        line.rsplit(",,", 1)[-1] for line in track.splitlines() if line.startswith("Dialogue:")
    ]
    assert texts == ["late"]


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--font", "Arial"),
        ("--font-size", "30"),
        ("--font-color", "red"),
        ("--outline-color", "black"),
        ("--margin-bottom", "0.1"),
    ],
)
@pytest.mark.parametrize("fmt", ["ass", "ssa"])
def test_a_style_is_refused_for_an_ass_burned_in_its_own(
    clip: Path, capsys: pytest.CaptureFixture[str], option: str, value: str, fmt: str
) -> None:
    out = clip.with_name("o.mkv")
    own = f"own.{fmt}"  # refused by its name, before it is read
    argv = ["convert", "-i", str(clip), "--burn-subs", own, option, value, "-o", str(out)]
    assert main([*argv, "--dry-run"]) == 1
    why = f"{option} does not apply to an .{fmt} file: it is burned in its own styles"
    assert capsys.readouterr().err == f"ffman: error: {why}\n"


def test_a_tracks_notes_are_passed_on(clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = clip.with_name("t.mkv")
    assert main(["convert", "-i", str(clip), "--add-subs", GAPS, "-o", str(out), "--dry-run"]) == 0
    assert "ffman: 4 words had no usable time of their own" in capsys.readouterr().err


@pytest.fixture
def compliant(tmp_path: Path, ffmpeg: str) -> Path:
    """A second of 25 fps video, AAC LC 48 kHz stereo: what YouTube asks for."""
    path = tmp_path / "yt.mp4"
    av = [
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=25:d=1",
        "-f",
        "lavfi",
        "-i",
        "sine=d=1:r=48000",
    ]
    make(
        ffmpeg,
        *av,
        "-ac",
        "2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        str(path),
    )
    return path


def test_youtube_copies_compliant_audio(
    compliant: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = compliant.with_name("up.mp4")
    assert main(["convert", "-i", str(compliant), "-p", "yt", "-o", str(out), "--dry-run"]) == 0
    said = capsys.readouterr()
    assert "ffman: H.264 High 320x180 @ 25.000000 fps, GOP 12, 1000 kbps two-pass" in said.err
    first, second = [line for line in said.out.splitlines() if " -pass " in line]
    assert " -pass 1 " in first
    assert "-an -f null /dev/null" in first
    assert "-map 0:a:0" in second
    assert "-c:a copy" in second


@pytest.mark.heavy
def test_youtube_normalises_other_audio(
    compliant: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = compliant.with_name("up.mp4")
    argv = ["convert", "-i", str(compliant), "-p", "yt", "--normalize", "-o", str(out), "--dry-run"]
    monkeypatch.delenv("FFMAN_NORMALIZE_HOME", raising=False)  # ffman's own presets
    assert main(argv) == 0
    own = resources.files("ffman") / "normalize"  # quoted if its path needs it (a space)
    assert shlex.join(["env", f"XDG_CONFIG_HOME={own}", "ffmpeg-normalize"]) in (
        shown := capsys.readouterr().out
    )
    assert " --audio-streams 1 " in shown  # by its index in the file: the one uploaded
    home = tmp_path / "home"
    monkeypatch.setenv("FFMAN_NORMALIZE_HOME", str(home))
    assert main(argv) == 1
    assert (
        "missing ffmpeg-normalize preset youtube-aac" in capsys.readouterr().err
    )  # the ffmpeg here has FDK or not
    presets = home / "ffmpeg-normalize" / "presets"
    presets.mkdir(parents=True)
    for preset in ("youtube-aac", "youtube-aac-native"):
        _ = (presets / f"{preset}.json").write_text("{}")
    assert main(argv) == 0
    said = capsys.readouterr()
    assert "ffman: normalising audio (aac 48000 Hz 2 ch) with preset youtube-aac" in said.err
    assert shlex.join(["env", f"XDG_CONFIG_HOME={home}", "ffmpeg-normalize"]) in said.out
    assert "-map 1:a:0" in said.out


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
def test_a_failed_normalisation_is_refused(
    compliant: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stub = tmp_path / "bin"
    stub.mkdir()
    _ = (stub / "ffmpeg-normalize").write_text("#!/bin/sh\nexit 3\n")
    (stub / "ffmpeg-normalize").chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub}:{os.environ['PATH']}")
    out = compliant.with_name("up.mp4")
    assert main(["convert", "-i", str(compliant), "-p", "yt", "--normalize", "-o", str(out)]) == 1
    assert "ffman: error: ffmpeg-normalize failed" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
def test_normalisation_without_ffmpeg_normalize_is_refused_as_today(
    compliant: Path,
    ffmpeg: str,
    ffprobe: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],  # env is a child: its line is the descriptor's
) -> None:
    env = shutil.which("env")
    assert env is not None
    folder = tmp_path / "bin"
    folder.mkdir()
    for name, target in (
        ("ffmpeg", ffmpeg),
        ("ffprobe", ffprobe),
        ("env", env),
    ):  # no ffmpeg-normalize
        (folder / name).symlink_to(target)
    monkeypatch.setenv("PATH", str(folder))
    out = tmp_path / "up.mp4"
    assert main(["convert", "-i", str(compliant), "-p", "yt", "--normalize", "-o", str(out)]) == 1
    said = capfd.readouterr().err
    assert said.endswith("ffman: error: ffmpeg-normalize failed\n")
    # its cause, not a failure of its own: env's line names it (GNU's and BusyBox's words differ)
    assert any(
        "ffmpeg-normalize" in line and "No such file or directory" in line
        for line in said.splitlines()
    )
    assert not out.exists()  # left as it is used today: re-assessed at NixOS 26.11


@pytest.mark.heavy
def test_youtube_without_sound_and_its_container(
    tmp_path: Path, ffmpeg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    silent = tmp_path / "silent.mp4"
    make(
        ffmpeg,
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=320x180:r=25:d=1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(silent),
    )
    assert (
        main(
            ["convert", "-i", str(silent), "-p", "yt", "-o", str(tmp_path / "up.mp4"), "--dry-run"]
        )
        == 0
    )
    assert "ffman: no audio stream: the upload will be silent" in capsys.readouterr().err
    assert main(["convert", "-i", str(silent), "-p", "yt", "-o", str(tmp_path / "up.mkv")]) == 1
    assert "YouTube's container is MP4: --output must end in .mp4" in capsys.readouterr().err


@pytest.mark.heavy
def test_a_youtube_upload_is_made(compliant: Path, ffprobe: str) -> None:
    out = compliant.with_name("up.mp4")
    assert main(["convert", "-i", str(compliant), "-p", "yt", "-o", str(out)]) == 0
    kinds = [(s["codec_type"], s["codec_name"]) for s in streams(ffprobe, out)]
    assert kinds == [("video", "h264"), ("audio", "aac")]


def test_a_normalisation_refused_says_nothing_first(
    compliant: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # bash checked the presets before its note: a refusal alone
    monkeypatch.setenv("FFMAN_NORMALIZE_HOME", str(tmp_path))  # none in it
    out = compliant.with_name("up.mp4")
    assert (
        main(
            [
                "convert",
                "-i",
                str(compliant),
                "-p",
                "yt",
                "--normalize",
                "-o",
                str(out),
                "--dry-run",
            ]
        )
        == 1
    )
    said = capsys.readouterr().err.splitlines()
    preset = r"youtube-aac(-native)?"  # the ffmpeg here has FDK or not
    assert len(said) == 1, said
    assert re.fullmatch(
        rf"ffman: error: missing ffmpeg-normalize preset {preset} in {re.escape(str(tmp_path))}",
        said[0],
    )


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every process ffman starts past its setup, probes included, and its work directory, in order.

    Each still runs; the work directory is recorded as it is made -- ffman removes it on exit.
    """
    seen: list[str] = []
    run, capture, mkdtemp = Runner.run, Runner.capture, tempfile.mkdtemp

    def run_(self: Runner, argv: Sequence[str]) -> int:
        seen.append(" ".join(argv[:3]))
        return run(self, argv)

    def capture_(self: Runner, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        seen.append(" ".join(argv[:3]))
        return capture(self, argv)

    def mkdtemp_(
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | None = None,  # noqa: A002 -- tempfile's own name: ffman passes it by keyword
    ) -> str:
        seen.append(f"a work directory ({prefix}*)")
        return mkdtemp(suffix, prefix, dir)

    monkeypatch.setattr(Runner, "run", run_)
    monkeypatch.setattr(Runner, "capture", capture_)
    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp_)
    return seen


@pytest.fixture
def existing(clip: Path) -> Path:
    """An output that exists: a copy of the clip."""
    path = clip.parent / "exists.mkv"
    _ = shutil.copy(clip, path)
    return path


DECIDING: Final = ("ffprobe ", "ffmpeg -hide_banner -encoders")  # what a decision may ask


@pytest.mark.parametrize(
    ("case", "message"),
    [  # what ran first, before: 9 ffmpeg (F6); the bar's detection; the same; the mosh
        # render; the transcript written
        ("burn-image", "the output must be a video to burn subtitles into"),
        ("burn-exists", "output exists"),
        ("burn-fonts", "FFMAN_FONTS_DIR has characters ffmpeg's filter syntax would split on"),
        ("mosh-no-lossless", "no lossless encoder for video codec 'mpeg4'"),
        ("attach-exists", "output exists"),
    ],
)
@pytest.mark.heavy
def test_a_refusal_comes_before_any_work(
    case: str,
    message: str,
    clip: Path,
    existing: Path,
    ffmpeg: str,
    started: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Refusals come from the options and the probe: nothing runs, nothing is written, first."""
    srt = clip.parent / "s.srt"
    avi = clip.parent / "m4v.avi"
    if case == "mosh-no-lossless":  # a codec with no lossless encoder
        make(ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=1", "-c:v", "mpeg4", str(avi))
    burn = ["-i", str(clip), "--burn-subs", str(srt)]
    argv = {
        "burn-image": [*burn, "--vfx", "datamosh", "-o", str(clip.parent / "x.png")],
        "burn-exists": [*burn, "-o", str(existing)],
        "burn-fonts": [*burn, "-o", str(clip.parent / "x.mkv")],
        "mosh-no-lossless": [
            "-i",
            str(avi),
            "-w",
            "160",
            "--vfx",
            "datamosh",
            "-o",
            str(clip.parent / "x.mkv"),
        ],
        "attach-exists": ["-i", str(clip), "--add-subs", str(srt), "-o", str(existing)],
    }[case]
    if case == "burn-fonts":
        monkeypatch.setenv("FFMAN_FONTS_DIR", "/fonts:here")
    assert main(["convert", *argv]) == 1
    assert message in capsys.readouterr().err
    assert [s for s in started if not s.startswith(DECIDING)] == []


@pytest.mark.parametrize(
    ("case", "message"),
    [  # bash: "a . file cannot carry a subtitle track"; then the transcript's, twice
        ("attach-no-extension", "output needs an extension (it selects the container)"),
        ("burn-exists-bad-transcript", "output exists"),
        ("burn-image-bad-transcript", "the output must be a video to burn subtitles into"),
    ],
)
def test_the_options_refusal_comes_before_the_transcripts(
    case: str, message: str, clip: Path, existing: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The options' and the probe's refusals first, the transcript's after (bash: its order's)."""
    empty = clip.parent / "empty.srt"
    _ = empty.write_text("")
    argv = {
        "attach-no-extension": [
            "--add-subs",
            str(clip.parent / "s.srt"),
            "-o",
            str(clip.parent / "x"),
        ],
        "burn-exists-bad-transcript": ["--burn-subs", str(empty), "-o", str(existing)],
        "burn-image-bad-transcript": ["--burn-subs", str(empty), "-o", str(clip.parent / "x.png")],
    }[case]
    assert main(["convert", "-i", str(clip), *argv]) == 1
    assert message in capsys.readouterr().err


def test_the_font_measured_is_the_one_shipped(tmp_path: Path) -> None:
    """The fonts folder's Plex for the style's weight; None -- the lines estimated -- else."""
    _ = (tmp_path / FONT_FILES[False]).write_bytes(font({"a": 500}))
    _ = (tmp_path / FONT_FILES[True]).write_bytes(b"not a font")
    measured = font_metrics(str(tmp_path), Style())  # plain: the regular
    assert measured is not None
    assert measured.advances == {ord("a"): 500}
    assert font_metrics(str(tmp_path), Style("chunk-word")) is None  # the bold: unreadable
    assert font_metrics("", Style()) is None  # no fonts handed to libass
    assert font_metrics(str(tmp_path / "elsewhere"), Style()) is None  # no file there
    # another font: libass finds it, ffman cannot measure it; Plex in any case, as libass matches
    assert font_metrics(str(tmp_path), Style(font="DejaVu Sans")) is None
    assert font_metrics(str(tmp_path), Style(font="ibm plex sans")) is not None


@pytest.fixture
def youtube_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """FFMAN_NORMALIZE_HOME with YouTube's two presets: enough for a --dry-run."""
    home = tmp_path / "home"
    presets = home / "ffmpeg-normalize" / "presets"
    presets.mkdir(parents=True)
    for preset in ("youtube-aac", "youtube-aac-native"):
        _ = (presets / f"{preset}.json").write_text("{}")
    monkeypatch.setenv("FFMAN_NORMALIZE_HOME", str(home))
    return home


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
def test_youtube_notes_a_tag_mp4_holds_not(
    compliant: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tags = tmp_path / "m.ffmeta"
    _ = tags.write_text(";FFMETADATA1\ntitle=T\nMOOD=calm\n")
    argv = [
        "convert",
        "-i",
        str(compliant),
        "-p",
        "yt",
        "-o",
        str(tmp_path / "up.mp4"),
        "--metadata",
        str(tags),
        "--dry-run",
    ]
    assert main(argv) == 0
    assert "ffman: the tags MOOD: a .mp4 holds them not: left out\n" in capsys.readouterr().err


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
@pytest.mark.heavy
def test_youtube_carries_subtitles(
    compliant: Path,
    ffmpeg: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    srt = tmp_path / "s.srt"
    _ = srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nHi\n")
    subbed = tmp_path / "subbed.mkv"
    _ = tool(
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(compliant),
        "-i",
        str(srt),
        "-map",
        "0",
        "-map",
        "1",
        "-c",
        "copy",
        str(subbed),
    )
    assert (
        main(
            ["convert", "-i", str(subbed), "-p", "yt", "-o", str(tmp_path / "up.mp4"), "--dry-run"]
        )
        == 0
    )
    said = capsys.readouterr()
    assert "-map 0:s:0 -c:s:0 mov_text" in said.out  # the final pass, as every flow (3.12)
    assert "ffman: subtitle track 1: subrip converted to mov_text\n" in said.err


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
def test_youtube_notes_attachments_mp4_holds_not(
    compliant: Path,
    ffmpeg: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    font = tmp_path / "f.ttf"
    _ = font.write_bytes(b"\x00\x01an attachment's bytes")
    attached = tmp_path / "attached.mkv"
    _ = tool(
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(compliant),
        "-attach",
        str(font),
        "-metadata:s:t:0",
        "mimetype=font/ttf",
        "-map",
        "0",
        "-c",
        "copy",
        str(attached),
    )
    assert (
        main(
            [
                "convert",
                "-i",
                str(attached),
                "-p",
                "yt",
                "-o",
                str(tmp_path / "up.mp4"),
                "--dry-run",
            ]
        )
        == 0
    )
    assert (
        "ffman: attachments are not carried into .mp4 (another container family)\n"
        in capsys.readouterr().err
    )


@pytest.mark.usefixtures("youtube_home")  # FFMAN_NORMALIZE_HOME set
def test_youtube_keeps_a_cover(
    compliant: Path, ffmpeg: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    png = tmp_path / "c.png"
    _ = tool(
        ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=red:s=16x16", "-frames:v", "1", str(png)
    )
    covered = tmp_path / "covered.mp4"
    maps = ["-map", "0", "-map", "1", "-c", "copy", "-disposition:v:1", "attached_pic"]
    _ = tool(ffmpeg, "-v", "error", "-i", str(compliant), "-i", str(png), *maps, str(covered))
    assert (
        main(
            ["convert", "-i", str(covered), "-p", "yt", "-o", str(tmp_path / "up.mp4"), "--dry-run"]
        )
        == 0
    )
    said = capsys.readouterr()
    assert (
        "-map 0:v:1 -c:v:1 copy -disposition:v:1 attached_pic" in said.out
    )  # the picture's options v:0 alone
    assert "the cover" not in said.err
