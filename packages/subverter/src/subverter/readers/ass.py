"""ASS and SSA, their lines as libass reads them (``subverter.script``): each ``Dialogue:`` a cue.

Its encodings a SubRip's (``bom_text``), as ffmpeg's reader recodes UTF-16; libass's own, a byte not
UTF-8 its Latin-1 character, is refused by its line instead. A file of no type, no script to
libass, is refused; ffmpeg's demuxer wants ``[Script Info]`` first too, which ffman, giving it the
file, asks. An event before its style's line is of it, as ffmpeg's demuxer has it, writing the
styles first (libass alone seeks the style there and then). A cue's text is its event's, its
blocks and escapes as written.
"""

import re
from typing import Final

from subverter._errors import counted, refuse
from subverter.markup import Markup
from subverter.readers.utf8 import bom_text, by_line, nul_notes, split_lines
from subverter.readers.words import Marks, worded
from subverter.script import (
    BLANKS,
    DEFAULT,
    STYLES,
    UNTYPED,
    Line,
    centiseconds,
    lines,
    names,
    reads,
    typed,
)
from subverter.script import header as matched
from subverter.styled.ass import sung
from subverter.transcript import Comment, Cue, Event, Reading

__all__ = ["read"]

_TITLE: Final = re.compile(r"Title:[ \t]*(.*)", re.IGNORECASE)
_BORDER: Final = "ScaledBorderAndShadow:"
# libass draws an event of no ``Style`` field, its ``Format:`` naming none, in its own style, not
# in the script's Default: which no name says, so a style of it is added
_BUILT_IN: Final = "libass Default"
_STYLE: Final = STYLES["V4+ Styles"]
_OWN: Final = (
    "[V4+ Styles]",
    f"Format: {_STYLE}",
    f"Style: {','.join([_BUILT_IN, *(DEFAULT.get(name, '0') for name in names(_STYLE)[1:])])}",
)


def read(kind: str, data: bytes, name: str) -> Reading:
    """An ``ass`` or ``ssa`` file's events, drawn or commented; its other lines its header."""
    text = bom_text(data, name)
    whole = by_line(list(enumerate(split_lines(text), 1)), name)
    text = "\n".join(whole.texts)
    if not typed(text):
        article = "an SSA" if kind == "ssa" else "an ASS"
        refuse(f"not {article} file: {name} ({UNTYPED})")
    cues: list[Cue] = []
    comments: list[Comment] = []
    others: list[Line] = []
    commas: list[tuple[int, str]] = []
    stray: list[tuple[int, str]] = []
    lost: list[tuple[int, str]] = []
    before = ""  # the section a line under [Events] is written in, its own holding events alone
    custom = False  # an order of its own
    unstyled = False
    for at, line in enumerate(lines(text), 1):
        if line.fields is not None and line.section == "events":
            unstyled |= "style" not in line.fields
            cue = _cue(line.fields)
            commas += [(at, cue.text)] if line.comma else []
            if line.word == "Dialogue":
                cues.append(cue)
            else:
                comments.append(Comment(len(cues), cue))
        elif line.word in {"Dialogue", "Comment"}:
            stray.append((at, line.text))
        elif line.section == "events" and line.word:  # its header, its Format
            custom |= not line.alike
        elif line.section == "events" and _moves(before, line.text):
            lost.append((at, line.text))
        else:
            before = before if line.section == "events" else line.section
            others.append(line)
    title, header = _header(others, custom=custom)
    header += _OWN if unstyled else ()
    why = "timed with a comma, read as its point (libass reads none)"
    found = Reading(
        f".{kind}",
        has_words=False,
        cues=tuple(cues),
        markup=Markup.ASS,
        notes=counted(commas, f"events {why}")
        + counted(stray, "event lines dropped, of no text or outside [Events]")
        + counted(lost, "lines dropped, another section's under [Events], where libass reads none")
        + nul_notes(whole.nuls),
        title=title,
        header=header,
        comments=tuple(comments),
    )
    return worded(found, _marks)


def _moves(section: str, line: str) -> bool:
    """Whether a line under ``[Events]``, nothing there, would be read once in ``section``."""
    is_title = section == "script info" and _TITLE.match(matched(line)) is not None
    return section != "" and (is_title or reads(section, line))


def _marks(cue: Cue) -> Marks:
    """An event's syllables, each from its event's start."""
    start = cue.start or 0
    return ((None if at is None else start + at, text) for at, text in sung(cue.text))


def _header(others: list[Line], *, custom: bool) -> tuple[str, tuple[str, ...]]:
    """The script's title, and its lines but its events.

    ``custom``: its events in an order of their own, for which libass's ``ScaledBorderAndShadow`` is
    yes where the script says none; said, as a writer's order is the standard one.
    """
    info = [
        (k, matched(line.text)) for k, line in enumerate(others) if line.section == "script info"
    ]
    titles = [found[1].rstrip(BLANKS) for _, said in info if (found := _TITLE.match(said))]
    header = [line.text for line in others]
    if info:
        header[info[0][0]] = info[0][1]  # a BOM first
        if custom and not any(said.startswith(_BORDER) for _, said in info):
            header.insert(info[0][0] + 1, f"{_BORDER} yes")
    return titles[-1] if titles else "", tuple("\n".join(header).strip("\n").split("\n"))


def _cue(fields: dict[str, str]) -> Cue:
    """An event as a cue: its fields by the names its ``Format:`` line gives."""
    start, end = (centiseconds(fields.get(side, "")) * 10 for side in ("start", "end"))
    left, right, vertical = (fields.get(f"margin{side}") or "0" for side in "lrv")
    event = Event(
        fields.get("layer") or "0",
        fields.get("style", _BUILT_IN) or "Default",
        (left, right, vertical),
        fields.get("effect", ""),
    )
    return Cue(
        start, end, fields["text"], speaker=fields.get("name", "").rstrip(BLANKS), event=event
    )
