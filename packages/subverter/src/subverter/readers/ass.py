"""ASS and SSA, their lines as libass reads them (``subverter.script``): each ``Dialogue:`` a cue.

Its encodings a SubRip's (``bom_text``), as ffmpeg's reader recodes UTF-16; libass's own, a byte not
UTF-8 its Latin-1 character, is refused by its line instead. A file of no type, no script to
libass, is refused; ffmpeg's demuxer wants ``[Script Info]`` first too, which ffman, giving it the
file, asks. A cue's text is its event's, its blocks and escapes as written.
"""

import re
from typing import Final

from subverter._errors import counted, refuse
from subverter.markup import Markup
from subverter.readers.utf8 import bom_text, by_line, nul_notes
from subverter.script import BLANKS, UNTYPED, Line, centiseconds, lines, typed
from subverter.script import header as matched
from subverter.transcript import Comment, Cue, Event, Reading

__all__ = ["read"]

_LINE_END: Final = re.compile(r"\r\n|\r|\n")
_TITLE: Final = re.compile(r"Title:[ \t]*(.*)", re.IGNORECASE)
_BORDER: Final = "ScaledBorderAndShadow:"


def read(kind: str, data: bytes, name: str) -> Reading:
    """An ``ass`` or ``ssa`` file's events, drawn or commented; its other lines its header."""
    text = bom_text(data, name, lambda whole: len(_LINE_END.split(whole)))
    whole = by_line(list(enumerate(_LINE_END.split(text), 1)), name)
    text = "\n".join(whole.texts)
    if not typed(text):
        article = "an SSA" if kind == "ssa" else "an ASS"
        refuse(f"not {article} file: {name} ({UNTYPED})")
    cues: list[Cue] = []
    comments: list[Comment] = []
    others: list[Line] = []
    commas: list[tuple[int, str]] = []
    stray: list[tuple[int, str]] = []
    custom = False  # an order of its own
    for at, line in enumerate(lines(text), 1):
        if line.fields is not None and line.section == "events":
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
        else:
            others.append(line)
    title, header = _header(others, custom=custom)
    why = "timed with a comma, read as its point (libass reads none)"
    return Reading(
        f".{kind}",
        has_words=False,
        cues=tuple(cues),
        markup=Markup.ASS,
        notes=counted(commas, f"events {why}")
        + counted(stray, "event lines dropped, of no text or outside [Events]")
        + nul_notes(whole.nuls),
        title=title,
        header=header,
        comments=tuple(comments),
    )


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
        fields.get("style") or "Default",
        (left, right, vertical),
        fields.get("effect", ""),
    )
    return Cue(
        start, end, fields["text"], speaker=fields.get("name", "").rstrip(BLANKS), event=event
    )
