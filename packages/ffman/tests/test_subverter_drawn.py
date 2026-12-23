r"""subverter's reading of markup and its writers, against ffmpeg and libass: text and pixels.

Here, not among subverter's own tests: the fonts are ffman's, and so are the pinned tools.
"""

import random
import re
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest
import subverter
from subverter.markup import drawn, overridden
from subverter.styled import styler

from tests.support.media import tool

if TYPE_CHECKING:
    from subverter.transcript import Cue

# what the readers' grammars turn on, a font tag of each attribute among them
_COMMON: Final = (
    *("a", "Wo", " ", "<", ">", "{", "}", "\\", "N", "n", "h", "&", "&amp;", "1", "/", "\u00e9"),
    *(
        "<b>",
        "</b>",
        "<i>",
        "</i>",
        "<font color=red>",
        '<font color="#00ff80" size=24>',
        "</font>",
    ),
    *('<font face="IBM Plex Mono">', "<font size=8>", "{\\an8}", "{\\an5}", "{\\i1}", "{\\b1}"),
    *("{\\c&H00FFFF&}", "{\\fs30}", "{\\r}", "\\N", "\\h", "\\{", "<c>", "-->", "</", "<br>"),
)
_LINES: Final = ("<u>", "</u>", "<s>", "</s>", "{\\u1}")
_ODD: Final = (
    *("\n", "<font", "color=blue", ' size="3"', "</font >", "<B>", "< i>", "<i >", "{Y:i}", "{a}"),
    *('<font size=+4 face="A B" color=ff8000>', "<font size=8 size=9>", "<font COLOR='red'>"),
    *("<font  size=5>", '<font face="">', "<font color=lime size=x>", "<font color=nope>"),
)
_BLANK_LINES: Final = re.compile(r" *\\N *(?:\\N *)*")


def _texts(pieces: tuple[str, ...], count: int) -> list[str]:
    """``count`` texts of ``pieces`` at random, the same each run, no line of one empty."""
    chance = random.Random(0)  # noqa: S311 -- no secret: the same texts each run
    texts: list[str] = []
    while len(texts) < count:
        text = "".join(chance.choices(pieces, k=chance.randint(1, 12)))
        if all(line.strip(" \u00a0") for line in drawn(text).text.split("\n")):
            texts.append(text)
    return texts


def _subrip(texts: list[str]) -> str:
    """A second each, a gap between two."""
    return "".join(
        f"{n}\n{_at(n)},100 --> {_at(n)},900\n{text}\n\n" for n, text in enumerate(texts)
    )


def _at(second: int) -> str:
    return f"{second // 3600:02d}:{second // 60 % 60:02d}:{second % 60:02d}"


def test_a_subrips_blocks_are_the_ones_ffmpegs_decoder_writes(ffmpeg: str, tmp_path: Path) -> None:
    texts = [text for text in _texts((*_COMMON, *_LINES, *_ODD), 5000) if "-->" not in text]
    path = tmp_path / "a.srt"
    _ = path.write_text(_subrip(texts), encoding="utf-8")
    script = tool(ffmpeg, "-v", "error", "-i", str(path), "-c:s", "ass", "-f", "ass", "-")
    events = [line.split(",", 9)[9] for line in script.split("\n") if line.startswith("Dialogue:")]

    def lines(text: str) -> str:
        """``text`` but its blank lines and its lines' ends, which the decoder drops in part."""
        return _BLANK_LINES.sub(r"\\N", text).removesuffix("\\N").strip(" ")

    assert len(events) == len(texts)
    differ = [
        (text, event, overridden(text))
        for text, event in zip(texts, events, strict=True)
        if lines(overridden(text).replace("\n", "\\N")) != lines(event)
    ]
    assert differ == []


def _frames(ffmpeg: str, path: Path, seconds: int) -> list[str]:
    """Each second's frame of a subtitle file burned, its md5."""
    fonts = resources.files("ffman") / "fonts"
    burn = f"settb=1/10,setpts=N*10+5,subtitles={path.name}:fontsdir={fonts}"
    grey = f"color=c=gray:s=960x540:r=1:d={seconds}"
    command = ("-f", "lavfi", "-i", grey, "-vf", burn, "-fps_mode", "passthrough")
    out = tool(ffmpeg, "-v", "error", *command, "-f", "framemd5", "-")
    return [line.rsplit(",", 1)[1].strip() for line in out.splitlines() if line[0] != "#"]


