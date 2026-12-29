"""The camcorder's stamp, a tape played back: PLAY, SP, the counter and a running clock, as ASS.

The clock starts when the file says it was recorded, else now; ``date`` and ``time`` replace their
part. Its words are Sony's of the late 1990s, in English whatever the locale; the time stays above
the date, as Panasonic's (docs/decisions.md).
"""

import math
import re
from datetime import UTC, date, datetime, time
from fractions import Fraction
from time import gmtime
from typing import Final

from subverter import script as libass

from ffman.effects.frame import Frame
from ffman.effects.spec import Effect, Param, Request, Stage
from ffman.graph import Filter, Labels, Open
from ffman.media.probe import Media
from ffman.values import round_half_up

_DATE: Final = re.compile(r"([0-9]{4})([-:])([0-9]{2})([-:])([0-9]{2})")
_TIME: Final = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]")

STAMP_FONT: Final = "IBM Plex Mono"  # the Style line's, bold (-1), no override
STAMP_FILE: Final = "IBMPlexMono-Bold.otf"  # its one weight, which ffman carries (6.7.3)


def _real_date(text: str) -> bool:
    """A real date, one separator throughout; from 0001-01-01 (GNU date also takes 0000)."""
    match = _DATE.fullmatch(text)
    if match is None or match[2] != match[4]:
        return False
    try:
        _ = date(int(match[1]), int(match[3]), int(match[5]))  # real, or ValueError
    except ValueError:
        return False
    return True


def _is_time(text: str) -> bool:
    return _TIME.fullmatch(text) is not None


EFFECT: Final = Effect(
    "camcorder",
    Stage.CAMCORDER,
    "a camcorder's stamp: PLAY, the counter, SP, a running clock",
    (
        Param(
            "date",
            _real_date,
            "date must be a real date, YYYY-MM-DD or YYYY:MM:DD",
            "the day it was recorded, else today",
            auto=False,
        ),
        Param(
            "time",
            _is_time,
            "time must be HH:MM:SS (24-hour)",
            "the time it was recorded, else now",
            auto=False,
        ),
    ),
    positional=False,
)


def build(graph: Open, _request: Request, frame: Frame, _: Labels) -> Open:
    """The stamp, burned."""
    return graph.then(stamp(frame))


def stamp(frame: Frame) -> Filter:
    """The stamp's script, with its fonts folder."""
    if frame.camcorder is None:
        msg = "the camcorder's script must be written first"
        raise ValueError(msg)
    return frame.ass(frame.camcorder.script, frame.camcorder.fonts)


# a phone's own time, with its zone: the name ffmpeg gives it, in capitals in a Matroska
RECORDED: Final = "com.apple.quicktime.creationdate"
# the frame's shorter side as shown, in the script's pixels: its sizes are in them
SHORTER: Final = 1080
MARGIN: Final = 60  # from its edges: down, past EBU R 95's 5% for graphics
_BREAK: Final = r"\N"  # a line's, in an event's text
_MONTHS: Final = (
    *("JAN", "FEB", "MAR", "APR", "MAY", "JUN"),
    *("JUL", "AUG", "SEP", "OCT", "NOV", "DEC"),
)
# its styles' and events' orders subverter's
_HEAD: Final = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: {styles}
Style: Cam,{font},64,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1.5,7,0,0,0,1

[Events]
Format: {event}
"""  # noqa: E501 -- the script's own line


def recorded(media: Media) -> datetime | None:
    """When the file says it was recorded, by a wall's clock; None if it does not.

    A phone's own time as it is, where it was; else the creation time -- UTC, by its
    specification -- in this machine's zone.
    """
    there = _moment({name.lower(): text for name, text in media.tags}.get(RECORDED))
    if there is not None:
        return there.replace(tzinfo=None)
    created = _moment(media.creation_time)
    if created is None or created.tzinfo is None:
        return created
    try:
        return created.astimezone().replace(tzinfo=None)
    except OverflowError, ValueError:  # past the calendar's ends; a zone a day away, or more
        return None


def _moment(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def clock(began: datetime, day: str | None, hour: str | None) -> int:
    """The stamp's first second, its wall-clock time counted as UTC's: no zone moves it."""
    on = began.date() if day is None else date.fromisoformat(day.replace(":", "-"))
    at = began.time() if hour is None else time.fromisoformat(hour)
    return int(datetime.combine(on, at.replace(microsecond=0), UTC).timestamp())


def script(epoch: int, duration: Fraction | None, frame: Frame) -> str:
    """The ASS script: the fixed marks for the whole clip, a counter and clock a second."""
    n = math.ceil(duration or 1)
    scale = SHORTER / frame.shown_shorter
    width = round_half_up(frame.width * frame.sar * scale)
    height = round_half_up(frame.height * scale)
    left, top, right, bottom = MARGIN, MARGIN, width - MARGIN, height - MARGIN
    lines = [
        _HEAD.format(
            width=width,
            height=height,
            font=STAMP_FONT,
            styles=libass.STYLES["V4+ Styles"],
            event=libass.EVENT,
        ),
        _event(0, n, rf"{{\an7\pos({left},{top})}}PLAY {{\p1}}m 0 10 l 36 30 0 50{{\p0}}"),
        _event(0, n, rf"{{\an1\pos({left},{bottom})}}SP"),
    ]
    for k in range(n):
        counter = f"{k // 3600}:{k % 3600 // 60:02d}:{k % 60:02d}"
        lines.append(_event(k, k + 1, rf"{{\an9\pos({right},{top})}}{counter}"))
        lines.append(_event(k, k + 1, rf"{{\an3\pos({right},{bottom})}}{_stamp(epoch + k)}"))
    return "".join(lines)


def _event(start: int, end: int, text: str) -> str:
    start, end = 100 * start, 100 * end  # a script's centiseconds
    return f"Dialogue: 0,{libass.stamp(start)},{libass.stamp(end)},Cam,,0,0,0,,{text}\n"


def _stamp(epoch: int) -> str:
    """The time over the date: no zero before an hour or a day, whose place is blank."""
    t = gmtime(epoch)
    hour = t.tm_hour % 12 or 12
    noon = "AM" if t.tm_hour < 12 else "PM"  # noqa: PLR2004 -- noon
    day = f"{_MONTHS[t.tm_mon - 1]} {t.tm_mday:2d} {t.tm_year}"
    return f"{hour}:{t.tm_min:02d}:{t.tm_sec:02d} {noon}{_BREAK}{day}"
