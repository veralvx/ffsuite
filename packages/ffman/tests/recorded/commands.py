"""The jobs' commands: every tool a job asks, in order, what it writes for one and says itself.

ffman's own ``main``, whole; its tools stood in for (``_Tools``): each answers as the case has it,
so no case needs ffmpeg, and one can meet an ffmpeg that refuses. That ffmpeg takes these commands is
the suite's to prove; its answers' shapes are held to the real tools' by ``fixtures/probe`` and the
tests that run them.
"""

import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import tempfile
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from fractions import Fraction
from functools import partial
from importlib import resources
from pathlib import Path
from typing import Final, Self, cast, override
from unittest import mock

from ffman.cli import main
from tests.support import heif

type Json = dict[str, object]

V: Final[Json] = {
    "codec_name": "h264",
    "codec_type": "video",
    "width": 320,
    "height": 180,
    "sample_aspect_ratio": "1:1",
    "pix_fmt": "yuv420p",
    "field_order": "progressive",
    "r_frame_rate": "25/1",
    "avg_frame_rate": "25/1",
    "time_base": "1/12800",
    "duration": "8.000000",
}
A: Final[Json] = {
    "codec_name": "aac",
    "profile": "LC",
    "codec_type": "audio",
    "sample_rate": "48000",
    "channels": 2,
}
OPUS: Final[Json] = A | {"codec_name": "opus", "profile": "unknown"}
FLAC: Final[Json] = A | {"codec_name": "flac"}


def _subtitle(codec: str, **tags: str) -> Json:
    return {"codec_name": codec, "codec_type": "subtitle", "tags": tags}


def _attachment(filename: str) -> Json:
    return {"codec_type": "attachment", "tags": {"filename": filename}}


def _cover(codec: str, width: int, height: int) -> Json:
    disposition = {"attached_pic": 1}
    size = {"width": width, "height": height}
    return {"codec_name": codec, "codec_type": "video", "disposition": disposition, **size}


PQ: Final[Json] = {
    "pix_fmt": "yuv420p10le",
    "color_range": "tv",
    "color_space": "bt2020nc",
    "color_primaries": "bt2020",
    "color_transfer": "smpte2084",
}
CLEAR: Final[Json] = V | {"codec_name": "ffv1", "pix_fmt": "yuva444p12le"}
FOLDED: Final[Json] = V | {"codec_name": "vp9", "pix_fmt": "yuva420p"}  # what a VP9 holds clear


def _rated(rate: str) -> Json:
    return V | {"r_frame_rate": rate, "avg_frame_rate": rate}


TAGS: Final = {"title": "A Title", "MOOD": "calm", "major_brand": "isom", "encoder": "Lavf"}
# each source: its streams, its format's tags
MEDIA: Final[dict[str, tuple[list[Json], dict[str, str]]]] = {
    "v.mp4": ([V, A], {}),
    "mute.mp4": ([V], {}),
    "tagged.mp4": ([V, A], TAGS),
    "dated.mp4": ([V, A], {"creation_time": "2001-02-03T11:59:58"}),
    "film.mp4": ([V | {"avg_frame_rate": "24000/1001"}, A], {}),
    "coverless.mkv": ([V, A, _cover("png", 32, 32) | {"codec_name": None}], {}),
    "v.webm": ([V | {"codec_name": "vp9"}, OPUS], {}),
    "hevc.mov": ([V | {"codec_name": "hevc"}, A], {}),
    "shaped.mkv": ([V | {"sample_aspect_ratio": "427:320"}, A], {}),
    "wide.mkv": ([V | {"sample_aspect_ratio": "4:3", "codec_name": "ffv1"}, FLAC], {}),
    "inter.mp4": ([V | {"field_order": "tt"}, A | {"channels": 6}], {}),
    "subs.mkv": (
        [
            V,
            A,
            _subtitle("subrip", language="eng", title="Full"),
            _subtitle("hdmv_pgs_subtitle", language="por"),
            _subtitle("subrip"),
            _attachment("f.ttf"),
        ],
        {},
    ),
    "covers.mkv": ([V, A, _cover("png", 64, 32), _cover("mjpeg", 32, 32)], {}),
    "square.mp4": ([V, A, _cover("mjpeg", 32, 32)], {}),
    "gifcover.mp4": ([V, A, _cover("gif", 32, 32)], {}),
    "described.mkv": (
        [V, A, _attachment("bad.cue"), _attachment("tags.ffmeta"), _attachment("more.ffmeta")],
        TAGS,
    ),
    "a.flac": ([FLAC], TAGS),
    "chapters.flac": ([FLAC], {}),
    "malformed.flac": ([FLAC], {}),
    # Matroska by its streams, another container by its name
    "misnamed.mp4": ([V, A, _attachment("f.ttf"), _cover("png", 64, 32)], {}),
    "unformatted.mp4": ([V | {"pix_fmt": None}, A], {}),
    "uncoded.mp4": ([V | {"codec_name": None}, A], {}),
    "annotated.mkv": (
        [V, A, *map(_attachment, ("f.ttf", "tags.ffmeta", "bad.cue", "more.ffmeta"))],
        {},
    ),
    "sheet.mkv": ([V, A, _attachment("album.cue")], {}),
    "bound.mkv": ([V, A, _attachment("f.ttf"), _cover("png", 64, 32)], {}),
    "implied.mkv": ([A], {}),
    "gapped.mkv": ([A], {}),
    "endless.mkv": ([A], {}),
    "longer.mkv": ([V | {"duration": "16.0"}, A], {}),
    "unheard.mkv": ([V, A | {"channels": None}], {}),
    "timed.mkv": ([V | {"duration": "16.0"}, A], {}),
    "untimed.mkv": ([V | {"duration": None}, A], {}),
    "unrated.mkv": ([V | {"r_frame_rate": "0/0", "avg_frame_rate": "0/0"}, A], {}),
    "unsized.mkv": ([V | {"width": None}, A], {}),
    "a.m4a": ([A, _cover("png", 32, 32)], {}),
    # what a picture holds
    "pq.mkv": ([V | PQ, A], {}),
    "hlg.mkv": ([V | PQ | {"color_transfer": "arib-std-b67"}, A], {}),
    "ictcp.mkv": ([V | PQ | {"color_space": "ictcp"}, A], {}),
    "cl.mkv": ([CLEAR | {"color_range": "tv", "color_space": "bt2020c"}, A], {}),
    "clear.mkv": ([CLEAR | {"color_range": "pc", "color_space": "bt709"}, A], {}),
    "clear-unsaid.mkv": ([CLEAR, A], {}),
    "clear-reserved.mkv": ([CLEAR | {"color_space": "reserved"}, A], {}),
    "clear-rgb.mkv": ([CLEAR | {"pix_fmt": "gbrap", "color_space": "gbr"}, A], {}),
    "clear.webm": ([FOLDED, OPUS], {}),
    "clear-444.mkv": ([CLEAR | {"pix_fmt": "yuva444p"}, A], {}),
    "full.mkv": ([V | {"codec_name": "ffv1", "color_range": "pc"}, A], {}),
    "marked.mkv": (
        [
            V | {"disposition": {"default": 1, "forced": 1}, "tags": {"title": "The picture"}},
            A | {"index": 1},
        ],
        {},
    ),
    "phone.mov": (  # filmed at 11:59:58 where it was, eight hours ahead of UTC
        [V | {"width": 1080, "height": 2400}, A],
        {
            "creation_time": "2001-02-03T03:59:58.000000Z",
            "com.apple.quicktime.creationdate": "2001-02-03T11:59:58+0800",
        },
    ),
    "raw-slow.h264": ([V | {"duration": None, "r_frame_rate": "30/1"}], {}),
    "begun.mkv": ([V | {"start_time": "1.500000"}, A], {}),
    "raw.h264": ([V | {"duration": None}], {}),
    "raw-unbased.h264": ([V | {"duration": None, "r_frame_rate": "0/0"}], {}),
    "raw-unrated.h264": ([_rated("0/0") | {"duration": None}], {}),
    "fast.mp4": ([_rated("60/1"), A], {}),
    "fastest.mp4": ([_rated("50/1"), A], {}),
    "odd-wide.mp4": ([V | {"width": 321}, A], {}),
    "odd-tall.mp4": ([V | {"height": 183}, A], {}),
    "dot.png": ([V | {"codec_name": "png", "pix_fmt": "rgb24", "width": 1, "height": 1}], {}),
    "timecoded.mp4": (
        [V, A, {"codec_type": "data", "codec_name": "bin_data", "codec_tag_string": "gpmd"}],
        {},
    ),
    "a-second.webm": ([V, OPUS | {"index": 2}], {}),
    "reserved.png": (
        [
            V
            | {"codec_name": "png", "pix_fmt": "rgb24"}
            | dict.fromkeys(("color_primaries", "color_transfer", "color_space"), "reserved")
        ],
        {},
    ),
    "grey.png": ([V | {"codec_name": "png", "pix_fmt": "gray"}], {}),
    "clear-420.mkv": ([CLEAR | {"pix_fmt": "yuva420p"}, A], {}),
    "clear-420-10.mkv": ([CLEAR | {"pix_fmt": "yuva420p10le"}, A], {}),
    "clear.jxl": ([V | {"codec_name": "jpegxl", "pix_fmt": "rgba"}], {}),
    "clear-odd.mkv": ([CLEAR | {"pix_fmt": "yuva420p", "width": 321, "height": 181}, A], {}),
    "clear-422.mkv": ([CLEAR | {"pix_fmt": "yuva422p", "width": 321, "height": 181}, A], {}),
    "clear.png": ([V | {"codec_name": "png", "pix_fmt": "rgba"}], {}),
    "p.png": ([V | {"codec_name": "png", "pix_fmt": "rgb24"}], {}),
    "g.gif": ([V | {"codec_name": "gif", "pix_fmt": "bgra"}], {}),
}
# an AVIF of two tiles, turned, the alpha of the whole a stream of its own; and the whole's profile,
# which its tiles have not
_TILES: Final = V | {"codec_name": "av1", "width": 160, "color_range": "pc"}
MEDIA["tiled.avif"] = MEDIA["tiled.mp4"] = (
    [
        *(_TILES | {"index": n, "id": hex(n + 2)} for n in range(2)),
        _TILES | {"index": 2, "id": "0x4", "width": 320, "pix_fmt": "gray"},
    ],
    {"major_brand": "avif"},
)
_LAID: Final = [{"stream_index": n, "tile_horizontal_offset": 160 * n} for n in range(2)]
_WHOLE: Final = {"width": 320, "height": 180, "coded_width": 320, "coded_height": 180}
_GROUP: Final[Json] = {
    "id": "0x1",
    "streams": [{"index": 0}, {"index": 1}],
    "components": [_WHOLE | {"subcomponents": _LAID}],
}
GROUPS: Final[dict[str, list[Json]]] = {"tiled.avif": [_GROUP], "tiled.mp4": [_GROUP]}
UNTIMED: Final = {
    "timed.mkv",
    "untimed.mkv",
    "endless.mkv",
    "raw.h264",
    "raw-slow.h264",
    "raw-unbased.h264",
    "raw-unrated.h264",
}  # their format's duration unknown
FFMETA: Final = (
    ";FFMETADATA1\ntitle=Applied\nMOOD=calm\n[STREAM]\ntitle=s\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=3000\ntitle=One\n"
    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=3000\nEND=7999\ntitle=Two\n"
)