def _ffmpegs(script: str) -> str:
    """A script of the ASS writer's on ffmpeg's own frame, 384x288: exact, where 1080 lines round."""
    header, events, text = script.partition("[Events]")
    for ours, own in (
        ("PlayResX: 1920", "PlayResX: 384"),
        ("PlayResY: 1080", "PlayResY: 288"),
        ("Arial,60,", "Arial,16,"),
        ("1,3.75,0,2,38,38,38", "1,1,0,2,10,10,10"),
    ):
        assert header.count(ours) == 1
        header = header.replace(ours, own)
    sized = re.sub(r"(?<!\\\{)\\fs([0-9.]+)", lambda f: f"\\fs{float(f[1]) / 3.75:g}", text)
    return header + events + sized


@pytest.mark.heavy
def test_a_subrip_converted_is_drawn_to_the_pixel(
    ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # by each writer and back: into an ASS, a WebVTT, and a SubRip not from a SubRip
    monkeypatch.chdir(tmp_path)
    count = 300
    source = _subrip(_texts(_COMMON, count))
    read = subverter.read("srt", source.encode(), "a.srt")
    script = subverter.write("ass", read).text
    vtt = subverter.read("vtt", subverter.write("vtt", read).text.encode(), "a.vtt")
    written = {
        "a.srt": source,
        "a.ass": _ffmpegs(script),
        "vtt.ass": _ffmpegs(subverter.write("ass", vtt).text),
        "ass.srt": subverter.write("srt", subverter.read("ass", script.encode(), "a.ass")).text,
    }
    frames: dict[str, list[str]] = {}
    for name, text in written.items():
        _ = Path(name).write_text(text, encoding="utf-8")
        frames[name] = _frames(ffmpeg, Path(name), count)
    first = frames["a.srt"]
    assert len(first) == count
    assert len(set(first)) > count // 2  # drawn, and unlike one another
    # a joiner splits a run of characters libass shapes as one: their kerning moves by a fraction
    joined = {
        n
        for n, cue in enumerate(subverter.read("srt", written["ass.srt"].encode(), "a.srt").cues)
        if "\u2060" in cue.text
    }
    assert len(joined) < count // 5
    for name in frames:
        differ = {n for n in range(count) if frames[name][n] != first[n]}
        assert differ - (joined if name == "ass.srt" else set()) == set(), name


_HEAD: Final = """[Script Info]
ScriptType: {type}
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes

"""
_V4PLUS: Final = """[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3.75,0,2,38,38,38,1
Style: Sign,IBM Plex Mono,45,&H0000FFFF,&H00FFFFFF,&H00000000,&H00000000,-1,-1,0,0,100,100,0,0,1,3.75,0,8,38,38,38,1
Style: Low,Arial,75,65280,&H00FFFFFF,&H00000000,&H00000000,0,0,-1,-1,100,100,0,0,1,3.75,0,5,38,38,38,1
"""
_V4: Final = """[V4 Styles]
Style: Default,Arial,60,16777215,65535,65535,0,0,0,1,3.75,0,2,38,38,38,0,1
Style: Sign,IBM Plex Mono,45,&H00FFFF,65535,65535,0,-1,-1,1,3.75,0,6,38,38,38,0,1
Style: Low,Arial,75,65280,65535,65535,0,0,0,1,3.75,0,10,38,38,38,0,1
"""
_TAGS: Final = (
    *("\\b0", "\\b1", "\\b", "\\b700", "\\b2", "\\b-1", "\\i1", "\\i", "\\i5", "\\u1", "\\u0"),
    *("\\s1", "\\s", "\\c&H0000FF&", "\\c&HFF00&", "\\c", "\\c255", "\\c&H80FF00FF&", "\\cH12AB"),
    *("\\1c&H00FFFF&", "\\fnIBM Plex Mono", "\\fn", "\\fn0", "\\fnArial", "\\fs90", "\\fs30"),
    *("\\fs", "\\fs+2", "\\fs-3", "\\fs0", "\\fs-20", "\\fs45.5", "\\fs(70)", "\\c(&HFF&)"),
    *("\\an8", "\\an5", "\\an0", "\\an12", "\\a6", "\\a2", "\\a10", "\\a4", "\\r", "\\rSign"),
    *("\\rDefault", "\\rnope", "\\rLow", "\\q2", "\\q0", "\\q", " \\ i1", "junk", "\\b1junk"),
)
_TEXT: Final = ("a", "Wo", "x y", "\\N", "\\h", "\\{", "\\}", "}", "<", ">", "&", "h", "{c}")


@pytest.mark.heavy
@pytest.mark.parametrize("fmt", ["ass", "ssa"])
def test_a_scripts_tags_and_styles_are_drawn_to_the_pixel(
    fmt: str, ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # into its own (an SSA made an ASS), and by its looks alone, through a WebVTT
    monkeypatch.chdir(tmp_path)
    head = (
        _HEAD.format(type="v4.00+") + _V4PLUS if fmt == "ass" else _HEAD.format(type="v4.00") + _V4
    )
    count = 300
    chance = random.Random(0)  # noqa: S311 -- no secret: the same script each run
    events: list[str] = []
    while len(events) < count:
        blocks = [
            "{" + "".join(chance.choices(_TAGS, k=chance.randint(1, 3))) + "}" for _ in range(3)
        ]
        text = "".join(chance.choices((*_TEXT, *blocks), k=chance.randint(1, 7)))
        # most of the default's: the file's own look
        style = "Default" if len(events) % 2 else chance.choice(("Sign", "Low", "*Sign", "nope"))
        times = f"{_at(len(events))}.10,{_at(len(events))}.90"
        event = f"Dialogue: 0,{times},{style},,0,0,0,,{text}"
        plain = subverter.read(fmt, f"{head}\n[Events]\n{event}".encode(), "a")
        # an empty line is none in another format
        lines = subverter.write("srt", plain).text.count("\n") - 3
        if lines == text.count("\\N"):
            events.append(event)
    source = f"{head}\n[Events]\n" + "\n".join(events) + "\n"
    read = subverter.read(fmt, source.encode(), "a")
    vtt = subverter.read("vtt", subverter.write("vtt", read).text.encode(), "a.vtt")
    written = {
        f"a.{fmt}": source,
        "own.ass": subverter.write("ass", read).text,
        "vtt.ass": subverter.write("ass", vtt).text,
    }
    frames: dict[str, list[str]] = {}
    for name, text in written.items():
        _ = Path(name).write_text(text, encoding="utf-8")
        frames[name] = _frames(ffmpeg, Path(name), count)
    first = frames[f"a.{fmt}"]
    assert len(set(first)) > count // 2
    for name in frames:
        assert [events[n] for n in range(count) if frames[name][n] != first[n]] == [], name


_FIELDS: Final = {  # those read, each value libass's own reading's test
    "Fontname": ("Arial", "IBM Plex Mono"),
    "Fontsize": ("60", "45", "7.5e1", "+30", "60x"),
    "PrimaryColour": ("&H0000FFFF", "255", "4294902015", "-1", "0xFF00", "&hff", "x", ""),
    "Bold": ("0", "-1", "1", "x", "&H1", ""),
    "Italic": ("0", "-1", "2", ""),
    "Alignment": ("1", "2", "5", "9", "0", "10", "11", "12", "-5", "-1", "&H8", "x", ""),
}
_REST: Final = {
    **dict.fromkeys(("SecondaryColour", "BackColour", "Angle", "Shadow"), "0"),
    **dict.fromkeys(("OutlineColour", "Spacing"), "0"),
    "ScaleX": "100",
    "ScaleY": "100",
    "BorderStyle": "1",
    "Outline": "3",
    "Encoding": "1",
    "MarginL": "38",
    "MarginR": "38",
    "MarginV": "38",
}
_STYLES: Final = ("Default", "default", "*S", "S", "T", "")
_ODD_TAGS: Final = (
    *("\\foo(\\b1)", "\\foo(1,\\c&HFF&)", "\\(\\i1)", "\\r S", "\\rS", "\\rT ", "\\c &HFF&"),
    *("\\c0x0000FF", "\\c-1", "\\c FF", "\\c-FF00", "\\c&H&FF", "\\fs1e2", "\\fs 40", "\\fs +2"),
    *("\\fs(80,1)", "\\fs-1", "\\fn IBM Plex Mono", "\\b( 1 )", "\\i 1", "\\an 7", "\\an(8)1"),
    *("\\xyz", "\\", "\\b1\\i1", "\\s1", "\\u1", "\\c", "\\fn", "\\fs", "\\1c&HFF00&", "\\q2"),
)


def _odd_script(kind: str, chance: random.Random, count: int) -> tuple[str, list[str]]:
    """A script of styles and Formats at random, its events, most of Main's."""
    kept = [field for field in _FIELDS if field == "Fontsize" or chance.random() < 0.8]
    fields = ["Name", *chance.sample([*kept, *_REST], len(kept) + len(_REST))]
    styles = [
        ",".join(
            [name, *(_REST.get(f) or chance.choice(_FIELDS.get(f, ("",))) for f in fields[1:])]
        )
        for name in chance.sample(_STYLES, 4)
    ]
    main = {"Fontname": "Arial", "Fontsize": "60", "PrimaryColour": "&HFFFFFF", "Alignment": "2"}
    styles.append(",".join(["Main", *(main.get(f) or _REST.get(f, "0") for f in fields[1:])]))
    events: list[str] = []
    for n in range(count):
        tags = "{" + "".join(chance.choices((*_ODD_TAGS, *_TAGS), k=chance.randint(0, 2))) + "}"
        style = "Main" if n % 2 else chance.choice((*_STYLES, "DEFAULT", "nope"))
        times = f"{_at(n)}.10,{_at(n)}.90"
        events.append(f"Dialogue: 0,{times},{style},,0,0,0,,a{tags}b\\nc")
    section = "[V4+ Styles]" if kind == "ass" else "[V4 Styles]"
    said = [section, f"Format: {', '.join(fields)}", *(f"Style: {style}" for style in styles)]
    early = chance.random() < 0.2
    blocks = [["[Events]", *events], said] if early else [said, ["[Events]", *events]]
    wrap = chance.choice(("WrapStyle: 2", "wrapstyle: 2", "WrapStyle: 0"))
    head = _HEAD.format(type="v4.00+" if kind == "ass" else "v4.00").rstrip() + f"\n{wrap}\n\n"
    return head + "\n\n".join("\n".join(block) for block in blocks) + "\n", events


@pytest.mark.heavy
@pytest.mark.parametrize("kind", ["ass", "ssa"])
def test_an_events_look_said_again_in_tags_draws_the_same(
    kind: str, ffmpeg: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    chance = random.Random(0)  # noqa: S311 -- no secret: the same scripts each run
    count = 40
    for _ in range(8):
        source, events = _odd_script(kind, chance, count)
        read = subverter.read(kind, source.encode(), "a")
        styled = styler(read)
        cues: list[Cue] = []
        for cue in read.cues:
            runs, place, _left = styled(cue)
            text = f"{{\\q2\\an{place}}}"
            for said, look in runs:
                red, green, blue = ((look.colour or "#ffffff")[k : k + 2] for k in (1, 3, 5))
                switches = zip(
                    "bius", (look.bold, look.italic, look.underline, look.strike), strict=True
                )
                tags = [f"\\{name}{int(on)}" for name, on in switches]
                tags += [f"\\c&H{blue}{green}{red}&", f"\\fn{look.font or 'Arial'}"]
                tags.append(f"\\fs{float(look.size * 60):.6f}")
                text += f"{{{''.join(tags)}}}" + said.replace("\n", "\\N")
            cues.append(replace(cue, text=text))
        again = subverter.write("ass", replace(read, cues=tuple(cues))).text
        _ = Path(f"a.{kind}").write_text(source, encoding="utf-8")
        _ = Path("again.ass").write_text(again, encoding="utf-8")
        first, second = (_frames(ffmpeg, Path(p), count) for p in (f"a.{kind}", "again.ass"))
        differ = [e for e, a, b in zip(events, first, second, strict=True) if a != b]
        assert differ == [], source


def test_an_lrc_written_is_read_by_ffmpeg_as_its_texts(ffmpeg: str, tmp_path: Path) -> None:
    chance = random.Random(0)  # noqa: S311 -- no secret: the same texts each run
    pieces = (*_COMMON, "[", "]", "[00:05.00]", "[1:2]", "[SPEAKER_00]: ", "[ti:x]", ":", ".", "-")
    drawn_ones = ("".join(chance.choices(pieces, k=chance.randint(1, 8))) for _ in range(3000))
    texts = [text for text in drawn_ones if text.strip()]
    cues = tuple(subverter.Cue(n * 1000, n * 1000 + 1000, text) for n, text in enumerate(texts))
    reading = subverter.Reading("t", has_words=False, cues=cues, markup=subverter.Markup.PLAIN)
    path = tmp_path / "a.lrc"
    _ = path.write_text(subverter.write("lrc", reading).text, encoding="utf-8")
    # copied, a text is as its demuxer reads it; the last one's end, the empty line's
    blocks = tool(ffmpeg, "-v", "error", "-i", str(path), "-c", "copy", "-f", "srt", "-")
    read = re.finditer(r"^[0-9]+\n([0-9:]+),000 --> ([0-9:]+),000\n(.*)\n$", blocks, re.MULTILINE)
    said = [(_at(n), _at(n + 1), text.strip()) for n, text in enumerate(texts)]
    assert [(m[1], m[2], m[3].replace("\u2060", "")) for m in read] == said
