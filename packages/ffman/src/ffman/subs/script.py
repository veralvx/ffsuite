r"""An ASS or SSA read as libass draws it, and written so that ffmpeg reads the same.

A burn is libass's reading of the script whole (``ass.c``, 0.17.5); an attached track is ffmpeg's
(``libavformat/assdec.c``, n9.0.2): its demuxer takes an event only in the standard fields' order,
its line ended by LF, and its encoders for MP4 and WebM find styles and blocks by rules of their
own (``ass_split.c``). libass's reading is the one kept: what a burn draws, an attached track shows.

- ``read``: what of the script is drawn, and what is not.
- ``burned``: the copy libass is given: the file but for a comma before a time's fraction, which
  ffmpeg reads and libass does not (its event undrawn): the point it stands for.
- ``attached``: the copy ffmpeg copies into Matroska: each event as libass reads it, none past the
  media's end, as another format's (``subs/srt.py``).
- ``converted``: a script anew for ffmpeg to convert: its styles found, its text as drawn.
"""

import math
import re
from collections.abc import Iterator
from fractions import Fraction
from typing import Final, NamedTuple

from ffman.errors import shown as quoted

_WJ: Final = "\u2060"  # a word joiner, as srt.py's: a "{" no reader opens a block at
_LINE: Final = re.compile(r"([^\r\n]*)(\r\n|\r|\n|\Z)")
# libass's sections, by any case and prefix (``process_line``); any other leaves the last one
_SECTION: Final = re.compile(r"\[(script info|v4\+? styles|events|fonts)\]", re.IGNORECASE)
_EVENT: Final = "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
_NAMES: Final = tuple(_EVENT.lower().split(", "))  # an SSA's first is Marked: read as no layer
_STYLES: Final = {  # each type's fields (``ass_style_format``, ``ssa_style_format``)
    "V4+ Styles": (
        "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
    ),
    "V4 Styles": (
        "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, "
        "Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, "
        "AlphaLevel, Encoding"
    ),
}
# libass's own Default, an event's of no style known (``set_default_style``); any other field: 0
_DEFAULT: Final = {
    "fontname": "Arial",
    "fontsize": "18",
    "primarycolour": "&H00FFFFFF",
    "secondarycolour": "&H0000FFFF",
    "backcolour": "&H80000000",
    "scalex": "100",
    "scaley": "100",
    "borderstyle": "1",
    "outline": "2",
    "shadow": "3",
    "alignment": "2",
    "marginl": "20",
    "marginr": "20",
    "marginv": "20",
    "encoding": "1",
}
_NUMBER: Final = r"[ \t]*([+-]?\d{1,9})"  # ``%d``: nine digits, an int's
_TIME: Final = re.compile(rf"{_NUMBER}:{_NUMBER}:{_NUMBER}\.{_NUMBER}")  # ``string2timecode``
_CUT_TIME: Final = re.compile(r"[ \t]*\d{1,9}:\d{1,9}:\d{1,9}")  # a comma took its fraction
_FRACTION: Final = re.compile(r"\d{1,3}")
# a line both read alike: ffmpeg's ``sscanf``, and its layer at the tenth character
_ALIKE: Final = re.compile(
    r"Dialogue: +[^, ][^,]*(?:,\d{1,9}:\d{1,9}:\d{1,9}\.\d{1,9}){2},", re.ASCII
)
_PIECE: Final = re.compile(r"\\([Nnh{}])|\{([^}]*)\}|([^\\{]+|.)", re.DOTALL)
_UNCLOSED: Final = re.compile(r"\\([Nnh{}])|(?!)()|([^\\]+|.)", re.DOTALL)  # no "}": no block
# a switch, its value and what follows to the next tag -- ffmpeg cuts a text at a value it reads
# in part (``\b100``, ``\i1 x``) -- or a return to a style
_LOOK: Final = re.compile(r"\\([bius])[ \t]*(?:(\d{1,9})[^\\]*|(?=\\|$))|\\r([^\\]*)")
_SWITCHES: Final = {"b": "bold", "i": "italic", "u": "underline", "s": "strikeout"}
_BLOCK: Final = re.compile(r"\{\\[^}]*\}")  # in a text converted: no other "{" has a "\" after it
_MOST: Final = 65535  # the bytes of an MP4's text: its length's 16 bits (movtextenc.c)
_DRAWING: Final = re.compile(r"\\p(?!os|bo)[ \t]*(\d{0,9})")  # none, or below 0: 0
_WRAP: Final = re.compile(r"\\q[ \t]*(\d{0,9})")
_WRAP_STYLE: Final = re.compile(rf"WrapStyle:{_NUMBER}")
_BREAKS: Final = "2"  # the wrap style that ends a line at \n: another draws a space
_LEAST_WEIGHT: Final = 100  # libass's least of \b but 0 and 1: any other is the style's
# the tags timed by their event's length where they give no times
_TIMED: Final = re.compile(r"\\(fade?|move|t)\(([^\\()]*)(\)?)")
_PAIR, _MOVE, _FADE = 2, 4, 7  # their arguments: \fad's, \move's without times, \fade's
_BOLD: Final = 600  # a weight's least that is bold, as a switch
_REFERENCES: Final = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})  # the W3C's


