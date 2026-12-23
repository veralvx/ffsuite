r"""ASS as libass, ffmpeg, VLC and Aegisub all read it: the ``ass`` skill's rules.

An ASS's or SSA's own is its header and its events' texts as written, its events in the standard
order, an SSA's styles made ASS's. Another's is one style, ffmpeg's own (Arial 16 of 288 lines, its
outline 1, its margins 10) at 1080 lines, each look tags. A word joiner (U+2060) breaks a ``\``
before what libass would read with it; a ``{`` and a ``}`` are escaped.

By word, each word has a ``\k``, and so has each gap. A word to come is in the style's
SecondaryColour, the grey Chromium draws a WebVTT's in (``video::cue(:future)``); at its start it
takes its own colour, at once.
"""

import re
from bisect import bisect_left
from dataclasses import replace
from typing import Final, cast

from subverter.markup import WJ, Markup
from subverter.script import EVENT, STYLES, declared, lines, names, number
from subverter.script import stamp as clock
from subverter.styled import Look, Run
from subverter.styled.ass import ssa_place
from subverter.styled.form import BOTTOM, PLAIN, tidy
from subverter.transcript import Cue, Event, Reading
from subverter.writers.parts import Form, Holds, Part, decimal, remarks
from subverter.writers.words import Timed, losses, timed, units

__all__ = ["FORM", "WORDS"]

_ESCAPED: Final = re.compile(r"\\(?=[Nnh{}])")
_SIZE: Final = 60  # 16 * 1080 / 288
_COLOURS: Final = "&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000"
_HEADER: Final = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: {STYLES["V4+ Styles"]}
Style: Default,Arial,{_SIZE},{_COLOURS},0,0,0,0,100,100,0,0,1,3.75,0,2,38,38,38,1"""
_TO_COME: Final = _COLOURS.replace("FFFFFF,&H00FFFFFF", "FFFFFF,&H00808080")
_CENTISECOND: Final = 10  # ms
_PIECE: Final = re.compile(r"[ \n]+|[^ \n]+[ \n]*")  # a word and the blanks after it
_EVENT: Final = Event("0", "Default", ("0", "0", "0"), "")
_PLAIN: Final = Cue(None, None, "")
_MARKED: Final = re.compile(r"Marked=.*", re.IGNORECASE)  # an SSA event's first field
_TYPE: Final = re.compile(r"ScriptType:.*")


def _write(reading: Reading, parts: list[Part], *, by_word: bool = False) -> str:
    own = (WORDS if by_word else FORM).owns(reading)
    title = " ".join(reading.title.split())
    header = _HEADER.replace(_COLOURS, _TO_COME) if by_word else _HEADER
    header = header.replace("\n", f"\nTitle: {title}\n", 1) if title else header
    groups = [[("", part.styled.runs)] for part in parts]
    if by_word and not own:
        words = timed(reading, parts, _CENTISECOND)
        groups = [_sung(one) or plain for one, plain in zip(words, groups, strict=True)]
    if own:
        header = _header(reading.header) if reading.header else header
        said = [
            (c.before, _event("Comment", c.cue, c.cue.start, c.cue.end, c.cue.text))
            for c in reading.comments
        ]
    else:
        said = _remarks(reading, parts)
    events = [
        (
            part.at,
            _event(
                "Dialogue",
                replace(part.cue, speaker=part.speaker),
                part.start,
                part.end,
                part.text if own else _text(group, part.styled.place),
            ),
        )
        for part, group in zip(parts, groups, strict=True)
    ]
    # a comment first, before the event it stands before
    lines = [line for _, line in sorted([*said, *events], key=lambda event: event[0])]
    return "\n".join([header, "", "[Events]", f"Format: {EVENT}", *lines]) + "\n"


def _remarks(reading: Reading, parts: list[Part]) -> list[tuple[int, str]]:
    """Another format's comments, each of no length where the cue after it starts."""
    last = max((part.end for part in parts), default=None)
    said: list[tuple[int, str]] = []
    for before, text in remarks(reading):
        after = bisect_left(parts, before, key=lambda part: part.at)
        at = parts[after].start if after < len(parts) else last
        said.append(
            (before, _event("Comment", _PLAIN, at, at, _text([("", tidy([Run(text)]))], BOTTOM)))
        )
    return said


