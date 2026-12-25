"""Datamosh: each scene cut melted into the next.

A pass of its own, after the picture, lens and film effects: MPEG-4 with a keyframe forced at
every cut, then that keyframe dropped, so the next scene's motion moves the last one's picture.
With a duration, a keyframe that long after a cut is kept: the picture heals.

The scenes are counted in frames, never timed: a cut's time as text falls between two frames at
most rates.
"""

import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from typing import Final, cast

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage
from ffman.errors import refuse
from ffman.graph import Filter
from ffman.media.probe import Video
from ffman.values import is_num


def _positive(text: str) -> bool:
    return is_num(text) and Fraction(text) > 0


EFFECT: Final = Effect(
    "datamosh",
    Stage.MOSH,
    "melt each scene cut into the next (a moving source)",
    (
        Param(
            "seconds",
            _positive,
            "must be auto or the seconds each mosh lasts",
            "never heals",
        ),
    ),
)


_TICKS: Final = 60000  # MPEG-4 counts at most 65535 to a second, and 60000 holds 1001's rates
# the picture, as it is scored and melted: MPEG-4 refuses two frames at one time
TICKED: Final = (
    Filter("settb", (f"1/{_TICKS}",)),
    Filter("select", ("isnan(prev_selected_pts)+gt(pts,prev_selected_pts)",)),
)
# each frame's time and how far it is a cut, on stdout
SCENE_SCORES: Final = (
    Filter("scdet"),
    Filter("metadata", (("mode", "print"), ("key", "lavfi.scd.score"), ("file", "-"))),
)
_SCORED: Final = re.compile(r"\bpts:(-?\d+)\s+pts_time:\S+\s+lavfi\.scd\.score=([0-9.]+)")
_CUT: Final = 10  # of 100: scdet's own threshold
# what MPEG-4 is here: ffmpeg's encoder takes no other format
_HELD: Final = frozenset({"", "yuv420p", "yuvj420p", "yuva420p", "nv12", "nv21", "gray"})
CODEC: Final = (
    *("-an", "-sn", "-c:v", "mpeg4", "-q:v", "2", "-bf", "0"),
    # no keyframe but those forced: past 600 frames ffmpeg makes one unless told so
    *("-g", "2147483647", "-strict", "experimental", "-sc_threshold", "1000000000"),
    *("-fps_mode", "passthrough", "-enc_time_base:v", f"1/{_TICKS}"),  # each at its own time
)
_WIDEST: Final = 8191  # 13 bits
_LARGEST: Final = 255  # MPEG-4's largest term of a pixel aspect
_NAMED: Final = 1001  # the largest term under a rate in use
_TOGETHER: Final = 32  # frames' numbers multiplied: far from a double's end


@dataclass(frozen=True, slots=True)
class Scenes:
    """The picture's frames: when each is shown, and which begin a scene."""

    times: tuple[Fraction, ...]
    cuts: tuple[int, ...]

    @classmethod
    def read(cls, log: str) -> Scenes:
        """The frames ``SCENE_SCORES`` told. The last begins none: nothing follows to melt it."""
        scored = cast("list[tuple[str, str]]", _SCORED.findall(log))
        cuts = (n for n, (_, score) in enumerate(scored[:-1]) if float(score) >= _CUT)
        return cls(tuple(Fraction(int(at), _TICKS) for at, _ in scored), tuple(cuts))

    def heals(self, seconds: Fraction) -> tuple[int, ...]:
        """The frame ``seconds`` after each cut; none where another scene begins, or all ends."""
        ends = pairwise((*self.cuts, len(self.times)))
        healed = ((bisect_left(self.times, self.times[cut] + seconds), end) for cut, end in ends)
        return tuple(n for n, end in healed if n < end)

    def rate(self, video: Video) -> Fraction | None:
        """The rate every frame keeps to, within a quarter of one; None where it varies."""
        length = video.frame_time()
        measured = (len(self.times) - 1) / (self.times[-1] - self.times[0])  # a raw stream's
        told = (None if length is None else 1 / length, video.base_rate())
        rates = (*told, measured.limit_denominator(_NAMED))
        return next((rate for rate in rates if rate is not None and self._keeps(rate)), None)

    def _keeps(self, rate: Fraction) -> bool:
        return all(
            abs((at - self.times[0]) * rate - n) < Fraction(1, 4) for n, at in enumerate(self.times)
        )


def melted(scenes: Scenes, seconds: str | None) -> dict[str, str]:
    """The mosh's keyframes, by option: one at each cut, dropped, and one at each heal, kept.

    Each is given in a file: with many cuts, longer than Linux lets an argument be.
    """
    heals = () if seconds is None else scenes.heals(Fraction(seconds))
    keys = _among(sorted((*scenes.cuts, *heals)))
    dropped = _among(scenes.cuts).replace(",", "\\,")
    return {"force_key_frames": f"expr:{keys}", "bsf": f"noise=drop='{dropped}'"}


def _among(numbers: Sequence[int]) -> str:
    """The expression for ``n`` one of ``numbers``, ascending: halved, for ffmpeg nests 100 deep."""
    if len(numbers) <= _TOGETHER:
        return f"not({'*'.join(f'(n-{number})' for number in numbers)})"
    half = len(numbers) // 2
    return f"if(lt(n,{numbers[half]}),{_among(numbers[:half])},{_among(numbers[half:])})"


def resumed(scenes: Scenes, frame: Frame) -> tuple[Filter, ...]:
    """The mosh read back as the picture it was: its frames in their places, its shape, its start.

    A cut's own frame is dropped with its keyframe: at a constant rate the frame before fills it,
    else that is shown for longer.
    """
    ratio, begins = frame.sar.as_integer_ratio(), scenes.times[0]
    rate = scenes.rate(frame.video)
    shape = (("r", f"{frame.sar}"), ("max", f"{max(ratio)}"))
    # ffmpeg takes a file's start off it
    late = (Filter("settb", ("AVTB",)), Filter("setpts", (f"PTS+{begins}/TB",)))
    return (
        *(() if rate is None else (Filter("fps", (f"{rate}",)),)),
        *(() if max(ratio) <= _LARGEST else (Filter("setsar", shape),)),
        *(late if begins else ()),
    )


def check_size(requests: Sequence[Request], frame: Frame) -> None:
    """A mosh of a picture past what MPEG-4 can say the size of: refused, before any work."""
    asked = any(r.effect is EFFECT for r in requests)
    if asked and max(frame.width, frame.height) > _WIDEST:
        size = f"{frame.width}x{frame.height}"
        refuse(f"--datamosh: its MPEG-4 holds at most {_WIDEST} pixels a side, not {size}")


def notes(video: Video) -> tuple[str, ...]:
    """What the mosh loses of the picture's colours."""
    if video.pixels in _HELD:
        return ()
    return (f"--datamosh: the picture's colours: its MPEG-4 is yuv420p: {video.pixels} rounded",)