class Script(NamedTuple):
    """What of a script is drawn: whether anything is, and the texts that are not."""

    drawn: bool
    commas: tuple[str, ...]  # timed with a comma, now drawn
    reversed: tuple[str, ...]  # ending before they begin
    stray: tuple[str, ...]  # outside [Events]


class _Line(NamedTuple):
    """A line, by libass: the section it is read in, its word, its fields by their names."""

    text: str
    end: str
    section: str  # lower-cased
    word: str = ""  # before its ":", where its section reads one
    fields: dict[str, str] | None = None  # None: none read
    alike: bool = True  # in the standard order: ffmpeg reads the same fields
    comma: bool = False


def _lines(text: str, *, muxed: bool = False) -> Iterator[_Line]:
    """Each line as libass reads it, a comma before a time's fraction made its point.

    ``muxed``: a Matroska track's, copied out by ffmpeg: its events in the standard order,
    whatever its header's Format says (``assenc.c``).
    """
    section = ""
    formats = {"events": _NAMES, "v4+ styles": _names(_STYLES["V4+ Styles"])}
    formats["v4 styles"] = _names(_STYLES["V4 Styles"])
    alike = True
    for found in _LINE.finditer(text):
        line, end = found[1], found[2]
        read = line.lstrip("\ufeff").lstrip(" \t")
        if opened := _SECTION.match(read):
            section = opened[1].lower()
            yield _Line(line, end, section, "[")
            continue
        word, colon, rest = read.partition(":")
        known = {"events": ("Format", "Dialogue", "Comment")}.get(section, ("Format", "Style"))
        if not colon or section not in formats or word not in known:
            stray = "Dialogue" if read.startswith("Dialogue:") else ""
            yield _Line(line, end, section, stray)
            continue
        if word == "Format":
            if not (muxed and section == "events"):
                formats[section] = _names(rest)
            if section == "events":
                alike = formats[section][1:] == _NAMES[1:]
            yield _Line(line, end, section, word, alike=alike)
            continue
        if section != "events":
            yield _Line(line, end, section, word, _style_values(formats[section], rest))
            continue
        values = _event_values(formats[section], rest.lstrip(" \t"))
        if values is None:
            yield _Line(line, end, section, word, alike=alike)
            continue
        if values.comma:
            line = f"{word}: {','.join(values.raw)}"
        yield _Line(line, end, section, word, values.fields, alike, values.comma)


def _names(line: str) -> tuple[str, ...]:
    """A Format line's names, lower-cased; ``Actor`` is ``Name``."""
    names = (name.strip(" \t").lower() for name in line.split(","))
    return tuple("name" if name == "actor" else name for name in names)


class _Values(NamedTuple):
    """A line's values: by their fields' names, and in their own order."""

    fields: dict[str, str]
    raw: list[str]
    comma: bool = False  # a time's comma, made its point


