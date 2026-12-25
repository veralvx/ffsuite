"""``--vfx datamosh``'s decisions: its scenes in frames, its keyframes, the picture read back."""

import re
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from typing import Final, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ffman.effects import parse_specs
from ffman.effects.datamosh import Scenes, check_size, melted, notes, resumed
from ffman.effects.frame import Frame
from ffman.errors import FfmanError
from ffman.graph import Filter
from ffman.media.probe import Rational, Video

FILM: Final = Rational(24000, 1001)
TV: Final = Rational(25, 1)


def video(rate: Rational | None = TV, base: Rational | None = TV) -> Video:
    return Video(
        *("h264", 320, 180, None, None, None, None, rate, base, "yuv420p"),
        *(None, None, None, None, None),
    )


def scenes(rate: Fraction, count: int, *cuts: int) -> Scenes:
    return Scenes(tuple(n / rate for n in range(count)), cuts)


def _pick(asked: object, then: object, other: object) -> object:
    return then if asked else other


def _none(value: object) -> bool:
    return not value


def chosen(expression: str) -> Callable[[int], bool]:
    """An expression of ``n`` as ffmpeg reads it."""
    python = expression.replace("if(", "pick(").replace("not(", "none(")
    code = compile(python, "expression", "eval")
    names: dict[str, object] = {"pick": _pick, "none": _none, "lt": int.__lt__}
    return lambda n: bool(cast("object", eval(code, names | {"n": n})))  # noqa: S307 -- ffman's own


def test_the_scenes_a_log_tells() -> None:
    log = (
        "frame:0    pts:0       pts_time:0\nlavfi.scd.score=0.000\n"
        "frame:1    pts:2502    pts_time:0.0417083\nlavfi.scd.score=9.999\n"
        "frame:2    pts:5005    pts_time:0.0834167\nlavfi.scd.score=10.000\n"
        "frame:3    pts:7507    pts_time:0.125125\nlavfi.scd.score=100.000\n"
    )
    told = Scenes.read(log)
    assert told.times == tuple(Fraction(at, 60000) for at in (0, 2502, 5005, 7507))
    assert told.cuts == (2,)  # the last begins none: nothing follows it
    assert Scenes.read("") == Scenes((), ())


def test_a_mosh_heals_its_own_scene_alone() -> None:
    found = scenes(Fraction(25), 100, 20, 30, 60, 90)
    # 15 frames on: 35 is the second scene's, 45, 75; 105 past the end
    assert found.heals(Fraction("0.6")) == (45, 75)
    assert found.heals(Fraction("0.4")) == (40, 70)  # 30 begins a scene, and 100 is none
    assert found.heals(Fraction("0.36")) == (29, 39, 69, 99)
    assert found.heals(Fraction("0.001")) == (21, 31, 61, 91)  # the first frame past it


@pytest.mark.parametrize("count", [1, 2, 32, 33, 64, 65, 300])
def test_each_keyframe_by_its_number(count: int) -> None:
    cuts = tuple(range(7, 7 + 40 * count, 40))
    given = melted(scenes(Fraction(25), 40 * count + 8, *cuts), "0.4")
    keys = chosen(given["force_key_frames"].removeprefix("expr:"))
    dropped = re.fullmatch(r"noise=drop='(.*)'", given["bsf"])
    assert dropped is not None
    assert "," not in dropped[1].replace("\\,", "")
    drop = chosen(dropped[1].replace("\\,", ","))
    near = [n for at in (*cuts, 40 * count) for n in (at - 1, at, at + 1, at + 9, at + 10, at + 11)]
    assert [n for n in near if keys(n)] == [n for at in cuts for n in (at, at + 10)]
    assert [n for n in near if drop(n)] == [*cuts]


def test_past_32_numbers_are_halved() -> None:
    def keys(count: int) -> str:
        return melted(scenes(Fraction(25), 100, *range(1, count + 1)), None)["force_key_frames"]

    assert "if(" not in keys(32)
    assert keys(33).startswith("expr:if(lt(n,17),not((n-1)*")


def test_a_mosh_that_never_heals() -> None:
    assert melted(scenes(Fraction(25), 100, 20, 30), None) == {
        "force_key_frames": "expr:not((n-20)*(n-30))",
        "bsf": "noise=drop='not((n-20)*(n-30))'",
    }


def test_the_expression_nests_little() -> None:
    """ffmpeg's evaluator takes 100 levels; two hours of a cut every two seconds."""
    drop = melted(scenes(Fraction(24), 172800, *range(5, 172800, 48)), None)["bsf"]
    deepest = depth = 0
    for char in drop:
        depth += (char == "(") - (char == ")")
        deepest = max(deepest, depth)
    assert deepest < 12