def _event(word: str, cue: Cue, start: int | None, end: int | None, text: str) -> str:
    event = cue.event or _EVENT
    name = cue.speaker.replace(",", ";")  # its field's end: as Aegisub writes one
    times = [clock(((ms or 0) + 5) // 10) for ms in (start, end)]  # each alone, half up
    layer = _MARKED.sub("0", event.layer)
    values = [layer, *times, event.style, name, *event.margins, event.effect, text]
    return f"{word}: {','.join(values)}"


def _header(header: tuple[str, ...]) -> str:
    """A script's own header; an SSA's an ASS's, its styles as libass reads them."""
    found: list[str] = []
    for line in lines("\n".join(header)):
        text = line.text
        if line.section == "script info":
            text = _TYPE.sub("ScriptType: v4.00+", text)
        elif line.section == "v4 styles" and line.word == "[":
            text = "[V4+ Styles]"
        elif line.section == "v4 styles" and line.word == "Format":
            text = f"Format: {STYLES['V4+ Styles']}"
        elif line.section == "v4 styles" and line.fields is not None:
            text = _style(declared(line.fields))
        found.append(text)
    return "\n".join(found[:-1])  # past the last line's end, none


def _style(fields: dict[str, str]) -> str:
    """An SSA style as an ASS's (``process_style``): its outline its back's colour, half clear."""
    alpha = min(max(number(fields["alphalevel"]), 0), 0xFF) << 24
    colours = {
        name: f"&H{alpha | number(fields[source]) & 0xFFFFFF:08X}"
        for name, source in (
            ("primarycolour", "primarycolour"),
            ("secondarycolour", "secondarycolour"),
            ("outlinecolour", "backcolour"),
        )
    }
    colours["backcolour"] = f"&H{0x80000000 | number(fields['backcolour']) & 0xFFFFFF:08X}"
    fields = fields | colours | {"alignment": str(ssa_place(number(fields["alignment"])))}
    return "Style: " + ",".join(fields.get(name, "0") for name in names(STYLES["V4+ Styles"]))


type _Group = tuple[str, tuple[Run, ...]]  # a karaoke tag, or none, and what it times


def _sung(found: Timed) -> list[_Group]:
    """A text's words in their tags, each from where the last ends; none for one of no time."""
    groups: list[_Group] = []
    last = found.part.start

    def until(ms: int, runs: tuple[Run, ...]) -> None:
        nonlocal last
        length = (ms - last) // _CENTISECOND
        groups.extend(_lit(length, runs) or [(f"\\k{length}", ())])
        last = ms

    said = units(found)
    nexts = [*(unit.start for unit in said[1:]), found.part.end]
    for unit, after in zip(said, nexts, strict=False):
        if last < unit.start:  # the first's
            until(unit.start, ())
        if unit.end < after:
            until(unit.end, unit.runs)
            until(after, unit.gap)
        else:
            until(after, unit.runs + unit.gap)
    return groups


def _lit(length: int, runs: tuple[Run, ...]) -> list[_Group]:
    r"""What a ``\k`` times, the ``\k`` said again at each look and word in it.

    libass times a run of one look and one line by its own tag (``split_style_runs``,
    ``trim_whitespace``), one of none where the syllable before it ends: so ``\k-N\kN``, back to
    this one's start. A line may break, by its width, at any blank.
    """
    texts = [
        run._replace(text=piece)
        for run in runs
        for piece in cast("list[str]", _PIECE.findall(run.text))
    ]
    again = f"\\k-{length}\\k{length}"
    return [
        (again if k and run.text.strip() else "" if k else f"\\k{length}", (run,))
        for k, run in enumerate(texts)
    ]


def _text(groups: list[_Group], place: int) -> str:
    """A text in tags: at each run, what of its look is not the run's before."""
    found = "" if place == BOTTOM else f"{{\\an{place}}}"
    look = PLAIN
    for tag, runs in groups:
        first = tag
        for run in runs or (Run("", look),):
            if tags := first + _tags(look, run.look):
                found += WJ if found.endswith("\\") else ""
                found += f"{{{tags}}}"
            text = _ESCAPED.sub(r"\\" + WJ, run.text)
            found += text.replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")
            look, first = run.look, ""
    return found


def _tags(before: Look, look: Look) -> str:
    """The tags from one look to another; one of no value, the style's own."""
    tags = [
        f"\\{name}{int(on)}"
        for name, was, on in (
            ("b", before.bold, look.bold),
            ("i", before.italic, look.italic),
            ("u", before.underline, look.underline),
            ("s", before.strike, look.strike),
        )
        if on != was
    ]
    if look.colour != before.colour:
        red, green, blue = (look.colour[k : k + 2] for k in (1, 3, 5))
        tags.append(f"\\c&H{blue}{green}{red}&".upper().replace("\\C", "\\c") if red else "\\c")
    if look.font != before.font:
        tags.append(f"\\fn{look.font}")
    if look.size != before.size:
        tags.append(f"\\fs{'' if look.size == 1 else decimal(look.size * _SIZE)}")
    return "".join(tags)


FORM: Final = Form(
    "ASS",
    frozenset(
        (
            Holds.TIMES,
            Holds.BREAKS,
            Holds.LOOKS,
            Holds.PLACES,
            Holds.SPEAKERS,
            Holds.COMMENTS,
            Holds.TITLE,
        )
    ),
    _write,
    Markup.ASS,
)
WORDS: Final = Form(
    "ASS by word",
    FORM.holds | {Holds.WORDS},
    lambda reading, parts: _write(reading, parts, by_word=True),
    Markup.ASS,
    words=True,
    by_word=True,
    losses=lambda reading, parts: (
        [] if WORDS.owns(reading) else losses(timed(reading, parts, _CENTISECOND))
    ),
)