def _event_values(names: tuple[str, ...], rest: str) -> _Values | None:
    """An event's values by the Format's ``names``, up to its text, the rest of the line.

    None where the line ends before its text, or the Format names none: no event
    (``process_event_tail``).
    """
    fields: dict[str, str] = {}
    raw: list[str] = []
    comma = False
    for name in names:
        if name == "text":
            fields[name] = rest.rstrip(" \t")
            return _Values(fields, [*raw, rest], comma)
        if not rest.strip(" \t"):
            break
        value, _, rest = rest.partition(",")
        if name in ("start", "end") and _CUT_TIME.fullmatch(value):
            fraction, _, after = rest.partition(",")
            if _FRACTION.fullmatch(fraction):
                value, rest, comma = f"{value}.{fraction}", after, True
        fields[name] = value.lstrip(" \t")
        raw.append(value)
    return None


def _style_values(names: tuple[str, ...], rest: str) -> dict[str, str]:
    """A style's values by the Format's ``names``: those the line holds (``process_style``)."""
    values = (value.lstrip(" \t") for value in rest.split(","))
    return {name: value for name, value in zip(names, values, strict=False) if value}


def _time(value: str) -> int:
    """A time in centiseconds, 0 for one libass cannot read ("Bad timestamp")."""
    found = _TIME.match(value)
    if found is None:
        return 0
    hours, minutes, seconds, rest = map(int, found.groups())
    return max(((hours * 60 + minutes) * 60 + seconds) * 100 + rest, 0)


def _stamp(cs: int) -> str:
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def read(data: bytes) -> Script:
    """What of a script (UTF-8) libass draws, and the texts it does not."""
    drawn = False
    commas: list[str] = []
    reversed_: list[str] = []
    stray: list[str] = []
    for line in _lines(data.decode()):
        if line.word != "Dialogue":
            continue
        if line.section != "events":
            stray.append(line.text.strip())
            continue
        if line.fields is None:
            continue
        text = _shown(line.fields["text"])
        start, end = _span(line.fields)
        if line.comma:
            commas.append(text)
        if end > start and line.fields["text"]:
            drawn = True
        elif end < start:
            reversed_.append(text)
    return Script(drawn, tuple(commas), tuple(reversed_), tuple(stray))


def _span(fields: dict[str, str]) -> tuple[int, int]:
    return _time(fields.get("start", "")), _time(fields.get("end", ""))


def burned(data: bytes) -> bytes:
    """The copy libass is given: each comma before a time's fraction a point."""
    return "".join(line.text + line.end for line in _lines(data.decode())).encode()


def crowded(left: tuple[str, ...]) -> str:
    """The note of what ``converted`` had no room for."""
    why = "an MP4 shows one text at a time, of 65535 bytes at most: left out"
    return f"{len(left)} texts shown with others past that: {why}: the first, {quoted(left[0])}"


def shows(data: bytes) -> bool:
    """Whether a script written here (``attached``, ``converted``) has an event."""
    return b"\nDialogue:" in data


def _clipped(fields: dict[str, str], clip: int) -> tuple[int, int] | None:
    """An event's times, none past ``clip`` (cs; 0: no end known); None where it is not shown."""
    start, end = _span(fields)
    if clip > 0:
        end = min(end, clip)
    return (start, end) if end > start else None


def _clip(until: Fraction | None) -> int:
    """The media's end in centiseconds, floored: no event outlasts it."""
    return math.floor(until * 100) if until is not None else 0


def _dialogue(fields: dict[str, str], start: int, end: int, style: str, text: str) -> str:
    """An event in the standard order."""
    values = [fields.get("layer") or "0", _stamp(start), _stamp(end), style]
    values += [fields.get("name", ""), *(fields.get(f"margin{side}") or "0" for side in "lrv")]
    return f"Dialogue: {','.join([*values, fields.get('effect', ''), text])}"