@pytest.mark.parametrize(
    ("rate", "told", "base", "kept"),
    [
        (Fraction(25), TV, TV, Fraction(25)),
        (Fraction(24000, 1001), FILM, TV, Fraction(24000, 1001)),
        (Fraction(24000, 1001), TV, FILM, Fraction(24000, 1001)),  # the average is not its rate
        (Fraction(24000, 1001), Rational(0, 0), FILM, Fraction(24000, 1001)),
        (Fraction(24000, 1001), TV, TV, Fraction(24000, 1001)),  # told of neither: as measured
        (Fraction(30), TV, Rational(60, 1), Fraction(30)),  # a raw H.264's
        (Fraction(25), None, None, Fraction(25)),
        (Fraction(25), Rational(-1, 1), Rational(0, 1), Fraction(25)),
    ],
)
def test_the_rate_the_frames_keep_to(
    rate: Fraction, told: Rational | None, base: Rational | None, kept: Fraction
) -> None:
    assert scenes(rate, 200, 20).rate(video(told, base)) == kept


def test_the_rate_is_told_before_it_is_measured() -> None:
    """Matroska's times are whole milliseconds: 199 frames of 8.3 s measure 23.976 a little off."""
    rounded = tuple(Fraction(round(1000 * n / Fraction(24000, 1001)), 1000) for n in range(200))
    found = Scenes(rounded, (20,))
    assert found.rate(video(FILM, None)) == Fraction(24000, 1001)
    assert found.rate(video(None, FILM)) == Fraction(24000, 1001)
    measured = found.rate(video(None, None))
    assert measured != Fraction(24000, 1001)
    assert measured == pytest.approx(24000 / 1001, abs=0.002)


def test_a_late_pictures_rate_is_measured_from_its_start() -> None:
    late = Scenes(tuple(at + 2 for at in scenes(Fraction(30), 200).times), (20,))
    assert late.rate(video(None, None)) == 30


@pytest.mark.parametrize(("moved", "kept"), [("0.009", True), ("0.01", False), ("-0.01", False)])
def test_a_quarter_of_a_frame_is_its_place(moved: str, kept: bool) -> None:
    times = [Fraction(5) + n * Fraction(1, 25) for n in range(10)]
    times[7] += Fraction(moved)
    assert (Scenes(tuple(times), (3,)).rate(video()) is not None) == kept


def test_the_picture_read_back() -> None:
    found = scenes(Fraction(25), 50, 20)
    square = Frame(320, 180, Fraction(1), video())
    assert resumed(found, square) == (Filter("fps", ("25",)),)
    slowed = Scenes((*found.times[:25], *(2 * at - 1 for at in found.times[25:])), (20,))
    assert resumed(slowed, square) == ()  # it varies
    wide = replace(square, sar=Fraction(255, 254))
    assert resumed(found, wide) == (Filter("fps", ("25",)),)  # MPEG-4 holds it
    wider = replace(square, sar=Fraction(255, 256))
    late = Scenes(tuple(at + Fraction("0.52") for at in found.times), found.cuts)
    assert resumed(late, wider) == (
        Filter("fps", ("25",)),
        Filter("setsar", (("r", "255/256"), ("max", "256"))),
        Filter("settb", ("AVTB",)),
        Filter("setpts", ("PTS+13/25/TB",)),
    )


def test_what_mpeg4_cannot_hold() -> None:
    mosh = parse_specs(["datamosh"])
    check_size(mosh, Frame(8191, 8191, Fraction(1), video()))
    check_size(parse_specs(["invert"]), Frame(8192, 8192, Fraction(1), video()))
    for width, height in ((8192, 90), (90, 8192)):
        said = f"--datamosh: its MPEG-4 holds at most 8191 pixels a side, not {width}x{height}"
        with pytest.raises(FfmanError, match=f"^{re.escape(said)}$"):
            check_size(mosh, Frame(width, height, Fraction(1), video()))
    assert [notes(replace(video(), pix_fmt=held)) for held in ("yuv420p", "gray", None)] == [()] * 3
    assert notes(replace(video(), pix_fmt="yuv444p")) == (
        "--datamosh: the picture's colours: its MPEG-4 is yuv420p: yuv444p rounded",
    )


@given(st.sets(st.integers(1, 400), min_size=1), st.fractions(Fraction(1, 100), 5))
def test_every_heal_is_between_its_cut_and_the_next(cuts: set[int], seconds: Fraction) -> None:
    found = scenes(Fraction(30000, 1001), 402, *sorted(cuts))
    for heal in found.heals(seconds):
        cut = max(n for n in cuts if n < heal)
        assert heal not in cuts
        assert found.times[heal - 1] < found.times[cut] + seconds <= found.times[heal]
