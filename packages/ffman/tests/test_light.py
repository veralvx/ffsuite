"""Light: the curve undone and redone around a blur, and the blur's filters (graph/light.py)."""

import math
from dataclasses import replace
from fractions import Fraction

import pytest

from ffman.graph import Filter, Open
from ffman.graph.light import curve, from_light, gaussian, most, outpaced, profiled, to_light, white
from tests.test_source import video


def rendered(*filters: Filter) -> str:
    return Open(("a",)).then(*filters).close("b").render()


def test_an_avifs_curve_is_an_images() -> None:
    held = replace(video(codec_name="av1"), heif=True)
    assert curve(held) == "iec61966-2-1"
    assert profiled(held)
    assert curve(replace(held, color_transfer="smpte2084")) == "smpte2084"


@pytest.mark.parametrize(
    ("codec", "tag", "undone"),
    [
        ("h264", None, "bt709"),  # zimg's 2.4, BT.1886
        ("h264", "unknown", "bt709"),
        ("h264", "smpte170m", "bt709"),
        ("h264", "bt2020-10", "bt709"),
        ("h264", "iec61966-2-1", "iec61966-2-1"),  # tagged: sRGB, whatever the codec
        ("h264", "bt470m", "bt470m"),  # H.273: a display's 2.2
        ("h264", "bt470bg", "bt470bg"),  # and 2.8
        ("h264", "linear", "linear"),
        ("h264", "log100", "log100"),
        ("h264", "log316", "log316"),
        ("h264", "smpte2084", "smpte2084"),
        ("h264", "arib-std-b67", "arib-std-b67"),
        ("png", None, "iec61966-2-1"),
        ("png", "unknown", "iec61966-2-1"),
        ("png", "reserved", "iec61966-2-1"),
        ("png", "bt709", "bt709"),  # an image tagged otherwise keeps its tag
        ("mjpeg", None, "iec61966-2-1"),
    ],
)
def test_the_curve_undone(codec: str, tag: str | None, undone: str) -> None:
    assert curve(video(codec_name=codec, color_transfer=tag)) == undone


@pytest.mark.parametrize(
    ("tag", "undone", "named"),
    [
        ("smpte2084", "smpte2084", ""),
        ("bt709", "bt709", ""),
        ("smpte170m", "bt709", ",setparams=color_trc=smpte170m"),
        (None, "bt709", ",setparams=color_trc=unknown"),
    ],
)
def test_light_is_in_floats_and_its_curve_named_as_the_source_does(
    tag: str | None, undone: str, named: str
) -> None:
    held = video(color_transfer=tag)
    there = f"format=gbrp16le,zscale=transferin={undone}:transfer=linear,format=gbrpf32le"
    assert rendered(*to_light(held, clear=False)) == f"[a]{there}[b]"
    back = f"zscale=transferin=linear:transfer={undone},format=gbrp16le{named}"
    assert rendered(*from_light(held, clear=False)) == f"[a]{back}[b]"


def test_a_transparent_pictures_light_is_weighed_by_the_alpha_it_keeps() -> None:
    held = video(pix_fmt="gbrap16le", color_transfer="bt709")
    # the tag around each curve: zscale weighs colours it is told are straight
    left, straight = (f"setparams=alpha_mode={mode}" for mode in ("premultiplied", "straight"))
    undone = f"{left},zscale=transferin=bt709:transfer=linear,format=gbrapf32le,{straight}"
    there = f"format=gbrap16le,{undone},premultiply=inplace=1"
    assert rendered(*to_light(held, clear=True)) == f"[a]{there}[b]"
    redone = f"{left},zscale=transferin=linear:transfer=bt709,format=gbrap16le,{straight}"
    assert rendered(*from_light(held, clear=True)) == f"[a]unpremultiply=inplace=1,{redone}[b]"
    lost = "zscale=transferin=bt709:transfer=linear,format=gbrpf32le"
    # packed between: swscale loses rows from one planar form to the other
    bare = f"[a]format=rgb48le,format=gbrp16le,{lost}[b]"
    assert rendered(*to_light(held, clear=False)) == bare


@pytest.mark.parametrize(
    ("across", "down", "filters", "steps"),
    [
        ("0.5", "0.5", 1, 6),
        ("100", "100", 1, 6),
        ("100", "100.1", 2, 3),  # either: one scale is both's
        ("100.1", "100", 2, 3),
        ("1024", "1024", 2, 3),
        ("1448", "1024", 2, 3),  # 1024 * sqrt(2) is 1448.15
        ("1449", "1024", 3, 3),
        ("2048", "1024", 4, 3),
    ],
)
def test_a_gaussian_s_filters(across: str, down: str, filters: int, steps: int) -> None:
    """As many as hold it, each within gblur's 1024; their variances sum to the one asked."""
    made = gaussian(Fraction(across), Fraction(down))
    options = [dict(cast_options(blur)) for blur in made]
    assert len(made) == filters
    assert {o["steps"] for o in options} == {str(steps)}
    for key, asked in (("sigma", across), ("sigmaV", down)):
        sigmas = [float(o[key]) for o in options]
        assert max(sigmas) <= 1024
        assert math.isclose(sum(s * s for s in sigmas), float(asked) ** 2, rel_tol=1e-6)


def cast_options(blur: Filter) -> list[tuple[str, str]]:
    assert blur.name == "gblur"
    return [arg for arg in blur.args if isinstance(arg, tuple)]


def test_a_sigma_s_digits() -> None:
    assert rendered(*gaussian(Fraction("10.8"), Fraction("12.50"))) == (
        "[a]gblur=sigma=10.8:sigmaV=12.5:steps=6[b]"
    )
    assert "sigma=0.01:sigmaV=0.011:" in rendered(*gaussian(Fraction(1, 101), Fraction(11, 1000)))
    assert "sigma=0.333333333:" in rendered(*gaussian(Fraction(1, 3), Fraction(1, 3)))


def test_the_planes_blurred() -> None:
    for sigma, filters in ((100, 1), (101, 2)):
        made = gaussian(Fraction(sigma), Fraction(sigma), planes=5)
        assert [dict(cast_options(blur))["planes"] for blur in made] == ["5"] * filters


@pytest.mark.parametrize(
    ("size", "broken"),
    [((16, 1080), True), ((17, 1080), False), ((1920, 20), True), ((1920, 21), False)],
)
def test_the_sizes_gblurs_vector_code_breaks_at(size: tuple[int, int], broken: bool) -> None:
    assert outpaced(*size, threads=20) is broken


@pytest.mark.parametrize(
    ("tag", "graphics", "bound"),
    [("bt709", 1, 1), (None, 1, 1), ("smpte2084", 2.03, 100), ("arib-std-b67", 2.03, 100)],
)
def test_whites_light(tag: str | None, graphics: float, bound: int) -> None:
    """BT.2408's 203 nits, and PQ's 10,000, where zimg's 1 is 100."""
    held = video(color_transfer=tag)
    assert white(held) == pytest.approx(graphics)
    assert most(held) == bound