def _chapters(*spans: tuple[int, int]) -> list[Json]:
    return [
        {"time_base": "1/10000", "start": a, "end": b, "tags": {"title": "T"}} for a, b in spans
    ]


# a source's chapters: an end is implied by the next's start, by the media's
# end (8 s) to under a ms; else it says more
CHAPTERS: Final = {
    "tagged.mp4": _chapters((0, 30000), (30000, 79990)),
    "implied.mkv": _chapters((0, 30000), (30000, 79991)),
    "gapped.mkv": _chapters((0, 29999), (30000, 80000)),
    "endless.mkv": _chapters((0, 30000), (30000, 80000)),
}
SHEET: Final = (
    'TITLE "Album"\nFILE "a.flac" WAVE\n  TRACK 01 AUDIO\n    TITLE "One"\n    INDEX 01 00:00:00\n'
)
STYLED: Final = (
    "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
    + "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    + "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,styled\n"
)
CUES: Final = (
    "1\n00:00:01,000 --> 00:00:02,000\nHello there\n\n2\n00:00:03,000 --> 00:00:04,000\nyou\n"
)


def _worded(*sentences: str) -> bytes:
    """WhisperX's JSON: a sentence a second, its words timed across it."""
    segments: list[Json] = []
    for k, text in enumerate(sentences):
        held = text.split()
        step = 1 / len(held)
        words = [
            {"word": word, "start": k + step * i, "end": k + step * (i + 1)}
            for i, word in enumerate(held)
        ]
        segments.append({"start": k, "end": k + 1, "text": text, "words": words})
    return json.dumps({"segments": segments}).encode()


def _flac(*blocks: tuple[int, bytes]) -> bytes:
    """A FLAC's metadata: its STREAMINFO, then ``blocks``, the last flagged."""
    held = [(0, bytes(34)), *blocks]
    flags = [kind | (0x80 if k == len(held) - 1 else 0) for k, (kind, _) in enumerate(held)]
    return b"fLaC" + b"".join(
        bytes([flag]) + len(body).to_bytes(3, "big") + body
        for flag, (_, body) in zip(flags, held, strict=True)
    )


def _comments(*texts: str) -> tuple[int, bytes]:
    encoded = [text.encode() for text in texts]
    listed = b"".join(len(text).to_bytes(4, "little") + text for text in encoded)
    return 4, bytes(4) + len(encoded).to_bytes(4, "little") + listed


FILES: Final[dict[str, bytes]] = {
    "a.flac": _flac((5, b"a cue sheet")),
    "chapters.flac": _flac(
        _comments("TITLE=T", "CHAPTER001=00:00:00.000", "CHAPTER001NAME=One", "chapter002=00:00:04.000")
    ),
    "malformed.flac": _flac(_comments("CHAPTER001=never", "CHAPTER001NAME=One")),
    "tags.ffmeta": FFMETA.encode(),
    "album.cue": SHEET.encode(),
    "two.cue": (SHEET + 'FILE "b.flac" WAVE\n  TRACK 02 AUDIO\n    INDEX 01 00:00:00\n').encode(),
    "bad.cue": b"nonsense",
    "cues.srt": CUES.encode(),
    "nul.srt": CUES.replace("you", "y\0u").encode(),
    "late.srt": CUES.replace("00:00:04", "00:00:14").encode(),
    "words.json": _worded("Hello there", "you"),
    "fifth.json": _worded("Hello there", "you", "and", "me", "too"),
    "sixth.json": _worded("Hello there", "you", "and", "me", "too", "yes"),
    "long.json": _worded("Illicit willful illiterate fillings " * 8),
    "latin.ffmeta": ";FFMETADATA1\ntitle=Caf\xe9\n".encode("latin-1"),
    "styled.ass": STYLED.encode(),
    "exists.mp4": b"",
    "tiled.mp4": heif.heif(
        [
            heif.Item(1, (heif.sized(320, 180), heif.profile(b"icc"), heif.irot(1)), kind=b"grid"),
            heif.Item(4, (heif.sized(320, 180), heif.aux())),
        ],
        [(b"auxl", 4, (1,))],
    ),
}  # fmt: skip
FILES["tiled.avif"] = FILES["tiled.mp4"]
ATTACHED: Final = {  # by the source and the attachment's index, as ffmpeg dumps it
    "described.mkv": ("bad.cue", "tags.ffmeta", "tags.ffmeta"),
    "annotated.mkv": ("", "tags.ffmeta", "bad.cue", "tags.ffmeta"),
    "sheet.mkv": ("album.cue",),
}
ENCODERS: Final = (
    "libx264", "libx265", "libvpx-vp9", "libsvtav1", "libaom-av1", "ffv1", "png", "mjpeg", "libwebp",
    "aac", "libfdk_aac", "libopus", "flac", "alac", "libmp3lame", "libvorbis", "pcm_s16le", "pcm_s24le",
)  # fmt: skip
_BAR: Final = "frame:0\nlavfi.cropdetect.y1=0\nlavfi.cropdetect.y2={row}\n"