def attached(data: bytes, until: Fraction | None) -> bytes:
    """The script for ffmpeg to copy: each event libass draws, to ``until`` (the duration, s).

    A line both read alike is kept as it is. One in another order is written in the standard one,
    its Format line too; one libass draws not is a comment, kept; CR line ends are LF.
    """
    clip = _clip(until)
    lines: list[str] = []
    custom = scaled = False
    for line in _lines(data.decode()):
        text = line.text
        if line.section == "script info" and _header(text).startswith("ScaledBorderAndShadow:"):
            scaled = True
        if line.word == "Format" and not line.alike:
            text, custom = f"Format: {_EVENT}", True
        elif line.word == "Dialogue" or (line.word == "Comment" and not line.alike):
            text = _event(line, clip)
        lines.append(text + ("\n" if line.end == "\r" else line.end))
    if custom and not scaled:  # libass's default for an order of its own, now the standard
        lines.append("\n[Script Info]\nScaledBorderAndShadow: yes\n")
    return "".join(lines).encode()


def _header(line: str) -> str:
    """A [Script Info] line as libass matches it: by its case, spaces first skipped."""
    return line.lstrip("\ufeff").lstrip(" \t")


def _event(line: _Line, clip: int) -> str:
    """An event's line for ffmpeg's demuxer: as it is, in the standard order, or a comment."""
    fields = line.fields if line.section == "events" else None
    span = _clipped(fields, clip) if fields is not None else None
    if fields is None or span is None:
        return "Comment:" + line.text.partition(":")[2]
    if line.word == "Dialogue" and line.alike and _ALIKE.match(line.text) and span == _span(fields):
        return line.text
    start, end = _span(fields)
    text = fields["text"] if span[1] == end else _timed(fields["text"], (end - start) * 10)
    event = _dialogue(fields, *span, fields.get("style") or "Default", text)
    return event if line.word == "Dialogue" else "Comment:" + event.partition(":")[2]


def _timed(text: str, length: int) -> str:
    r"""A cut event's text, its tags timed by the event's own ``length`` (ms) given their times.

    ``\fad``, ``\move`` and ``\t`` without times run to the event's end (``ass_parse.c``).
    """

    def given(found: re.Match[str]) -> str:
        tag, args = found[1], found[2].split(",")
        if tag == "t":
            times = args[:2] if len(args) > _PAIR else ["0", "0"]
            rest = args[2:] if len(args) > _PAIR else args
            return f"\\t({times[0]},{_whole(times[1]) or length},{','.join(rest)}{found[3]}"
        if tag == "move" and len(args) in {_MOVE, _MOVE + 2}:
            if all(_whole(time) <= 0 for time in args[_MOVE:]):
                args = [*args[:_MOVE], "0", str(length)]
        elif tag != "move":
            if len(args) == _PAIR:
                args = ["255", "0", "255", "-1", *args, "-1"]
            if len(args) == _FADE and _whole(args[3]) == _whole(args[6]) == -1:
                args = [*args[:3], "0", args[4], str(length - _whole(args[5])), str(length)]
        return f"\\{'fade' if tag != 'move' else tag}({','.join(args)}{found[3]}"

    return "".join(
        f"{{{_TIMED.sub(given, piece)}}}" if kind == "{" else f"{kind}{piece}"
        for kind, piece in _pieces(text)
    )


def _whole(value: str) -> int:
    """A tag's number as libass reads one: its digits first, else 0."""
    found = re.match(_NUMBER, value)
    return int(found[1]) if found is not None else 0


class Converted(NamedTuple):
    """A script written anew, and the texts it has no room for."""

    data: bytes
    left: tuple[str, ...] = ()


