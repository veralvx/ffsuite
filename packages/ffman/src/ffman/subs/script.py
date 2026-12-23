r"""An ASS or SSA read as libass draws it, and written so that ffmpeg reads the same.

A burn is libass's reading of the script whole (``ass.c``, 0.17.5); an attached track is ffmpeg's
(``libavformat/assdec.c``, n9.0.2): its demuxer takes an event only in the standard fields' order,
its line ended by LF, and its encoders for MP4 and WebM find styles and blocks by rules of their
own (``ass_split.c``). libass's reading is the one kept: what a burn draws, an attached track shows.

Its lines are read by ``subverter.script``, as subverter's ASS reader reads them.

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

from subverter import script as libass

from ffman.errors import shown as quoted

_WJ: Final = "\u2060"  # a word joiner, as srt.py's: a "{" no reader opens a block at
# a line both read alike: ffmpeg's ``sscanf``, and its layer at the tenth character
_ALIKE: Final = re.compile(
    r"Dialogue: +[^, ][^,]*(?:,\d{1,9}:\d{1,9}:\d{1,9}\.\d{1,9}){2},", re.ASCII
)
# a switch, its value and what follows to the next tag -- ffmpeg cuts a text at a value it reads
# in part (``\b100``, ``\i1 x``) -- or a return to a style
_LOOK: Final = re.compile(r"\\([bius])[ \t]*(?:(\d{1,9})[^\\]*|(?=\\|$))|\\r([^\\]*)")
_SWITCHES: Final = {"b": "bold", "i": "italic", "u": "underline", "s": "strikeout"}
_BLOCK: Final = re.compile(r"\{\\[^}]*\}")  # in a text converted: no other "{" has a "\" after it
_MOST: Final = 65535  # the bytes of an MP4's text: its length's 16 bits (movtextenc.c)
_DRAWING: Final = re.compile(r"\\p(?!os|bo)[ \t]*(\d{0,9})")  # none, or below 0: 0
_WRAP: Final = re.compile(r"\\q[ \t]*(\d{0,9})")
_WRAP_STYLE: Final = re.compile(rf"WrapStyle:{libass.NUMBER}")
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


def read(data: bytes) -> Script:
    """What of a script (UTF-8) libass draws, and the texts it does not."""
    drawn = False
    commas: list[str] = []
    reversed_: list[str] = []
    stray: list[str] = []
    for line in libass.lines(data.decode()):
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
    return libass.centiseconds(fields.get("start", "")), libass.centiseconds(fields.get("end", ""))


def burned(data: bytes) -> bytes:
    """The copy libass is given: each comma before a time's fraction a point."""
    return "".join(line.text + line.end for line in libass.lines(data.decode())).encode()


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
    values = [fields.get("layer") or "0", libass.stamp(start), libass.stamp(end), style]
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
    for line in libass.lines(data.decode()):
        text = line.text
        if line.section == "script info" and libass.header(text).startswith(
            "ScaledBorderAndShadow:"
        ):
            scaled = True
        if line.word == "Format" and not line.alike:
            text, custom = f"Format: {libass.EVENT}", True
        elif line.word == "Dialogue" or (line.word == "Comment" and not line.alike):
            text = _event(line, clip)
        lines.append(text + ("\n" if line.end == "\r" else line.end))
    if custom and not scaled:  # libass's default for an order of its own, now the standard
        lines.append("\n[Script Info]\nScaledBorderAndShadow: yes\n")
    return "".join(lines).encode()


def _event(line: libass.Line, clip: int) -> str:
    """An event's line for ffmpeg's demuxer: as it is, in the standard order, or a comment."""
    fields = line.fields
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
            if len(args) <= _PAIR:
                args = ["0", str(length), *args]
            elif not libass.whole(args[1]):
                args[1] = str(length)
        elif tag == "move" and len(args) in {_MOVE, _MOVE + 2}:
            if all(libass.whole(time) <= 0 for time in args[_MOVE:]):
                args = [*args[:_MOVE], "0", str(length)]
        elif tag != "move":
            tag = "fade"
            if len(args) == _PAIR:
                args = ["255", "0", "255", "-1", *args, "-1"]
            if len(args) == _FADE and libass.whole(args[3]) == libass.whole(args[6]) == -1:
                args = [*args[:3], "0", args[4], str(length - libass.whole(args[5])), str(length)]
        return f"\\{tag}({','.join(args)}{found[3]}"

    return "".join(
        f"{{{_TIMED.sub(given, piece)}}}" if kind == "{" else f"{kind}{piece}"
        for kind, piece in libass.pieces(text)
    )


class Converted(NamedTuple):
    """A script written anew, and the texts it has no room for."""

    data: bytes
    left: tuple[str, ...] = ()


def converted(data: bytes, until: Fraction | None, codec: str, *, muxed: bool) -> Converted:
    """A script anew for ffmpeg to convert into a ``codec`` track, to ``until`` (the duration, s).

    ffmpeg's encoders keep no header. Their style is one they find by its name, else a text of
    size 0, transparent (``movtextenc.c``: measured): each event's as libass finds it, ``Default``
    its own where the script has none. An MP4 shows one text at a time: events shown together
    are one (``_together``). ``muxed``: a Matroska track's (``libass.lines``).
    """
    clip = _clip(until)
    kind, info, wrap, styles, events = _whole_script(data.decode(), muxed=muxed)
    lines = ["[Script Info]", *info, "", f"[{kind}]", f"Format: {libass.STYLES[kind]}"]
    names = libass.names(libass.STYLES[kind])[1:]
    for name, style in styles.items():
        values = [style.get(field) or libass.DEFAULT.get(field, "0") for field in names]
        lines.append(f"Style: {','.join([name, *values])}")
    lines += ["", "[Events]", f"Format: {libass.EVENT}"]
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
    for line in libass.lines(text, muxed=muxed):
        if line.section == "script info":
            said = libass.header(line.text)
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


def _shown(text: str) -> str:
    """An event's text for a note: without its blocks."""
    return "".join(
        piece if not kind else f"\\{piece}" for kind, piece in libass.pieces(text) if kind != "{"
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
        return {tag: libass.whole(fields.get(name, "")) != 0 for tag, name in _SWITCHES.items()}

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
    for kind, piece in libass.pieces(text):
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