@dataclass(frozen=True, slots=True)
class _Job:
    """A case: ffman's arguments, and what its tools answer that is not an ordinary yes."""

    args: tuple[str, ...]
    refused: tuple[str, ...] = ()  # an ffmpeg command holding one of these fails
    silently: bool = False  # and says nothing
    tools: tuple[str, ...] = ("ffmpeg", "ffprobe", "metaflac", "oxipng", "jpegoptim", "gifsicle")
    env: dict[str, str] = field(default_factory=dict[str, str])
    cores: int = 4
    lost: tuple[str, ...] = ()  # tags the output holds not
    cuts: tuple[str, ...] = ()  # scene cuts' times
    varying: bool = False  # the frames come half as often from 1 s on
    rows: tuple[int, ...] = ()  # each sample's lowest row with picture (a bar under it)
    packets: str = "N/A\n" * 200  # a picture's times: a raw stream's has none
    zipped: bool = False  # ffman held in a zip: its folders copied out for the tools


@dataclass(slots=True)
class _Tools:
    """The tools, stood in for: each command told, its work files too, and answered."""

    job: _Job
    told: io.StringIO
    work: Path
    seen: dict[str, str] = field(default_factory=dict[str, str])
    sampled: int = 0

    def __call__(self, argv: Sequence[str], *, capture: bool) -> subprocess.CompletedProcess[str]:
        _ = self.told.write(f"{'?' if capture else '$'} {shlex.join(argv)}\n")
        self._inputs(argv)
        line = " ".join(argv)
        refused = argv[0] != "ffprobe" and any(part in line for part in self.job.refused)
        if refused:
            said = "\n" if self.job.silently else "\n  refused by the case\nthen more\n"
            return subprocess.CompletedProcess(argv, 1, "", said)
        return subprocess.CompletedProcess(argv, 0, self._answer(argv, line), "")

    def _inputs(self, argv: Sequence[str]) -> None:
        """The text ffman wrote for this command, once: metadata, subtitles, a sheet."""
        line = " ".join(argv)
        for path in sorted(self.work.glob("ffman.*/*")):
            if path.suffix in {".ass", ".cue", ".ffmeta", ".srt", ".txt"} and path.name in line:
                text = path.read_text(encoding="utf-8")
                if self.seen.get(path.name) != text:
                    self.seen[path.name] = text
                    _ = self.told.writelines(f"| {held}\n" for held in text.splitlines())

    def _answer(self, argv: Sequence[str], line: str) -> str:
        """What the tool prints; the file it makes, made."""
        last = argv[-1]
        out = ""
        if argv[0] == "ffprobe":
            out = self._probed(argv)
        elif argv[0] == "metaflac":
            out = SHEET
        elif last == "-encoders":
            out = "".join(f" V....D {name}  a name\n" for name in ENCODERS)
        elif "scdet" in line:
            out = self._scored(line)
        elif "cropdetect" in line:
            row, self.sampled = self.sampled, self.sampled + 1
            out = _BAR.format(row=self.job.rows[row]) if row < len(self.job.rows) else ""
        else:
            self._make(argv)
        return out

    def _scored(self, line: str) -> str:
        """Each frame of 8 s, scored as scdet and metadata print it."""
        held = next(name for name in MEDIA if f"file:{name}" in line)
        rate = Fraction(str(MEDIA[held][0][0]["avg_frame_rate"]))
        times = [n / rate for n in range(int(8 * rate))]
        if self.job.varying:
            times = [max(at, 2 * at - 1) for at in times]
        cuts = {next(at for at in times if at >= Fraction(cut)) for cut in self.job.cuts}
        begins = Fraction(str(MEDIA[held][0][0].get("start_time", 0)))
        told = "frame:{:<4}  pts:{:<7} pts_time:{:.6f}\nlavfi.scd.score={}\n"
        scored = ("12.500" if at in cuts else "0.125" for at in times)
        return "".join(
            told.format(n, round((begins + at) * 60000), float(begins + at), score)
            for n, (at, score) in enumerate(zip(times, scored, strict=True))
        )

    @staticmethod
    def _make(argv: Sequence[str]) -> None:
        dumped = next((arg for arg in argv if arg.startswith("-dump_attachment")), None)
        if dumped is not None:
            into = Path(argv[argv.index(dumped) + 1])
            held = ATTACHED[argv[-1].removeprefix("file:")]
            _ = into.write_bytes(FILES[held[int(dumped.rpartition(":")[2])]])
        elif Path(argv[-1]).is_absolute() or ".ffman." in argv[-1]:
            _ = Path(argv[-1]).write_bytes(b"made")

    def _probed(self, argv: Sequence[str]) -> str:
        if "format_tags:stream_tags" in argv:  # the trial's: every tag, but those the case loses
            held = {"TITLE": "A Title", "mood": "calm"}
            tags = {name: v for name, v in held.items() if name.lower() not in self.job.lost}
            return json.dumps({"streams": [{"tags": tags}], "format": {"tags": tags}})
        if "packet=pts_time" in argv:
            return self.job.packets
        name = Path(argv[-1].removeprefix("file:")).name
        streams, tags = MEDIA[name]
        duration = {} if name in UNTIMED else {"duration": "8.000000"}
        chapters = CHAPTERS.get(name, [])
        shape = {**duration, "tags": tags}
        groups = {"stream_groups": GROUPS[name]} if name in GROUPS else {}
        return json.dumps({"streams": streams, **groups, "chapters": chapters, "format": shape})


class _Noon(datetime):
    """The wall clock, stopped."""

    @classmethod
    @override
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls(2021, 3, 4, 12, 0, 5, tzinfo=tz)


def _world(folder: Path, job: _Job) -> dict[str, str]:
    """The sources, the fonts and the tools' names in ``folder``; the environment they make."""
    for name in MEDIA:
        _ = (folder / name).write_bytes(b"")
    for name, data in FILES.items():
        _ = (folder / name).write_bytes(data)
    for made in ("bin", "none", "work"):
        (folder / made).mkdir()
    with resources.as_file(resources.files("ffman")) as package:
        (folder / "ffman").symlink_to(package)
        (folder / "fonts").symlink_to(package / "fonts")
    for tool in job.tools:
        path = folder / "bin" / tool
        path.touch()
        path.chmod(0o755)
    return {
        "PATH": str(folder / "bin"),
        "TMPDIR": str(folder / "work"),
        "FFMAN_FONTS_DIR": "fonts",
        **job.env,
    }


def _package(folder: Path) -> zipfile.Path:
    """ffman's fonts and presets as a zip of it holds them."""
    own = Path(str(resources.files("ffman")))
    with zipfile.ZipFile(folder / "ffman.zip", "w") as held:
        for name in ("fonts", "normalize"):
            for file in sorted((own / name).rglob("*.*")):
                held.write(file, Path("ffman") / file.relative_to(own))
    return zipfile.Path(folder / "ffman.zip", "ffman/")


def _named(text: str, folder: Path) -> str:
    """The paths of this run, by name."""
    text = re.sub(re.escape(str(folder)) + r"/work/ffman\.\w{8}", "$WORK", text)
    text = re.sub(re.escape(str(folder)) + r"/work/ffman-trial\.\w{8}", "$TRIAL", text)
    text = re.sub(r"\.ffman\.\w{8}\.", ".ffman.PARTIAL.", text)
    return text.replace(f"{folder}/ffman/", "$FFMAN/").replace(str(folder), "$HERE")


def _run(job: _Job) -> str:
    told = io.StringIO()
    # each path plain, as no TMPDIR's or checkout's need be: quoted, it would be told as it is
    with tempfile.TemporaryDirectory(dir="/tmp") as made:
        folder = Path(made).resolve()
        env = _world(folder, job)
        package = _package(folder) if job.zipped else folder / "ffman"
        with (
            contextlib.chdir(folder),
            contextlib.redirect_stdout(told),
            contextlib.redirect_stderr(told),
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch("ffman.media.run._child", _Tools(job, told, folder / "work")),
            mock.patch("ffman.media.run.cores", return_value=job.cores),
            mock.patch("ffman.jobs.convert.passes.datetime", _Noon),
            mock.patch("importlib.resources.files", return_value=package),
            mock.patch("tempfile.tempdir", env["TMPDIR"]),
        ):
            status = main(["convert", *job.args])
        return _named(told.getvalue(), folder) + f"exit {status}\n"


