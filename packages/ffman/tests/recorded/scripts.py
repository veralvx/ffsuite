"""The ASS scripts: each mode, plain and popped, in each kind of colour, at the margin and in a bar."""

from collections.abc import Callable
from fractions import Fraction
from functools import partial
from typing import Final

from ffman.effects import camcorder
from ffman.effects.frame import Frame
from ffman.media.probe import Video
from ffman.subs.ass import Style, script
from ffman.subs.colorize import MOTIONS, RECTANGLE, Colour
from ffman.subs.transcript import Chunk, Transcript, Word

# a sentence of two lines, its words timed; one untimed; unspaced text; a speaker's lead, its words
# after a space; one timed word, and a gap under 400 ms before the next, then one over it
TALK: Final = Transcript(
    "json",
    "WhisperX JSON",
    has_words=True,
    chunks=(
        Chunk(1000, 4000, "one two extraordinarily three", "0"),
        Chunk(4300, 5000, "bare {words} here", "1"),
        Chunk(5000, 6000, "\u4f60\u597d\u4e16", "2"),
        Chunk(6500, 7500, "(Ann) hi you", "3", "(Ann)"),
        Chunk(8000, 8030, "so", "4"),
        Chunk(3_660_500, 3_661_250, "late", ""),
    ),
    words=(
        Word("0", 1100, 1300, "one"),
        Word("0", 1300, 1800, "two"),
        Word("0", 1900, 2600, "extraordinarily"),
        Word("0", 2600, 3900, "three"),
        Word("2", 5000, 5250, "\u4f60"),
        Word("2", 5250, 5600, "\u597d"),
        Word("2", 5600, 6000, "\u4e16"),
        Word("3", 6500, 6900, "hi"),
        Word("3", 6900, 7400, "you"),
        Word("4", 8000, 8030, "so"),
    ),
    notes=(),
)
FRAME: Final = Fraction(1, 25)
MODES: Final = ("plain", "word", "word-highlight", "chunk-word")
_SHIMMER: Final = MOTIONS["rainbow"]
_LOOKS: Final[dict[str, Callable[[str], Style]]] = {
    "gold": Style,
    "pop": partial(Style, highlight="pop"),
    "bar": partial(Style, highlight="pop", bar_y=Fraction(1000)),
    "coloured": partial(
        Style, colorize=Colour(0x0000FF), text=Colour(0x141414), outline=Colour(0x010203)
    ),
    "rectangle": partial(Style, highlight="pop", colorize=RECTANGLE),
    "moving-highlight": partial(Style, colorize=_SHIMMER),
    "moving-text": partial(Style, text=_SHIMMER),
    "moving-outline": partial(Style, highlight="pop", outline=_SHIMMER),
    "moving-rectangle": partial(Style, colorize=RECTANGLE, text=_SHIMMER, outline=_SHIMMER),
}


def _text(mode: str, look: Callable[[str], Style]) -> str:
    text, notes = script(TALK, 720, 1280, look(mode), frame=FRAME)
    return text + "".join(f"note: {note}\n" for note in notes)


def _stamped(width: int, height: int) -> Frame:
    return Frame.resized(
        width,
        height,
        Video(
            "h264",
            width,
            height,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
        ),
    )


# 3.2 s from two seconds before noon, 2001-02-03: the marks for all of it, a stamp a second; then
# from midnight, a second alone, upright
_STAMPS: Final = {
    "camcorder": partial(camcorder.script, 981_201_598, Fraction(16, 5), _stamped(1920, 1080)),
    "camcorder-unknown": partial(camcorder.script, 0, None, _stamped(1080, 1920)),
}
CASES: Final = {
    f"{mode}-{name}": partial(_text, mode, look) for mode in MODES for name, look in _LOOKS.items()
} | _STAMPS
