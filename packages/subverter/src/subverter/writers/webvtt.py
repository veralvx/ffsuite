"""WebVTT, by the W3C's syntax: ``&``, ``<`` and ``>`` references, a look past b, i, u a class.

Each class is ruled in a ``STYLE`` block: Chromium draws none of the W3C's own colours, and no tag
says a strike, a font or a size (``subtitle-mappings``' measurements).

By word, a timestamp before each word but one its cue starts with, and one where a word ends before
the next; each word in a ``<c>``, as browsers draw no bare text's (``:past``, ``:future``).
"""

import re
from collections.abc import Callable
from typing import Final

from subverter.markup import REFERENCES, WJ, Markup
from subverter.styled import Look, Run
from subverter.transcript import Reading
from subverter.writers.parts import Form, Holds, Part, decimal, noted, remarks, stamp
from subverter.writers.words import Timed, losses, timed, units

__all__ = ["FORM", "WORDS"]

_ROWS: Final = ("", "line:50%", "line:0")  # the bottom's, the default
_COLUMNS: Final = ("align:left", "", "align:right")
_ARROW: Final = re.compile("--(?=>)")


def _write(reading: Reading, parts: list[Part], *, by_word: bool = False) -> str:
    own = (WORDS if by_word else FORM).owns(reading)
    words = timed(reading, parts) if by_word and not own else None
    title = reading.title.replace("\n", " ")
    signature = f"WEBVTT - {title}" if title else "WEBVTT"
    shares = FORM.shares(reading)
    under, *header = reading.header if shares and reading.header else ("",)
    # else its looks are written, which its rules would draw twice
    header = header if own else [block for block in header if not _is_styles(block)]
    if under:
        signature += f"\n{under}"
    classes: dict[str, str] = {}
    fonts: dict[str, str] = {}
    cues: list[tuple[int, str]] = []

    def drawn(runs: tuple[Run, ...]) -> str:
        return "".join(_marked(*run, classes, fonts) for run in runs)

    for k, part in enumerate(parts):
        if own:
            cues.append((part.at, _cue(part, part.text, part.cue.settings)))
            continue
        text = _worded(words[k], drawn) if words else ""
        text = text or drawn(part.styled.runs)
        if text and part.speaker:
            text = f"<v {part.speaker.translate(REFERENCES)}>{text}</v>"
        row, column = divmod(part.styled.place - 1, 3)
        place = f"{_ROWS[row]} {_COLUMNS[column]}".strip()
        cues.append((part.at, _cue(part, text, part.cue.settings if shares else place)))
    if classes:
        rules = "\n".join(f"::cue(.{name}) {{ {rule} }}" for name, rule in classes.items())
        # a colour of ours would else hide the browser's own grey: a rule of a file's wins
        future = "\n::cue(:future) { color: gray }" if words is not None else ""
        header.append(f"STYLE\n{rules}{future}")
    notes = [(before, _note(text)) for before, text in remarks(reading)]
    # a comment first, before the cue it stands before
    blocks = [text for _, text in sorted([*notes, *cues], key=lambda block: block[0])]
    return "\n\n".join([signature, *header, *blocks]) + "\n"


def _is_styles(block: str) -> bool:
    return block.startswith("STYLE")


def _losses(reading: Reading, parts: list[Part]) -> list[str]:
    """What writing by word a text not timed so loses."""
    if WORDS.owns(reading):
        return []
    blocks = [block for block in reading.header if _is_styles(block)]
    blocks = blocks if FORM.shares(reading) else []
    what = "STYLE blocks not copied, their texts' looks written as classes"
    return [*noted(blocks, what), *losses(timed(reading, parts))]


def _worded(found: Timed, drawn: Callable[[tuple[Run, ...]], str]) -> str:
    """A text with its words' timestamps; empty for one of no word's time."""
    text = ""
    last = found.part.start  # no timestamp of the cue's own start (W3C: each past it)
    for unit in units(found):
        text += f"<{stamp(unit.start, '.')}>" if unit.start > last else ""
        text += f"<c>{drawn(unit.runs)}</c>"
        last = unit.start
        if unit.end < unit.after:
            text += f"<{stamp(unit.end, '.')}>"
            last = unit.end
        text += drawn(unit.gap)
    return text


def _cue(part: Part, text: str, settings: str) -> str:
    times = f"{stamp(part.start, '.')} --> {stamp(part.end, '.')} {settings}".rstrip()
    lines = [part.cue.identifier, times, text]
    return "\n".join(line for line in lines if line)


def _note(text: str) -> str:
    """A comment: an arrow in it, a timing line's, broken; no reference in it is read."""
    return (
        "NOTE" + ("\n" if "\n" in text else " ") + _ARROW.sub("--" + WJ, text) if text else "NOTE"
    )


def _marked(text: str, look: Look, classes: dict[str, str], fonts: dict[str, str]) -> str:
    """A run in its tags; ``classes``, its rules by their names, those it needs added."""
    needed: dict[str, str] = {}
    if look.colour:
        needed[f"c{look.colour[1:]}"] = f"color: {look.colour}"
    if look.strike:
        needed["strike"] = "text-decoration: line-through"
    if look.font:
        name = fonts.setdefault(look.font, f"font{len(fonts) + 1}")
        needed[name] = f'font-family: "{look.font}"'
    if (size := decimal(look.size * 100)) != "100":
        needed[f"size{size.replace('.', '-')}"] = f"font-size: {size}%"
    classes |= needed
    text = text.translate(REFERENCES)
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
WORDS: Final = Form(
    "WebVTT by word",
    FORM.holds | {Holds.WORDS},
    lambda reading, parts: _write(reading, parts, by_word=True),
    Markup.WEBVTT,
    words=True,
    by_word=True,
    losses=_losses,
)