def _j(*args: str, **answers: object) -> _Job:
    make = cast("Callable[..., _Job]", _Job)  # its fields, by name
    return make(args, **answers)


SMALL: Final = ("-w", "160")
JOBS: Final[dict[str, _Job]] = {
    # a remux: each stream as it is, or as asked
    "remux": _j("-i", "v.mp4", "-o", "x.mkv"),
    "remux-same": _j("-i", "v.mp4", "-o", "x.mp4", "--audio-codec", "flac"),
    "remux-dry": _j("-i", "v.mp4", "-o", "out/x.mkv", "--dry-run"),
    "remux-lossless": _j("-i", "v.mp4", "-o", "x.mkv", "--video-codec", "ffv1"),
    "remux-lossless-threads": _j("-i", "v.mp4", "-o", "x.mkv", "--video-codec", "ffv1", cores=32),
    "remux-many": _j("-i", "subs.mkv", "-o", "x.mp4", refused=("-map 0:s:1",)),
    "remux-converted": _j(
        "-i",
        "subs.mkv",
        "-o",
        "x.webm",
        "--video-codec",
        "vp9",
        "--audio-codec",
        "opus",
        refused=("-c:s copy", "-c:s mov_text", "-map 0:s:1"),
    ),
    "remux-carried": _j("-i", "subs.mkv", "-o", "x.mka"),
    "remux-picture-refused": _j("-i", "v.mp4", "-o", "x.webm", refused=("0:V?",)),
    "remux-codec-refused": _j(
        "-i", "v.mp4", "-o", "x.webm", "--video-codec", "h264", refused=("0:V?",)
    ),
    "remux-sound-refused": _j("-i", "v.mp4", "-o", "x.webm", refused=("0:a?",)),
    "remux-together-refused": _j("-i", "v.mp4", "-o", "x.webm", refused=("0:V? -c:v copy -map",)),
    "remux-failed": _j("-i", "v.mp4", "-o", "x.mkv", refused=("-stats",)),
    "remux-to-flac": _j("-i", "v.mp4", "-o", "x.flac", "--audio-codec", "flac"),
    "remux-to-flac-picture": _j("-i", "v.mp4", "-o", "x.flac", "--video-codec", "h264"),
    "remux-no-encoder-tools": _j("-i", "v.mp4", "-o", "x.mkv", tools=("ffmpeg",)),
    "remux-in-place": _j("-i", "v.mp4", "--in-place", "--audio-codec", "flac"),
    "remux-exists": _j("-i", "v.webm", "-o", "exists.mp4"),
    "remux-exists-over": _j("-i", "v.webm", "-o", "exists.mp4", "-y"),
    "remux-to-an-image": _j("-i", "v.mp4", "-o", "x.jpg", "--audio-codec", "flac"),
    "remux-misnamed": _j("-i", "misnamed.mp4", "-o", "x.mkv"),
    "remux-misnamed-within": _j("-i", "misnamed.mp4", "-o", "x.mp4", "--audio-codec", "flac"),
    "remux-to-gif": _j("-i", "v.mp4", "-o", "x.gif", "--audio-codec", "flac"),
    "remux-aac": _j("-i", "v.webm", "-o", "x.mp4", "--audio-codec", "aac"),
    "remux-six-channels": _j("-i", "inter.mp4", "-o", "x.mkv", "--audio-codec", "opus"),
    "remux-unknown-channels": _j("-i", "unheard.mkv", "-o", "x.mka", "--audio-codec", "opus"),
    "remux-asked-refused": _j(
        "-i", "v.mp4", "-o", "x.webm", "--video-codec", "h265", refused=("0:V?",)
    ),
    "remux-asked-sound-refused": _j(
        "-i", "v.mp4", "-o", "x.webm", "--audio-codec", "flac", refused=("0:a?",)
    ),
    "remux-refused-silently": _j(
        "-i", "v.mp4", "-o", "x.webm", refused=("0:V? -c:v copy -map",), silently=True
    ),
    "remux-asked-refused-mp4": _j(
        "-i", "v.webm", "-o", "x.mp4", "--video-codec", "ffv1", refused=("0:V?",)
    ),
    "remux-uncoded-refused": _j("-i", "uncoded.mp4", "-o", "x.webm", refused=("0:V?",)),
    "remux-lossless-unsized": _j(
        "-i", "unsized.mkv", "-o", "x.mkv", "--video-codec", "ffv1", cores=32
    ),
    "remux-lossless-unseen": _j("-i", "a.m4a", "-o", "x.mka", "--video-codec", "ffv1"),
    "remux-lossless-unnamed": _j("-i", "a.m4a", "-o", "x.mka", "--lossless"),
    # covers
    "covers-attached": _j("-i", "covers.mkv", *SMALL, "-o", "x.mkv"),
    "covers-square": _j("-i", "square.mp4", "-o", "x.mkv"),
    "covers-gif": _j("-i", "gifcover.mp4", "-o", "x.mkv"),
    "covers-mov": _j("-i", "square.mp4", "-o", "x.mov"),
    "covers-copied": _j("-i", "covers.mkv", "-o", "x.mp4"),
    "covers-refused": _j("-i", "square.mp4", "-o", "x.webm", refused=("attached_pic",)),
    "covers-none-extracted": _j("-i", "square.mp4", "-o", "x.mkv", refused=("image2",)),
    "cover-uncoded": _j("-i", "coverless.mkv", "-o", "x.mka"),
    "covers-past-an-attachment": _j("-i", "bound.mkv", "-o", "x.mka"),
    # tags and chapters
    "tags": _j("-i", "tagged.mp4", "-o", "x.mkv"),
    "tags-lost": _j("-i", "tagged.mp4", "-o", "x.webm", lost=("mood",)),
    "tags-all-lost": _j("-i", "tagged.mp4", "-o", "x.webm", lost=("title", "mood")),
    "tags-ogg": _j("-i", "tagged.mp4", "-o", "x.ogg", "--audio-codec", "vorbis"),
    "chapters-flac": _j("-i", "chapters.flac", "-o", "x.opus", "--audio-codec", "opus"),
    "chapters-malformed": _j("-i", "malformed.flac", "-o", "x.ogg", "--audio-codec", "vorbis"),
    "chapters-implied": _j("-i", "implied.mkv", "-o", "x.ogg", "--audio-codec", "vorbis"),
    "chapters-gapped": _j("-i", "gapped.mkv", "-o", "x.ogg", "--audio-codec", "vorbis"),
    "chapters-endless": _j("-i", "endless.mkv", "-o", "x.ogg", "--audio-codec", "vorbis"),
    "metadata": _j("-i", "v.mp4", "-o", "x.mkv", "--metadata", "tags.ffmeta"),
    "metadata-flac": _j(
        "-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac", "--metadata", "tags.ffmeta"
    ),
    "metadata-cue": _j("-i", "a.flac", "-o", "x.mka", "--metadata", "album.cue"),
    "metadata-cue-of-two": _j("-i", "a.flac", "-o", "x.mka", "--metadata", "two.cue"),
    "metadata-not-one": _j("-i", "v.mp4", "-o", "x.mkv", "--metadata", "cues.srt"),
    "attached-metadata": _j("-i", "described.mkv", "-o", "x.mp4"),
    "attached-metadata-none": _j("-i", "described.mkv", "-o", "x.mp4", refused=("-dump_",)),
    "attached-metadata-carried": _j("-i", "described.mkv", "-o", "x.mka"),
    "cuesheet": _j("-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac"),
    "cuesheet-dry": _j("-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac", "--dry-run"),
    "cuesheet-unread": _j(
        "-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac", refused=("--export",)
    ),
    "cuesheet-unwritten": _j(
        "-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac", refused=("--import",)
    ),
    "cuesheet-no-metaflac": _j(
        "-i", "a.flac", "-o", "x.flac", "--audio-codec", "flac", tools=("ffmpeg", "ffprobe")
    ),
    "metadata-out": _j("-i", "tagged.mp4", "-o", "x.ffmeta"),
    "metadata-out-dry": _j("-i", "tagged.mp4", "-o", "x.cue", "--dry-run"),
    "metadata-out-exists": _j("-i", "tagged.mp4", "-o", "tags.ffmeta"),
    "metadata-out-exists-over": _j("-i", "tagged.mp4", "-o", "tags.ffmeta", "-y"),
    "metadata-out-vorbis": _j("-i", "tagged.mp4", "-o", "x.txt", "-p", "vorbiscomment"),
    "metadata-out-cue": _j("-i", "tagged.mp4", "-o", "x.cue"),
    "metadata-attached-kept": _j("-i", "described.mkv", "-o", "x.mka"),
    "metadata-attached-kept-resized": _j("-i", "described.mkv", *SMALL),
    "metadata-attached-kept-added-to": _j("-i", "described.mkv", "--add-subs", "cues.srt"),
    "metadata-to-a-cue": _j("-i", "tags.ffmeta", "-o", "x.cue"),
    "metadata-not-utf-8": _j("-i", "latin.ffmeta", "-o", "x.cue"),
    "metadata-malformed": _j("-i", "v.mp4", "-o", "x.mkv", "--metadata", "bad.cue"),
    "metadata-into-an-image": _j("-i", "v.mp4", *SMALL, "-o", "x.jpg", "--metadata", "tags.ffmeta"),
    # a resize
    "resize": _j("-i", "v.mp4", *SMALL),
    "resize-odd": _j("-i", "v.mp4", "-w", "161", "-a", "1:1"),
    "resize-blurred": _j("-i", "v.mp4", "-w", "108", "-a", "9:16", "-b", "-o", "x.mkv"),
    "resize-in-place": _j("-i", "v.mp4", *SMALL, "--in-place"),
    "resize-exists": _j("-i", "v.mp4", *SMALL, "-o", "exists.mp4"),
    "resize-exists-over": _j("-i", "v.mp4", *SMALL, "-o", "exists.mp4", "-y"),
    "resize-webm": _j("-i", "v.webm", *SMALL),
    "resize-hevc": _j("-i", "hevc.mov", *SMALL),
    "resize-wide": _j("-i", "wide.mkv", *SMALL),
    "resize-av1": _j("-i", "v.mp4", *SMALL, "--video-codec", "av1", "-o", "x.mkv"),
    "resize-tracks": _j("-i", "subs.mkv", *SMALL),
    "resize-tracks-mp4": _j("-i", "subs.mkv", *SMALL, "-o", "x.mp4", refused=("-map 0:s:1",)),
    "resize-cover": _j("-i", "covers.mkv", *SMALL, "-o", "x.mp4"),
    "resize-cover-attached": _j("-i", "covers.mkv", *SMALL),
    "resize-metadata": _j("-i", "tagged.mp4", *SMALL, "--metadata", "tags.ffmeta", "-o", "x.mkv"),
    "resize-described": _j("-i", "described.mkv", *SMALL, "-o", "x.mp4", lost=("mood",)),
    "resize-refused": _j("-i", "v.mp4", *SMALL, "-o", "x.webm", refused=("0:V?",)),
    "resize-threads": _j("-i", "v.mp4", *SMALL, cores=16),
    "resize-no-fdk": _j("-i", "v.mp4", *SMALL, "--audio-codec", "aac", env={"FFMAN_NO_FDK": "1"}),
    "resize-fdk": _j("-i", "v.mp4", *SMALL, "--audio-codec", "aac"),
    "resize-silent": _j("-i", "v.mp4", *SMALL, "--audio-codec", "none"),
    "png": _j("-i", "p.png", *SMALL),
    "png-unoptimised": _j("-i", "p.png", *SMALL, tools=("ffmpeg", "ffprobe")),
    "png-optimiser-failed": _j("-i", "p.png", *SMALL, refused=("oxipng",)),
    "still": _j("-i", "p.png", *SMALL, "-o", "x.jpg"),
    "gif": _j("-i", "v.mp4", *SMALL, "-o", "x.gif"),
    "gif-reversed": _j("-i", "v.mp4", *SMALL, "-o", "x.gif", "--loop-reverse"),
    "resize-tall": _j("-i", "v.mp4", "-H", "90"),
    "resize-past-an-attachment": _j("-i", "bound.mkv", *SMALL),
    "resize-misnamed": _j("-i", "misnamed.mp4", *SMALL, "-o", "x.mkv"),
    "metadata-attached-among-others": _j("-i", "annotated.mkv", *SMALL, "-o", "x.mp4"),
    "metadata-attached-sheet": _j("-i", "sheet.mkv", *SMALL, "-o", "x.mp4"),
    "resize-tags-ogg": _j("-i", "tagged.mp4", *SMALL, "-o", "x.ogv"),
    "resize-metadata-ogg": _j("-i", "v.mp4", *SMALL, "-o", "x.ogv", "--metadata", "tags.ffmeta"),
    "resize-sound-refused": _j("-i", "v.mp4", *SMALL, "-o", "x.webm", refused=("0:a?",)),
    "resize-asked-sound-refused": _j(
        "-i", "v.mp4", *SMALL, "-o", "x.webm", "--audio-codec", "flac", refused=("0:a?",)
    ),
    "resize-asked-refused": _j(
        "-i", "v.mp4", *SMALL, "-o", "x.webm", "--video-codec", "h265", refused=("0:V?",)
    ),
    "resize-copied-sound-refused": _j(
        "-i", "v.mp4", *SMALL, "-o", "x.webm", "--audio-codec", "copy", refused=("0:a?",)
    ),
    "resize-six-channels": _j("-i", "inter.mp4", *SMALL, "--audio-codec", "opus", "-o", "x.mkv"),
    "resize-unknown-channels": _j("-i", "unheard.mkv", *SMALL, "--audio-codec", "opus"),
    "resize-slices": _j("-i", "wide.mkv", *SMALL, cores=6),
    "resize-no-picture": _j("-i", "a.m4a", *SMALL),
    "resize-no-size": _j("-i", "unsized.mkv", *SMALL),
    # effects, and their passes
    "effects": _j("-i", "v.mp4", "--vfx", "blur", "--vfx", "vhs"),
    "effects-gif": _j("-i", "g.gif", "--vfx", "invert"),
    "dither": _j("-i", "v.mp4", "--vfx", "dither:8"),
    "mosh": _j("-i", "v.mp4", "--vfx", "datamosh", "--vfx", "invert", cuts=("1.5", "3.25")),
    "mosh-healed": _j("-i", "v.mp4", "--vfx", "datamosh:0.5", cuts=("1.5",)),
    "mosh-film": _j("-i", "film.mp4", "--vfx", "datamosh:0.5", cuts=("1.5",)),
    "mosh-uncut": _j("-i", "v.mp4", "--vfx", "datamosh", *SMALL),
    "mosh-dithered": _j(
        "-i",
        "v.mp4",
        "--vfx",
        "datamosh",
        "--vfx",
        "dither",
        "--vfx",
        "vhs",
        cuts=("1.5",),
        cores=32,
    ),
    "camcorder": _j("-i", "dated.mp4", "--vfx", "camcorder"),
    "camcorder-fonts": _j(
        "-i", "dated.mp4", "--vfx", "camcorder:time=01:02:03", env={"FFMAN_FONTS_DIR": "none"}
    ),
    "effects-resized": _j("-i", "v.mp4", "--vfx", "crt", *SMALL),
    "effects-format-unknown": _j("-i", "unformatted.mp4", "--vfx", "invert"),
    "resize-format-unknown": _j("-i", "unformatted.mp4", *SMALL),
    "dither-resized": _j("-i", "v.mp4", "--vfx", "dither:8", *SMALL),
    "mosh-dithered-resized": _j(
        "-i",
        "v.mp4",
        "--vfx",
        "blur",
        "--vfx",
        "datamosh",
        "--vfx",
        "dither",
        *SMALL,
        cuts=("1.5",),
    ),
    "mosh-varying": _j("-i", "v.mp4", "--vfx", "datamosh:0.5", cuts=("1.5",), varying=True),
    "mosh-overtaken": _j("-i", "v.mp4", "--vfx", "datamosh:1", cuts=("1.5", "2", "7.5")),
    "mosh-deep": _j("-i", "pq.mkv", "--vfx", "datamosh", cuts=("1.5",)),
    "mosh-shaped": _j("-i", "shaped.mkv", "--vfx", "datamosh", cuts=("1.5",)),
    "mosh-too-wide": _j("-i", "v.mp4", "-w", "8192", "-H", "180", "--vfx", "datamosh"),
    "burn-mosh-too-wide": _j(
        *("-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "8192", "-H", "180", "--vfx", "datamosh")
    ),
    "mosh-uncut-clear": _j(
        *("-i", "clear.mkv", "--vfx", "datamosh", "--vfx", "vhs", "--vfx", "dither"),
    ),
    "mosh-auto": _j("-i", "v.mp4", "--vfx", "datamosh:auto", cuts=("1.5",)),
    "camcorder-given": _j("-i", "dated.mp4", "--vfx", "camcorder:date=1999-12-31,time=23:59:58"),
    "camcorder-now": _j("-i", "v.mp4", "--vfx", "camcorder"),
    "effects-no-picture": _j("-i", "a.m4a", "--vfx", "invert"),
    # what a picture holds: its light, its transparency, its fields, its shape, its marks
    "effects-hdr": _j("-i", "pq.mkv", "--vfx", "camcorder", "--vfx", "halation"),
    "burn-hdr": _j("-i", "pq.mkv", "--burn-subs", "cues.srt", "--vfx", "camcorder"),
    "burn-hlg": _j("-i", "hlg.mkv", "--burn-subs", "cues.srt", "-w", "108", "-a", "9:16", "-b"),
    "burn-undrawn": _j("-i", "ictcp.mkv", "--burn-subs", "cues.srt", "--vfx", "camcorder", *SMALL),
    "burn-undrawn-clear": _j("-i", "cl.mkv", "--burn-subs", "cues.srt", "-o", "x.mkv"),
    "burn-interlaced-resized": _j("-i", "inter.mp4", "--burn-subs", "cues.srt", *SMALL),
    "burn-clear": _j(
        *("-i", "clear.mkv", "--burn-subs", "cues.srt", "--vfx", "camcorder", "-o", "x.mkv")
    ),
    "burn-clear-taped": _j(
        *("-i", "clear.mkv", "--burn-subs", "cues.srt", "--vfx", "camcorder"),
        *("--vfx", "vhs", "-o", "x.mkv"),
    ),
    "burn-clear-unsaid": _j("-i", "clear-unsaid.mkv", "--burn-subs", "cues.srt"),
    "burn-clear-reserved": _j("-i", "clear-reserved.mkv", "--burn-subs", "cues.srt"),
    "burn-clear-rgb": _j("-i", "clear-rgb.mkv", "--burn-subs", "cues.srt", "--vfx", "invert"),
    "burn-clear-420": _j("-i", "clear-420.mkv", "--burn-subs", "cues.srt"),
    "burn-clear-420-10": _j("-i", "clear-420-10.mkv", "--burn-subs", "cues.srt"),
    "burn-tiled": _j("-i", "tiled.mp4", "--burn-subs", "cues.srt", "-o", "x.mp4"),
    "resize-tiled": _j("-i", "tiled.avif", *SMALL, "-o", "x.png"),
    "dither-tiled": _j("-i", "tiled.avif", "--vfx", "dither", "-o", "x.png"),
    "stamp-clear-png": _j(
        "-i", "clear.png", "--vfx", "camcorder:date=1999-12-31,time=23:59:58", "-o", "x.png"
    ),
    "invert-clear-jxl": _j(
        "-i", "clear.jxl", "--vfx", "invert", "--video-codec", "ffv1", "-o", "x.mkv"
    ),
    "remux-clear-jxl": _j("-i", "clear.jxl", "--video-codec", "ffv1", "-o", "x.mkv"),
    "burn-clear-odd": _j("-i", "clear-odd.mkv", "--burn-subs", "cues.srt"),
    "burn-clear-422": _j("-i", "clear-422.mkv", "--burn-subs", "cues.srt"),
    "burn-unsquare": _j("-i", "wide.mkv", "--burn-subs", "cues.srt", "--vfx", "camcorder"),
    "resize-clear-webm": _j("-i", "clear.webm", *SMALL),
    "resize-clear-lost": _j("-i", "clear-444.mkv", *SMALL, "--video-codec", "vp9", "-o", "x.webm"),
    "resize-full": _j("-i", "full.mkv", *SMALL),
    "resize-marked": _j("-i", "marked.mkv", *SMALL),
    "resize-too-thin": _j("-i", "v.mp4", "-w", "2", "-H", "180"),
    "resize-too-thin-stretched": _j(
        *("-i", "v.mp4", "-w", "2", "-H", "180", "--resize-mode", "stretch")
    ),
    "burn-too-thin": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "2", "-H", "180"),
    "burn-too-thin-stretched": _j(
        *("-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "2", "-H", "180"),
        *("--resize-mode", "stretch"),
    ),
    "remux-clear-webm": _j("-i", "clear.webm", "-o", "x.webm", "--video-codec", "vp9", "-y"),
    "remux-mute": _j("-i", "mute.mp4", "-o", "x.mkv", "--audio-codec", "aac"),
    "remux-data": _j("-i", "timecoded.mp4", "-o", "x.mov"),
    "add-data": _j("-i", "timecoded.mp4", "--add-subs", "cues.srt"),
    "mosh-clear": _j(
        *("-i", "clear.mkv", "--vfx", "datamosh", "--video-codec", "h264", "-o", "x.mkv"),
        cuts=("1.5",),
    ),
    "mosh-begun-late": _j("-i", "begun.mkv", "--vfx", "datamosh", cuts=("1.5",)),
    "mosh-gif": _j("-i", "v.mp4", "--vfx", "datamosh", "-o", "x.gif", cuts=("1.5",)),
    "mosh-clear-gif": _j("-i", "clear.mkv", "--vfx", "datamosh", "-o", "x.gif", cuts=("1.5",)),
    "mosh-gif-fastest": _j("-i", "fastest.mp4", "--vfx", "datamosh", "-o", "x.gif", cuts=("1.5",)),
    "mosh-gif-too-fast": _j("-i", "fast.mp4", "--vfx", "datamosh", "-o", "x.gif", cuts=("1.5",)),
    "camcorder-phone": _j("-i", "phone.mov", "--vfx", "camcorder"),
    "camcorder-raw-slow": _j("-i", "raw-slow.h264", "--vfx", "camcorder", "-o", "x.mkv"),
    "camcorder-raw": _j("-i", "raw.h264", "--vfx", "camcorder", "-o", "x.mkv"),
    "camcorder-raw-uncounted": _j(
        "-i", "raw.h264", "--vfx", "camcorder", "-o", "x.mkv", packets=""
    ),
    # a live file's: those of side data with a comma
    "camcorder-live": _j(
        *("-i", "raw.h264", "--vfx", "camcorder", "-o", "x.mkv"),
        packets="0.000,\n1.200\n4.500,\n3.200\n",
    ),
    "camcorder-live-plain": _j(
        *("-i", "raw.h264", "--vfx", "camcorder", "-o", "x.mkv"), packets="0.000\n2.500\n1.200\n"
    ),
    "camcorder-raw-unbased": _j("-i", "raw-unbased.h264", "--vfx", "camcorder", "-o", "x.mkv"),
    "camcorder-raw-unrated": _j("-i", "raw-unrated.h264", "--vfx", "camcorder", "-o", "x.mkv"),
    "blur-grey": _j("-i", "grey.png", "--vfx", "blur:0.001", "-o", "x.png"),
    "blur-grey-tinted": _j("-i", "grey.png", "--vfx", "blur", "--vfx", "halation", "-o", "x.png"),
    "invert-grey": _j("-i", "grey.png", "--vfx", "invert", "-o", "x.png"),
    "invert-clear-image": _j("-i", "clear.png", "--vfx", "invert", "-o", "x.png"),
    "dither-clear-image": _j("-i", "clear.png", "--vfx", "dither", "-o", "x.png"),
    "resize-blurred-image": _j("-i", "p.png", *SMALL, "-a", "9:16", "-b", "-o", "x.png"),
    "blur-reserved": _j("-i", "reserved.png", "--vfx", "blur", "-o", "x.png"),
    "blur-image": _j("-i", "p.png", "--vfx", "blur", "-o", "x.png"),
    "dither-clear-gif": _j("-i", "clear.png", "--vfx", "dither", "-o", "x.gif"),
    "dither-clear": _j("-i", "clear-rgb.mkv", "--vfx", "dither"),
    "mosh-clear-blurred": _j("-i", "clear.mkv", "--vfx", "blur", "--vfx", "datamosh"),
    "blur-clear": _j("-i", "clear.mkv", "--vfx", "blur"),
    "pixelate-image": _j("-i", "p.png", "--vfx", "pixelate", "-o", "x.png"),
    "pixelate-grey": _j("-i", "grey.png", "--vfx", "pixelate", "--vfx", "blur", "-o", "x.png"),
    "pixelate-clear-dithered": _j("-i", "clear.mkv", "--vfx", "pixelate", "--vfx", "dither"),
    "pixelate-clear-lost": _j("-i", "clear.mkv", "--vfx", "pixelate", "--video-codec", "h264"),
    "blur-clear-lost": _j("-i", "clear.mkv", "--vfx", "blur", "--video-codec", "h264"),
    "blur-clear-dithered": _j("-i", "clear.mkv", "--vfx", "blur", "--vfx", "dither"),
    "blur-clear-burned": _j(
        *("-i", "clear.mkv", *SMALL, "-a", "9:16", "-b", "--burn-subs", "cues.srt"),
        *("--vfx", "blur"),
    ),
    "resize-blurred-clear": _j("-i", "clear.png", *SMALL, "-a", "9:16", "-b", "-o", "x.png"),
    "blur-clear-image": _j("-i", "clear.png", "--vfx", "blur", "-o", "x.png"),
    "resize-blurred-clear-vp9": _j(
        *("-i", "clear-420.mkv", *SMALL, "-a", "9:16", "-b", "--video-codec", "vp9"),
        *("-o", "x.webm"),
    ),
    "blur-clear-burned-vp9": _j(
        *("-i", "clear-420.mkv", "--burn-subs", "cues.srt", "--vfx", "blur"),
        *("--video-codec", "vp9", "-o", "x.webm"),
    ),
    "blur-clear-gif": _j("-i", "clear.mkv", "--vfx", "blur", "-o", "x.gif"),
    "blur-clear-jpeg": _j("-i", "clear.png", *SMALL, "-a", "9:16", "-b", "-o", "x.jpg"),
    "blur-one-pixel": _j("-i", "dot.png", "--vfx", "invert", "--vfx", "blur"),
    "blur-narrow": _j("-i", "v.mp4", "-w", "16", "--vfx", "blur"),
    "blur-low": _j("-i", "v.mp4", *("-w", "640", "-H", "16"), "--vfx", "halation"),
    "blur-low-enough": _j("-i", "v.mp4", *("-w", "640", "-H", "18"), "--vfx", "vhs"),
    "blur-low-many-cores": _j("-i", "v.mp4", *("-w", "640", "-H", "32"), "-b", cores=31),
    "blur-low-enough-many-cores": _j("-i", "v.mp4", *("-w", "640", "-H", "34"), "-b", cores=32),
    "crt-narrow": _j("-i", "v.mp4", *("-w", "16"), "--vfx", "crt"),
    "narrow-unblurred": _j("-i", "v.mp4", *("-w", "16"), "--vfx", "invert"),
    "narrow-fit": _j("-i", "v.mp4", *("-w", "16", "-H", "90")),
    "mosh-blurred-narrow": _j(
        "-i", "v.mp4", "-w", "16", "--vfx", "blur", "--vfx", "datamosh", "--vfx", "dither"
    ),
    "invert-one-pixel": _j("-i", "dot.png", "--vfx", "invert"),
    "resize-blurred-to-one-pixel": _j("-i", "p.png", "-w", "1", "-H", "1", "-b"),
    "chapters-replaced": _j(
        *("-i", "chapters.flac", "-o", "x.opus", "--audio-codec", "opus"),
        *("--metadata", "tags.ffmeta"),
    ),
    # subtitles
    "burn": _j("-i", "v.mp4", "--burn-subs", "cues.srt"),
    "burn-resized": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "180", "-a", "9:16", "-b", rows=(210, 100)
    ),
    "burn-over-a-clear-bar": _j("-i", "clear-420.mkv", "--burn-subs", "cues.srt", rows=(139, 90)),
    "burn-over-a-gifs-bar": _j(
        "-i", "clear-420.mkv", "--burn-subs", "cues.srt", "-o", "x.gif", rows=(139, 90)
    ),
    "burn-over-a-deep-gifs-bar": _j(
        "-i", "clear-420-10.mkv", "--burn-subs", "cues.srt", "-o", "x.gif", rows=(139, 90)
    ),
    "burn-rgb-to-gif": _j("-i", "clear-rgb.mkv", "--burn-subs", "cues.srt", "-o", "x.gif"),
    # a fit's blur has rows, or its rounding's two: 160 by 90, by 92, 162 by 91.125
    "burn-blurred-whole": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "160", "-b", rows=(60,)
    ),
    "burn-blurred-rounded": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "160", "-H", "92", "-b", rows=(60,)
    ),
    "burn-blurred-low": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "162", "-H", "94", "-b", rows=(60,)
    ),
    "burn-over-a-bared-bar": _j(
        *("-i", "clear-420.mkv", "--burn-subs", "cues.srt", "--video-codec", "h264"), rows=(139,)
    ),
    "burn-over-a-bar": _j("-i", "v.mp4", "--burn-subs", "cues.srt", rows=(139, 90), cores=32),
    "burn-margin": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "--margin-bottom", "0.1", rows=(139,)
    ),
    "burn-ass": _j("-i", "v.mp4", "--burn-subs", "styled.ass", "--vfx", "invert"),
    "burn-ass-worded": _j("-i", "v.mp4", "--burn-subs", "styled.ass", "--overlay-mode", "word"),
    "burn-untimed": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "--overlay-mode", "chunk-word"),
    "burn-sentences": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "--overlay-mode", "word"),
    "burn-words": _j("-i", "v.mp4", "--burn-subs", "words.json", "--overlay-mode", "word"),
    "burn-chunk-word": _j(
        "-i", "v.mp4", "--burn-subs", "words.json", "--overlay-mode", "chunk-word"
    ),
    "burn-chunk-word-a-fifth": _j(
        "-i", "v.mp4", "--burn-subs", "fifth.json", "--overlay-mode", "chunk-word"
    ),
    "burn-chunk-word-under-a-fifth": _j(
        "-i", "v.mp4", "--burn-subs", "sixth.json", "--overlay-mode", "chunk-word"
    ),
    "burn-popped": _j(
        "-i",
        "v.mp4",
        "--burn-subs",
        "long.json",
        "--overlay-mode",
        "chunk-word",
        "--highlight-mode",
        "pop",
    ),
    "burn-sentences-lit": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "--overlay-mode", "word-highlight"
    ),
    "burn-lit-its-own-colour": _j(
        "-i",
        "v.mp4",
        "--burn-subs",
        "words.json",
        "--overlay-mode",
        "word-highlight",
        "--font-color",
        "gold",
    ),
    "burn-over-a-fit-s-bar": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "180", "-a", "9:16", rows=(210, 100)
    ),
    "burn-over-a-cover-s-bar": _j(
        "-i",
        "v.mp4",
        "--burn-subs",
        "cues.srt",
        "-w",
        "180",
        "-a",
        "9:16",
        "--resize-mode",
        "cover",
        rows=(210,),
    ),
    "burn-timed-by-its-picture": _j("-i", "timed.mkv", "--burn-subs", "cues.srt"),
    "burn-timed-by-its-format": _j("-i", "longer.mkv", "--burn-subs", "cues.srt"),
    "burn-styled": _j(
        "-i",
        "v.mp4",
        "--burn-subs",
        "words.json",
        "--overlay-mode",
        "chunk-word",
        "--highlight-mode",
        "pop",
        "--highlight-colorize",
        "rectangle",
        "--font-size",
        "80",
        "--font",
        "DejaVu Sans",
        "--font-color",
        "lsd",
        "--outline-color",
        "purple",
    ),
    "burn-boxed": _j(
        "-i",
        "v.mp4",
        "--burn-subs",
        "words.json",
        "--overlay-mode",
        "chunk-word",
        "--highlight-colorize",
        "rectangle",
    ),
    "burn-wide": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "161"),
    "burn-tall": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-H", "91"),
    "burn-odd": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-w", "161", "-a", "1:1"),
    "burn-in-place": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "--in-place"),
    "burn-exists": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-o", "exists.mp4"),
    "burn-exists-over": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-o", "exists.mp4", "-y"),
    "burn-no-picture": _j("-i", "a.m4a", "--burn-subs", "cues.srt"),
    "burn-no-size": _j("-i", "unsized.mkv", "--burn-subs", "cues.srt"),
    "burn-image": _j("-i", "p.png", "--burn-subs", "cues.srt", "-o", "x.mp4"),
    "burn-gif-looped": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-o", "x.gif", "--loop"),
    "burn-metadata": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", "--metadata", "tags.ffmeta", lost=("mood",)
    ),
    "burn-attached-kept": _j("-i", "described.mkv", "--burn-subs", "cues.srt"),
    "burn-format-unknown": _j(
        "-i", "unformatted.mp4", "--burn-subs", "cues.srt", "--vfx", "invert"
    ),
    "burn-ass-fonts-missing": _j(
        "-i", "v.mp4", "--burn-subs", "styled.ass", env={"FFMAN_FONTS_DIR": "none"}
    ),
    "burn-noted": _j("-i", "v.mp4", "--burn-subs", "nul.srt"),
    "burn-camcorder": _j(
        "-i", "dated.mp4", "--burn-subs", "cues.srt", "--vfx", "camcorder", *SMALL
    ),
    "burn-camcorder-tall": _j(
        "-i",
        "dated.mp4",
        "--burn-subs",
        "cues.srt",
        "--vfx",
        "camcorder",
        "-w",
        "180",
        "-a",
        "9:16",
    ),
    "burn-zipped": _j(
        *("-i", "v.mp4", "--burn-subs", "cues.srt", "--vfx", "camcorder"),
        env={"FFMAN_FONTS_DIR": ""},
        zipped=True,
    ),
    "burn-clear-dithered": _j("-i", "clear.mkv", "--burn-subs", "cues.srt", "--vfx", "dither"),
    "burn-dithered": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "--vfx", "dither"),
    "burn-untimed-media": _j("-i", "untimed.mkv", "--burn-subs", "cues.srt"),
    "burn-fonts-missing": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", env={"FFMAN_FONTS_DIR": "none"}
    ),
    "burn-fonts-split": _j(
        "-i", "v.mp4", "--burn-subs", "cues.srt", env={"FFMAN_FONTS_DIR": "a b,c"}
    ),
    "burn-gif": _j("-i", "v.mp4", "--burn-subs", "cues.srt", "-o", "x.gif"),
    "add": _j("-i", "v.mp4", "--add-subs", "cues.srt", "--language", "eng"),
    "add-ass": _j("-i", "subs.mkv", "--add-subs", "styled.ass"),
    "add-ass-mp4": _j("-i", "v.mp4", "--add-subs", "styled.ass"),
    "add-late": _j("-i", "v.mp4", "--add-subs", "late.srt"),
    "add-late-untimed": _j("-i", "untimed.mkv", "--add-subs", "late.srt"),
    "add-no-container": _j("-i", "v.mp4", "--add-subs", "missing.srt", "-o", "x.avi"),
    "add-in-place": _j("-i", "v.mp4", "--add-subs", "cues.srt", "--in-place"),
    "add-exists": _j("-i", "v.mp4", "--add-subs", "cues.srt", "-o", "exists.mp4"),
    "add-exists-over": _j("-i", "v.mp4", "--add-subs", "cues.srt", "-o", "exists.mp4", "-y"),
    "add-metadata": _j(
        "-i", "v.mp4", "--add-subs", "cues.srt", "--metadata", "tags.ffmeta", lost=("mood",)
    ),
    "add-cover-mp4": _j("-i", "covers.mkv", "--add-subs", "cues.srt", "-o", "x.mp4"),
    "add-past-an-attachment": _j("-i", "bound.mkv", "--add-subs", "cues.srt"),
    "add-misnamed": _j("-i", "misnamed.mp4", "--add-subs", "cues.srt", "-o", "x.mkv"),
    "add-described": _j(
        "-i", "described.mkv", "--add-subs", "cues.srt", "-o", "x.mp4", lost=("mood",)
    ),
    "add-cover": _j("-i", "covers.mkv", "--add-subs", "cues.srt"),
    "add-carried": _j("-i", "subs.mkv", "--add-subs", "cues.srt", "-o", "x.mp4"),
    # YouTube
    "youtube": _j("-i", "v.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-silent": _j("-i", "mute.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-normalised": _j("-i", "v.webm", "-p", "youtube", "-o", "x.mp4"),
    "youtube-normalised-native": _j(
        "-i", "v.webm", "-p", "youtube", "-o", "x.mp4", env={"FFMAN_NO_FDK": "1"}
    ),
    "youtube-normalised-zipped": _j("-i", "v.webm", "-p", "youtube", "-o", "x.mp4", zipped=True),
    "youtube-normalise-failed": _j(
        "-i", "v.webm", "-p", "youtube", "-o", "x.mp4", refused=("ffmpeg-normalize",)
    ),
    "youtube-no-preset": _j(
        "-i", "v.webm", "-p", "youtube", "-o", "x.mp4", env={"FFMAN_NORMALIZE_HOME": "none"}
    ),
    "youtube-interlaced": _j("-i", "inter.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-everything": _j("-i", "described.mkv", "-p", "youtube", "-o", "x.mp4", lost=("mood",)),
    "youtube-tracks": _j("-i", "subs.mkv", "-p", "youtube", "-o", "x.mp4", refused=("-map 0:s:1",)),
    "youtube-cover": _j("-i", "covers.mkv", "-p", "youtube", "-o", "x.mp4"),
    "youtube-odd-width": _j("-i", "odd-wide.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-odd-height": _j("-i", "odd-tall.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-clear": _j("-i", "clear.mkv", "-p", "youtube", "-o", "x.mp4"),
    "youtube-normalised-by-its-index": _j("-i", "a-second.webm", "-p", "youtube", "-o", "x.mp4"),
    "youtube-default": _j("-i", "v.webm", "-p", "youtube"),
    "youtube-in-place": _j("-i", "v.mp4", "-p", "youtube", "--in-place"),
    "youtube-exists": _j("-i", "v.mp4", "-p", "youtube", "-o", "exists.mp4"),
    "youtube-exists-over": _j("-i", "v.mp4", "-p", "youtube", "-o", "exists.mp4", "-y"),
    "youtube-image": _j("-i", "p.png", "-p", "youtube", "-o", "x.mp4"),
    "youtube-no-picture": _j("-i", "a.m4a", "-p", "youtube", "-o", "x.mp4"),
    "youtube-half-a-size": _j("-i", "unsized.mkv", "-p", "youtube", "-o", "x.mp4"),
    "youtube-misnamed": _j("-i", "misnamed.mp4", "-p", "youtube", "-o", "x.mp4"),
    "youtube-no-rate": _j("-i", "unrated.mkv", "-p", "youtube", "-o", "x.mp4"),
    "youtube-metadata": _j(
        "-i", "v.mp4", "-p", "youtube", "-o", "x.mp4", "--metadata", "tags.ffmeta", lost=("mood",)
    ),
    "youtube-past-an-attachment": _j("-i", "bound.mkv", "-p", "youtube", "-o", "x.mp4"),
}
CASES: Final[dict[str, Callable[[], str]]] = {
    name: partial(_run, job) for name, job in JOBS.items()
}