def converted(data: bytes, until: Fraction | None, codec: str, *, muxed: bool = False) -> Converted:
    """A script anew for ffmpeg to convert into a ``codec`` track, to ``until`` (the duration, s).

    ffmpeg's encoders keep no header. Their style is one they find by its name, else a text of
    size 0, transparent (``movtextenc.c``: measured): each event's as libass finds it, ``Default``
    its own where the script has none. An MP4 shows one text at a time: events shown together
    are one (``_together``). ``muxed``: a Matroska track's (``_lines``).
    """
    clip = _clip(until)
    kind, info, wrap, styles, events = _whole_script(data.decode(), muxed=muxed)
    lines = ["[Script Info]", *info, "", f"[{kind}]", f"Format: {_STYLES[kind]}"]
    names = _names(_STYLES[kind])[1:]
    for name, style in styles.items():
        values = [style.get(field) or _DEFAULT.get(field, "0") for field in names]
        lines.append(f"Style: {','.join([name, *values])}")
    lines += ["", "[Events]", f"Format: {_EVENT}"]
    shown: list[_Shown] = []
    left: list[str] = []
    for fields in events:
        span = _clipped(fields, clip)
        style = _style(fields.get("style", ""), styles)
        text = _text(fields["text"], codec, _Look(codec, style, styles), wrap)
        if span is not None and text:
            shown.append(_Shown(*span, style, text, fields))
    for event in _together(shown, styles, left) if codec == "mov_text" else shown:
        lines.append(_dialogue(event.fields, *event[:4]))
    return Converted("".join(f"{line}\n" for line in lines).encode(), tuple(dict.fromkeys(left)))


class _Parsed(NamedTuple):
    """What a script says that a conversion keeps."""

    kind: str  # its styles' section
    info: list[str]  # its PlayRes lines
    wrap: str  # its WrapStyle
    styles: dict[str, dict[str, str]]
    events: list[dict[str, str]]


def _whole_script(text: str, *, muxed: bool) -> _Parsed:
    kind, wrap = "V4+ Styles", ""
    info: list[str] = []
    styles = {"Default": dict[str, str]()}
    events: list[dict[str, str]] = []
    for line in _lines(text, muxed=muxed):
        if line.section == "script info":
            said = _header(line.text)
            if said.startswith("PlayRes"):
                info.append(said)
            elif found := _WRAP_STYLE.match(said):
                wrap = found[1]
        elif line.word == "[" and line.section == "v4 styles":
            kind = "V4 Styles"
        elif line.word == "Style" and line.fields is not None and "name" in line.fields:
            styles[line.fields["name"].lstrip("*")] = line.fields
        elif line.word == "Dialogue" and line.section == "events" and line.fields is not None:
            events.append(line.fields)
    return _Parsed(kind, info, wrap, styles, events)


class _Shown(NamedTuple):
    """An event converted: its times (cs), its style, its text, its other fields."""

    start: int
    end: int
    style: str
    text: str
    fields: dict[str, str]


def _together(
    events: list[_Shown], styles: dict[str, dict[str, str]], left: list[str]
) -> Iterator[_Shown]:
    """The events one at a time: those shown together one text, a line each, the same words once.

    Two at once, ffmpeg's MP4 muxer gives the first no length: never shown (measured). The same
    words at once are a sign's layers. What would pass an MP4 text's most bytes is ``left``.
    """
    events = sorted(events, key=lambda event: event.start)  # stably: the file's order kept
    waiting = iter([*events, None])
    ahead = next(waiting)
    now: list[_Shown] = []
    start = 0
    while now or ahead is not None:
        if ahead is not None and (not now or ahead.start == start):
            start = ahead.start
            now.append(ahead)
            ahead = next(waiting)
            continue
        end = min(event.end for event in now)
        end = end if ahead is None else min(end, ahead.start)
        words: dict[str, _Shown] = {}
        for event in now:
            _ = words.setdefault(_BLOCK.sub("", event.text), event)
        first, *others = words.items()
        size = len(first[0].encode())
        text = first[1].text
        for said, event in others:
            size += len(said.encode()) + 1  # its line's end
            if size > _MOST:
                left.append(said)
                continue
            style = _Look("mov_text", event.style, styles).said()
            text += f"\\N{{\\r{event.style}{style}}}{event.text}"
        yield _Shown(start, end, first[1].style, text, first[1].fields)
        now = [event for event in now if event.end > end]
        start = end


def _style(name: str, styles: dict[str, dict[str, str]]) -> str:
    """The style libass finds by ``name`` (``ass_lookup_style``)."""
    name = name.lstrip("*")
    return name if name in styles else "Default"


