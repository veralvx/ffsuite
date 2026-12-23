r"""SubRip, written so that ffmpeg, libass and VLC read each text as it is.

No reader has an escape for a tag, and only libass one for a brace, ``\{``, where a ``}`` comes
after (VLC shows its ``\``). So where a reader would still read one, a word joiner (U+2060, drawn as
nothing) breaks it: after a ``<`` a tag follows, a ``\`` an escape, a ``{`` ffmpeg's decoder
drops to its ``}``; and first in a line a reader may take for a timing line, a number then an arrow.
"""

import re
from typing import Final

from subverter.markup import STYLE, TAG_OPENER, Markup
from subverter.styled import Look, Run
from subverter.styled.form import BOTTOM, PLAIN
from subverter.transcript import Reading
from subverter.writers.parts import Form, Holds, Part, stamp

__all__ = ["FORM"]

_WJ: Final = "\u2060"
_TAGGED: Final = re.compile(TAG_OPENER)
_ESCAPED: Final = re.compile(r"\\(?=[Nnh{}])")
_DROPPED: Final = re.compile(rf"\{{(?={STYLE}|\\)")
_TIMING: Final = re.compile(r"^(?=[^\S\n]*[+-]?[0-9].*-->)", re.MULTILINE)
_SIZE: Final = 16  # ffmpeg's own, a <font size>'s scale (``ASS_DEFAULT_FONT_SIZE``)


def _write(reading: Reading, parts: list[Part]) -> str:
    own = FORM.owns(reading)
    cues: list[str] = []
    for number, part in enumerate(parts, 1):
        times = f"{stamp(part.start, ',')} --> {stamp(part.end, ',')}"
        if own and part.cue.settings:
            times += f"  {part.cue.settings}"
        text = part.text if own else _text(part.styled.runs, part.styled.place)
        cues.append(f"{number}\n{times}\n{text}\n")
    return "\n".join(cues)


def _text(runs: tuple[Run, ...], place: int) -> str:
    whole = "".join(_marked(run, last=k == len(runs)) for k, run in enumerate(runs, 1))
    whole = _TIMING.sub(_WJ, whole)
    return whole if place == BOTTOM else f"{{\\an{place}}}{whole}"


def _marked(run: Run, *, last: bool) -> str:
    """A run in its tags, its characters none of a reader's."""
    text = _ESCAPED.sub("\\\\" + _WJ, _TAGGED.sub("<" + _WJ, run.text))
    if not last or run.look != PLAIN:  # a tag, a block to libass, comes next: each has its "}"
        cut = len(text)
        text += _WJ if text.endswith("\\") else ""
    else:  # past the last "}" a "{" opens nothing
        cut = text.rfind("}") + 1
    text = text[:cut].replace("{", "\\{") + text[cut:]
    return _tags(run.look, _DROPPED.sub("{" + _WJ, text))  # a "{" before an escaped one, too


def _tags(look: Look, text: str) -> str:
    for tag, on in (
        ("s", look.strike),
        ("u", look.underline),
        ("i", look.italic),
        ("b", look.bold),
    ):
        text = f"<{tag}>{text}</{tag}>" if on else text
    size = max(round(look.size * _SIZE), 1)  # a 0 is the style's own (libass)
    font = f' color="{look.colour}"' if look.colour else ""
    font += f' face="{look.font}"' if look.font else ""
    font += f' size="{size}"' if size != _SIZE else ""
    return f"<font{font}>{text}</font>" if font else text


FORM: Final = Form(
    "SubRip",
    frozenset((Holds.TIMES, Holds.BREAKS, Holds.LOOKS, Holds.PLACES)),
    _write,
    Markup.SUBRIP,
)
