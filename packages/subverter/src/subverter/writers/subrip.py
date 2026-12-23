r"""SubRip, written so that ffmpeg, libass and VLC read each text as it is.

No reader has an escape for a tag, and only libass one for a brace, ``\{``, where a ``}`` comes
after (VLC shows its ``\``). So where a reader would still read one, a word joiner (U+2060, drawn as
nothing) breaks it: after a ``<`` a tag follows, a ``\`` an escape, a ``{`` ffmpeg's decoder
drops to its ``}``; and first in a line a reader may take for a timing line, a number then an arrow.

By word, OpenAI whisper's and WhisperX's ``--highlight_words``: a cue a word, its sentence with that
word in ``<u>``; between words, the sentence alone. No other look: a reader tells the cues of a
sentence by their text, so each is written alike, a joiner about every character above.
"""

import re
from typing import Final

from subverter.markup import STYLE, TAG_OPENER, Markup
from subverter.styled import Look, Run
from subverter.styled.form import BOTTOM, PLAIN
from subverter.transcript import Reading
from subverter.writers.parts import WJ, Form, Holds, Part, stamp
from subverter.writers.words import Span, losses, timed

__all__ = ["FORM", "WORDS"]

_TAGGED: Final = re.compile(rf"{TAG_OPENER}(?!{WJ})")
_ESCAPED: Final = re.compile(r"\\(?=[Nnh{}])")
_DROPPED: Final = re.compile(rf"\{{(?={STYLE}|\\)")
_TIMING: Final = re.compile(r"^(?=[^\S\n]*[+-]?[0-9].*-->)", re.MULTILINE)
_LOOSE: Final = re.compile(r"(?<=[\\{<])|(?=>)")
_UNDERLINED: Final = Look(underline=True)
_SIZE: Final = 16  # ffmpeg's own, a <font size>'s scale (``ASS_DEFAULT_FONT_SIZE``)


def _write(reading: Reading, parts: list[Part], *, by_word: bool = False) -> str:
    own = not by_word and FORM.owns(reading)
    cues: list[str] = []
    for number, part in enumerate(parts, 1):
        times = f"{stamp(part.start, ',')} --> {stamp(part.end, ',')}"
        if own and part.cue.settings:
            times += f"  {part.cue.settings}"
        text = part.text if own else _text(part.styled.runs, part.styled.place, by_word=by_word)
        cues.append(f"{number}\n{times}\n{text}\n")
    return "\n".join(cues)


def _lit(reading: Reading, parts: list[Part]) -> list[Part]:
    """A cue a word of a time, underlined; its sentence alone before, between and after them."""
    found: list[Part] = []
    for part, spans, *_ in timed(reading, parts):
        last = part.start
        for span in spans:
            if last < span.start:
                found.append(_shown(part, Span(0, 0, last, span.start)))
            found.append(_shown(part, span))
            last = span.end
        if last < part.end or not spans:
            found.append(_shown(part, Span(0, 0, last, part.end)))
    return found


def _shown(part: Part, span: Span) -> Part:
    """``part`` as its cue of ``span``: those characters underlined."""
    text, (at, to, start, end) = part.text, span
    pieces = (Run(text[:at]), Run(text[at:to], _UNDERLINED), Run(text[to:]))
    runs = tuple(run._replace(text=_LOOSE.sub(WJ, run.text)) for run in pieces if run.text)
    return part._replace(start=start, end=end, styled=part.styled._replace(runs=runs))


def _text(runs: tuple[Run, ...], place: int, *, by_word: bool) -> str:
    whole = "".join(
        _marked(run, last=k == len(runs) and not by_word) for k, run in enumerate(runs, 1)
    )
    whole = _TIMING.sub(WJ, whole)
    return whole if place == BOTTOM else f"{{\\an{place}}}{whole}"


def _marked(run: Run, *, last: bool) -> str:
    """A run in its tags, its characters none of a reader's."""
    text = _ESCAPED.sub("\\\\" + WJ, _TAGGED.sub("<" + WJ, run.text))
    if not last or run.look != PLAIN:  # a tag, a block to libass, comes next: each has its "}"
        cut = len(text)
        text += WJ if text.endswith("\\") else ""
    else:  # past the last "}" a "{" opens nothing
        cut = text.rfind("}") + 1
    text = text[:cut].replace("{", "\\{") + text[cut:]
    return _tags(run.look, _DROPPED.sub("{" + WJ, text))  # a "{" before an escaped one, too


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
WORDS: Final = Form(
    "SubRip by word",
    FORM.holds - {Holds.LOOKS} | {Holds.WORDS},
    lambda reading, parts: _write(reading, _lit(reading, parts), by_word=True),
    Markup.SUBRIP,
    words=True,
    by_word=True,
    losses=lambda reading, parts: losses(timed(reading, parts)),
)