def _pieces(text: str) -> Iterator[tuple[str, str]]:
    r"""An event's text as libass reads it: ``("\\", "N")``, ``("{", block)`` or ``("", text)``.

    A ``{`` opens a block only before a ``}``.
    """
    cut = text.rfind("}") + 1
    for part, pattern in ((text[:cut], _PIECE), (text[cut:], _UNCLOSED)):
        for found in pattern.finditer(part):
            escape, block, plain = found.groups()
            yield ("\\", escape) if escape else ("{", block) if plain is None else ("", plain)


def _shown(text: str) -> str:
    """An event's text for a note: without its blocks."""
    return "".join(
        piece if not kind else f"\\{piece}" for kind, piece in _pieces(text) if kind != "{"
    )


class _Look:
    """An event's switches as libass has them, for an encoder that reads fewer."""

    def __init__(self, codec: str, style: str, styles: dict[str, dict[str, str]]) -> None:
        """At the event's start: its ``style``'s own."""
        self._codec: str = codec
        self._styles: dict[str, dict[str, str]] = styles
        self._own: str = style
        self._now: dict[str, bool] = self._switches(style)
        self._style: str = style

    def _switches(self, style: str) -> dict[str, bool]:
        fields = self._styles[style]
        return {tag: _whole(fields.get(name, "")) != 0 for tag, name in _SWITCHES.items()}

    def tags(self, tags: str) -> str:
        """A block's tags: each switch that changes one, by 0 or 1; the rest as written."""
        return _LOOK.sub(self._read, tags)

    def _read(self, tag: re.Match[str]) -> str:
        return self._returned(tag[3]) if tag[1] is None else self._set(tag)

    def _set(self, tag: re.Match[str]) -> str:
        name, value = tag[1], int(tag[2]) if tag[2] else -1
        if value in {0, 1}:
            on = value == 1
        elif name == "b" and value >= _LEAST_WEIGHT:
            on = value >= _BOLD
        else:  # none libass takes: the style's own
            on = self._switches(self._style)[name]
        if on is self._now[name]:
            return ""
        self._now[name] = on
        return f"\\{name}{int(on)}"

    def _returned(self, name: str) -> str:
        r"""``\r``: a style the script has, else the event's; its switches said for an MP4.

        ffmpeg's return there clears none that is on (``mov_text_style_set``).
        """
        name = name.strip(" \t")
        self._style = name if name in self._styles else self._own
        self._now = self._switches(self._style)
        return f"\\r{name if name in self._styles else ''}{self.said()}"

    def said(self) -> str:
        """The switches an MP4 holds, each by 0 or 1; none for another."""
        if self._codec != "mov_text":
            return ""
        return "".join(f"\\{tag}{int(self._now[tag])}" for tag in "biu")


def _text(text: str, codec: str, look: _Look, wrap: str) -> str:
    r"""An event's text for a ``codec`` track as libass draws it; empty where it draws none.

    ffmpeg's encoders write a block they do not open (``{note}``), ``\h``, ``\{`` and ``\}`` and a
    drawing's commands as text, end the text at a ``{\`` no ``}`` closes, and break a line at a
    ``\n``, which libass draws as a space but in the ``wrap`` style 2.
    """
    out: list[str] = []
    drawing = shown = False
    style = wrap
    for kind, piece in _pieces(text):
        if kind == "{":
            tags = piece[piece.find("\\") :] if "\\" in piece else ""
            for found in _DRAWING.finditer(tags):
                drawing = int(found[1] or 0) > 0
            for found in _WRAP.finditer(tags):
                style = found[1] if found[1] in {"0", "1", "2", "3"} else wrap
            if tags := look.tags(tags):
                out.append(f"{{{tags}}}")
            continue
        if drawing:
            continue
        if kind and (piece == "N" or (piece == "n" and style == _BREAKS)):
            out.append("\\N")
            continue
        plain = {"h": "\u00a0", "n": " "}.get(piece, piece) if kind else piece
        shown = shown or bool(plain.strip())
        if codec == "webvtt":  # ffmpeg's encoder escapes nothing
            plain = plain.translate(_REFERENCES)
        out.append(plain.replace("{", "{" + _WJ))
    return "".join(out) if shown else ""
