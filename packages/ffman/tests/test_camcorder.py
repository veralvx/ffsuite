"""The camcorder's stamp: its clock's start, and its counter past an hour (its script: recorded)."""

import time
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from fractions import Fraction
from typing import Final

import pytest

from ffman.effects import parse_specs
from ffman.effects.camcorder import build, clock, recorded, script
from ffman.effects.frame import Frame
from ffman.effects.spec import between
from ffman.graph import Labels, Open
from ffman.media.probe import Media
from tests.support.probed import video

APPLE: Final = "com.apple.quicktime.creationdate"
BEGAN: Final = datetime(2020, 5, 6, 7, 8, 9)  # noqa: DTZ001 -- a wall's clock


def media(created: str | None, there: str | None = None) -> Media:
    tags = () if there is None else ((APPLE, there),)
    return Media(video(), (), (), (), None, created, tags)


@pytest.fixture
def zone(monkeypatch: pytest.MonkeyPatch) -> Generator[Callable[[str], None]]:
    """Sets the machine's zone, given whole: the sandbox has no zone files."""
    with monkeypatch.context() as patched:

        def put(name: str) -> None:
            patched.setenv("TZ", name)
            time.tzset()

        yield put
    time.tzset()


def epoch(text: str) -> int:
    """A wall-clock text's epoch, read as UTC: what the stamp starts at."""
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


@pytest.mark.parametrize(
    ("created", "there", "began"),
    [
        ("2001-02-03T04:05:06Z", None, "2001-02-03 05:05:06"),  # UTC, in the machine's zone
        ("2001-02-03T04:05:06", None, "2001-02-03 04:05:06"),  # of no zone: as it is
        ("2001-03-25T02:30:00", None, "2001-03-25 02:30:00"),  # even one Berlin skipped
        # a phone's: its own time where it was, whatever the machine's zone; its offset's forms
        ("2001-02-03T04:05:06Z", "2001-02-03T12:05:05+0800", "2001-02-03 12:05:05"),
        (None, "2001-02-03T12:05:05+08:00", "2001-02-03 12:05:05"),
        (None, "2001-02-03T12:05:05-08", "2001-02-03 12:05:05"),
        ("2001-02-03T04:05:06Z", "4/21/2012", "2001-02-03 05:05:06"),  # unreadable: Apple's example
        ("no time", None, None),
        (None, None, None),
    ],
)
def test_when_the_file_says_it_was_recorded(
    zone: Callable[[str], None], created: str | None, there: str | None, began: str | None
) -> None:
    zone("CET-1CEST,M3.5.0,M10.5.0/3")
    assert recorded(media(created, there)) == (began and datetime.fromisoformat(began))


def test_a_matroskas_name_in_capitals() -> None:
    held = Media(video(), (), (), (), None, None, ((APPLE.upper(), "2001-02-03T12:05:05+0800"),))
    assert recorded(held) == datetime.fromisoformat("2001-02-03 12:05:05")


@pytest.mark.parametrize(
    ("far", "created"),
    [("WEST+5", "0001-01-01T00:00:00Z"), ("FAR-24", "2001-02-03T04:05:06Z")],
    ids=["out of the calendar", "a zone a day away"],
)
def test_a_creation_time_no_zone_gives(zone: Callable[[str], None], far: str, created: str) -> None:
    zone(far)
    assert recorded(media(created)) is None


@pytest.mark.parametrize(
    ("day", "hour", "start"),
    [
        (None, None, "2020-05-06 07:08:09"),
        ("1999:12:31", None, "1999-12-31 07:08:09"),
        ("1999-12-31", None, "1999-12-31 07:08:09"),
        (None, "23:59:58", "2020-05-06 23:59:58"),
        ("2020-02-29", "23:59:30", "2020-02-29 23:59:30"),
    ],
)
def test_the_clock_starts_at_the_wall_clock_read_as_utc(
    zone: Callable[[str], None], day: str | None, hour: str | None, start: str
) -> None:
    zone("CET-1CEST,M3.5.0,M10.5.0/3")
    assert clock(BEGAN, day, hour) == epoch(start)


def test_a_part_of_a_second_is_left_out() -> None:
    """Before 1970, counted down from there, it began a second late."""
    late = datetime.fromisoformat("2020-05-06 23:59:59.500000")
    assert clock(late, "1965-07-04", None) == epoch("1965-07-04 23:59:59")
    assert clock(late, "1975-07-04", None) == epoch("1975-07-04 23:59:59")


def test_the_counter_runs_past_an_hour() -> None:
    """Hours, then minutes and seconds in two digits; each stamp a second, midnight 12 AM."""
    frame = Frame.resized(1920, 1080, video())
    lines = script(epoch("2001-12-31 22:59:59"), Fraction(3662), frame).splitlines()
    assert lines[-4:] == [
        r"Dialogue: 0,1:01:00.00,1:01:01.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:01:00",
        r"Dialogue: 0,1:01:00.00,1:01:01.00,Cam,,0,0,0,,{\an3\pos(1860,1020)}12:00:59 AM\NJAN  1 2002",
        r"Dialogue: 0,1:01:01.00,1:01:02.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:01:01",
        r"Dialogue: 0,1:01:01.00,1:01:02.00,Cam,,0,0,0,,{\an3\pos(1860,1020)}12:01:00 AM\NJAN  1 2002",
    ]
    at_an_hour = [line for line in lines if line.endswith("}1:00:00")]
    assert at_an_hour == [
        r"Dialogue: 0,1:00:00.00,1:00:01.00,Cam,,0,0,0,,{\an9\pos(1860,60)}1:00:00"
    ]


@pytest.mark.parametrize(
    ("at", "said"),
    [
        ("1999-07-04 17:30:00", r"5:30:00 PM\NJUL  4 1999"),  # no zero before an hour or a day
        ("1999-12-31 11:59:59", r"11:59:59 AM\NDEC 31 1999"),
        ("1999-05-10 12:00:00", r"12:00:00 PM\NMAY 10 1999"),
        ("1999-05-09 00:00:00", r"12:00:00 AM\NMAY  9 1999"),
    ],
)
def test_the_time_over_the_date(at: str, said: str) -> None:
    lines = script(epoch(at), None, Frame.resized(1920, 1080, video())).splitlines()
    assert len([line for line in lines if line.startswith("Dialogue")]) == 4  # one second
    assert lines[-1].endswith("}" + said)


@pytest.mark.parametrize(
    ("size", "sar", "played"),
    [
        ((1920, 1080), "1", (1920, 1080)),
        ((1080, 1920), "1", (1080, 1920)),  # by its shorter side, as every effect
        ((1080, 2400), "1", (1080, 2400)),
        ((640, 720), "2", (1920, 1080)),  # as shown
        ((720, 480), "8/9", (1440, 1080)),
        ((853, 480), "1", (1919, 1080)),  # 1919.25
        ((321, 180), "1", (1926, 1080)),
    ],
)
def test_the_scripts_size(size: tuple[int, int], sar: str, played: tuple[int, int]) -> None:
    width, height = played
    lines = script(0, Fraction(1), Frame(*size, Fraction(sar), video())).splitlines()
    assert lines[2:4] == [f"PlayResX: {width}", f"PlayResY: {height}"]
    placed = [line.partition("pos(")[2].partition(")")[0] for line in lines if "pos(" in line]
    right, bottom = width - 60, height - 60
    assert placed == ["60,60", f"60,{bottom}", f"{right},60", f"{right},{bottom}"]


def test_its_script_comes_first() -> None:
    frame = Frame.resized(320, 180, video())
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
