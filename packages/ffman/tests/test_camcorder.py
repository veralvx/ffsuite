"""The camcorder's stamp: its clock's start, and its counter past an hour (its script: recorded)."""

import time
from collections.abc import Generator
from datetime import UTC, datetime
from fractions import Fraction

import pytest

from ffman.effects import parse_specs
from ffman.effects.camcorder import build, clock, script
from ffman.effects.frame import Frame
from ffman.effects.spec import between
from ffman.errors import FfmanError
from ffman.graph import Labels, Open
from ffman.media.probe import Video

NOW = datetime(2020, 5, 6, 7, 8, 9)  # noqa: DTZ001 -- the local wall clock, as the job reads it


@pytest.fixture
def berlin(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """A zone that is not UTC, given whole: the sandbox has no zone files."""
    with monkeypatch.context() as patched:
        patched.setenv("TZ", "CET-1CEST,M3.5.0,M10.5.0/3")
        time.tzset()
        yield
    time.tzset()


def epoch(text: str) -> int:
    """A wall-clock text's epoch, read as UTC: what the stamp starts at."""
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


@pytest.mark.usefixtures("berlin")
@pytest.mark.parametrize(
    ("created", "date", "of_day", "start"),
    [
        ("2001-02-03T04:05:06Z", None, None, "2001-02-03 05:05:06"),  # shown in local time
        ("2001-02-03T04:05:06", None, None, "2001-02-03 04:05:06"),  # no zone: as it is
        ("2001-03-25T02:30:00", None, None, "2001-03-25 02:30:00"),  # even one Berlin skipped
        ("2001-02-03T04:05:06Z", "1999:12:31", None, "1999-12-31 05:05:06"),
        ("2001-02-03T04:05:06Z", None, "23:59:58", "2001-02-03 23:59:58"),
        ("no time", None, None, "2020-05-06 07:08:09"),  # unreadable: now
        (None, "1999-12-31", None, "1999-12-31 07:08:09"),
    ],
)
def test_the_clock_starts_at_the_wall_clock_read_as_utc(
    created: str | None, date: str | None, of_day: str | None, start: str
) -> None:
    assert clock(created, date, of_day, NOW) == epoch(start)


def test_a_clock_that_cannot_be_set_is_refused() -> None:
    with pytest.raises(FfmanError, match=r"^the camcorder clock could not be set$"):
        _ = clock(None, "2023-02-29", None, NOW)


def test_the_counter_runs_past_an_hour() -> None:
    """Hours, then minutes and seconds in two digits; each stamp a second, midnight 12 AM."""
    lines = script(epoch("2001-12-31 22:59:59"), Fraction(3662), 1920).splitlines()
    assert lines[-4:] == [
        r"Dialogue: 0,1:01:00.00,1:01:01.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:01:00",
        r"Dialogue: 0,1:01:00.00,1:01:01.00,Cam,,0,0,0,,{\an3\pos(1860,1020)}12:00:59 AM\NJAN. 01 2002",
        r"Dialogue: 0,1:01:01.00,1:01:02.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:01:01",
        r"Dialogue: 0,1:01:01.00,1:01:02.00,Cam,,0,0,0,,{\an3\pos(1860,1020)}12:01:00 AM\NJAN. 01 2002",
    ]
    at_an_hour = [line for line in lines if line.endswith("}1:00:00")]
    assert at_an_hour == [
        r"Dialogue: 0,1:00:00.00,1:00:01.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:00:00"
    ]


def test_its_script_comes_first() -> None:
    video = Video(
        "h264", 320, 180, None, None, None, None, None, None, None, None, None, None, None, None
    )
    frame = Frame.resized(320, 180, video)
    with pytest.raises(ValueError, match=r"^the camcorder's script must be written first$"):
        _ = build(Open(("0:v:0",)), parse_specs(["camcorder"])[0], frame, Labels())


@pytest.mark.parametrize(
    ("integer", "low_open", "taken", "refused"),
    [
        (True, False, ["2", "3", "5"], ["1", "6", "2.5", "x", ""]),
        (False, False, ["2", "2.5", "5"], ["1.9", "5.1", "x"]),
        (False, True, ["2.1", "5"], ["2", "5.1"]),
    ],
)
def test_a_value_between(
    integer: bool, low_open: bool, taken: list[str], refused: list[str]
) -> None:
    check = between(Fraction(2), Fraction(5), integer=integer, low_open=low_open)
    assert [text for text in [*taken, *refused] if check(text)] == taken
    assert between(Fraction(2), Fraction(5), integer=integer)("2")  # closed unless told
