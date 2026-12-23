"""WebVTT, by the W3C's syntax: ``&``, ``<`` and ``>`` references, a look past b, i, u a class.

Each class is ruled in a ``STYLE`` block: Chromium draws none of the W3C's own colours, and no tag
says a strike, a font or a size (``subtitle-mappings``' measurements).
"""

import re
from typing import Final

from subverter.markup import Markup
from subverter.styled import Look
from subverter.transcript import Reading
from subverter.writers.parts import Form, Holds, Part, decimal, remarks, stamp

__all__ = ["FORM"]

_REFERENCES: Final = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})
_ROWS: Final = ("", "line:50%", "line:0")  # the bottom's, the default
_COLUMNS: Final = ("align:left", "", "align:right")
_BLOCK: Final = re.compile(r"(?:STYLE|REGION)[ \t\f]*(?:\n|\Z)")
_UNQUOTED: Final = re.compile(r'["\\{};,<>\n]')  # what a rule's quoted name would need escaped


def _write(reading: Reading, parts: list[Part]) -> str:
    own = FORM.owns(reading)
    title = _outside(reading.title.replace("\n", " "))
    signature = f"WEBVTT - {title}" if title else "WEBVTT"
    header = list(reading.header) if own else []
    if header and not _BLOCK.match(header[0]):  # its lines under the signature
        signature += f"\n{header.pop(0)}"
    classes: dict[str, str] = {}
    fonts: dict[str, str] = {}
    cues: list[tuple[int, str]] = []
    for part in parts:
        if own:
            cues.append((part.at, _cue(part, part.cue.text, part.cue.settings)))
            continue
        text = "".join(_marked(*run, classes, fonts) for run in part.styled.runs)
        if text and part.speaker:
            text = f"<v {part.speaker.translate(_REFERENCES)}>{text}</v>"
        row, column = divmod(part.styled.place - 1, 3)
        cues.append((part.at, _cue(part, text, f"{_ROWS[row]} {_COLUMNS[column]}".strip())))
    if classes:
        rules = "\n".join(f"::cue(.{name}) {{ {rule} }}" for name, rule in classes.items())
        header.append(f"STYLE\n{rules}")
    notes = [(before, _note(text)) for before, text in remarks(reading)]
    # a comment first, before the cue it stands before
    blocks = [text for _, text in sorted([*notes, *cues], key=lambda block: block[0])]
    return "\n\n".join([signature, *header, *blocks]) + "\n"


def _cue(part: Part, text: str, settings: str) -> str:
    times = f"{stamp(part.start, '.')} --> {stamp(part.end, '.')} {settings}".rstrip()
    lines = [part.cue.identifier, times, text]
    return "\n".join(line for line in lines if line)


def _note(text: str) -> str:
    return "NOTE" + ("\n" if "\n" in text else " ") + _outside(text) if text else "NOTE"


def _outside(text: str) -> str:
    """A text outside a cue: an arrow in it would be a timing line's, and no reference is read."""
    return text.replace("-->", "->")


def _marked(text: str, look: Look, classes: dict[str, str], fonts: dict[str, str]) -> str:
    """A run in its tags; ``classes``, its rules by their names, those it needs added."""
    needed: dict[str, str] = {}
    if look.colour:
        needed[f"c{look.colour[1:]}"] = f"color: {look.colour}"
    if look.strike:
        needed["strike"] = "text-decoration: line-through"
    if look.font:
        name = fonts.setdefault(look.font, f"font{len(fonts) + 1}")
        needed[name] = f'font-family: "{_UNQUOTED.sub("", look.font)}"'
    if (size := decimal(look.size * 100)) != "100":
        needed[f"size{size.replace('.', '-')}"] = f"font-size: {size}%"
    classes |= needed
    text = text.translate(_REFERENCES)
    if needed:
        text = f"<c.{'.'.join(needed)}>{text}</c>"
    for tag, on in (("u", look.underline), ("i", look.italic), ("b", look.bold)):
        text = f"<{tag}>{text}</{tag}>" if on else text
    return text


FORM: Final = Form(
    "WebVTT",
    frozenset(
        (
            Holds.TIMES,
            Holds.BREAKS,
            Holds.LOOKS,
            Holds.PLACES,
            Holds.SPEAKERS,
            Holds.IDENTIFIERS,
            Holds.COMMENTS,
            Holds.TITLE,
        )
    ),
    _write,
    Markup.WEBVTT,
)
