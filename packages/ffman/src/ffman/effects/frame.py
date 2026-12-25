"""What the effects are sized by: the frame they receive."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Self

from ffman.graph import Filter
from ffman.media.probe import Video
from ffman.values import round_half_up


@dataclass(frozen=True, slots=True)
class Stamp:
    """The camcorder's, when it runs: its ASS script, and the fonts folder it is drawn with."""

    script: str
    fonts: str  # jobs.convert.fonts' answer: ffman's own, or FFMAN_FONTS_DIR's


@dataclass(frozen=True, slots=True)
class Frame:
    """What the effects are sized by: the frame they receive, and its SAR.

    ``sar`` is the frame's (bash's FX_SAR): 1 after a resize, which squares the
    pixels -- ``squared`` -- else the stream's own.
    """

    width: int
    height: int
    sar: Fraction
    video: Video
    camcorder: Stamp | None = None  # the camcorder's, when it runs
    clear: bool = False  # its transparency is kept: the source has one, the output holds it
    squared: bool = False  # a resize squared the pixels (FX_SAR's "1")

    def __post_init__(self) -> None:
        """A squared frame's SAR is 1: the two never disagree."""
        if self.squared and self.sar != 1:
            msg = f"a squared frame has SAR 1, not {self.sar}"
            raise ValueError(msg)

    @classmethod
    def resized(cls, width: int, height: int, video: Video, *, clear: bool = False) -> Self:
        """The frame after a resize: its size, its pixels squared."""
        return cls(width, height, Fraction(1), video, clear=clear, squared=True)

    def ass(self, script: str, fonts: str) -> Filter:
        """An ASS script burned onto the frame, its glyphs drawn for the pixels' shape."""
        shaped = () if self.sar == 1 else (("original_size", self._shown),)
        return Filter("ass", (("filename", script), ("fontsdir", fonts), *shaped))

    @property
    def _shown(self) -> str:
        """The size it is shown at, whose ratio to the frame's own libass draws by."""
        return f"{round_half_up(self.width * self.sar)}x{self.height}"

    @property
    def shown_shorter(self) -> Fraction:
        """The shorter side as displayed, in pixels down the frame."""
        return min(self.width * self.sar, Fraction(self.height))

    def round_on_screen(self, down: Fraction) -> tuple[Fraction, Fraction]:
        """A blur's sigmas, across and ``down``, that are one as displayed.

        But for a line blurred by its width and more, all but flat: no filter past it.
        """
        return min(down / self.sar, Fraction(max(self.width, down))), down

    @property
    def shown_longer(self) -> Fraction:
        """The longer side as displayed, in pixels down the frame."""
        return max(self.width * self.sar, Fraction(self.height))
