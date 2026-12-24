"""The inversion of a source's own picture, its codes worked by hand (effects/invert.py)."""

import json
from fractions import Fraction

import pytest

from ffman.effects import parse_specs
from ffman.effects.frame import Frame
from ffman.effects.invert import as_it_is, first
from ffman.effects.stages import STAGE_A, STAGE_B, Effects, before_dither, chain
from ffman.graph import Filter, Labels, Open
from ffman.media.probe import Video, parse
from tests.support.media import tool


def video(pix_fmt: str | None, **stream: object) -> Video:
    shape = {"codec_type": "video", "codec_name": "ffv1", "width": 64, "height": 36}
    named = {} if pix_fmt is None else {"pix_fmt": pix_fmt}
    found = parse(json.dumps({"streams": [shape | named | stream]})).video
    assert found is not None
    return found


def turned(pix_fmt: str | None, **stream: object) -> str:
    return ",".join(f.render() for f in as_it_is(video(pix_fmt, **stream)))


@pytest.mark.parametrize(
    ("pix_fmt", "said", "graph"),
    [
        # limited, said or not: 16 + 235 - Y, 2 * 128 - C, and their multiples past 8 bits
        ("yuv420p", None, "format=yuv420p,lut=c0=251-val:c1=256-val:c2=256-val"),
        ("yuv420p", "tv", "format=yuv420p,lut=c0=251-val:c1=256-val:c2=256-val"),
        ("yuv422p10le", "tv", "format=yuv422p10le,lut=c0=1004-val:c1=1024-val:c2=1024-val"),
        ("yuva420p", "tv", "format=yuva420p,lut=c0=251-val:c1=256-val:c2=256-val"),
        # full: 2^n - 1 - Y, and the chroma's centre the same
        ("yuv420p", "pc", "format=yuv420p,lut=c0=255-val:c1=256-val:c2=256-val"),
        ("yuvj420p", None, "format=yuvj420p,lut=c0=255-val:c1=256-val:c2=256-val"),
        ("yuv444p12le", "pc", "format=yuv444p12le,lut=c0=4095-val:c1=4096-val:c2=4096-val"),
        # a grey is full unless said limited
        ("gray", None, "format=gray,negate"),
        ("gray10le", "pc", "format=gray10le,negate"),
        ("gray", "tv", "format=gray,lut=c0=251-val"),
        ("gray10le", "tv", "format=gray10le,lut=c0=1004-val"),
        ("rgba", "pc", "format=rgba,negate"),
        ("gbrap", "tv", "format=gbrap,lut=c0=251-val:c1=251-val:c2=251-val"),
        ("gbrap10le", "tv", ""),  # lut would clip its alpha
        ("gbrap10le", "pc", "format=gbrap10le,negate"),
        ("gbrp10le", "tv", "format=gbrp10le,lut=c0=1004-val:c1=1004-val:c2=1004-val"),
        ("rgb48be", "pc", "format=rgb48le,negate"),  # the same samples, their bytes the other way
        ("gbrp10le", None, "format=gbrp10le,negate"),
        # none that lut and negate take: in RGB
        ("yuva444p10le", "tv", ""),
        ("pal8", "pc", ""),
        ("ya8", "pc", ""),
        ("nv12", "tv", ""),
        (None, None, ""),
    ],
)
def test_a_sources_own_picture(pix_fmt: str | None, said: str | None, graph: str) -> None:
    assert turned(pix_fmt, color_range=said) == graph


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_an_hdr_picture_is_not_turned_as_it_is(transfer: str) -> None:
    assert turned("yuv420p10le", color_transfer=transfer) == ""


@pytest.mark.parametrize(
    ("matrix", "exact"),
    [
        *(("bt709", True), ("bt2020nc", True), ("ycgco", True), ("chroma-derived-nc", True)),
        *(("bt2020c", False), ("chroma-derived-c", False), ("ictcp", False), ("ipt-c2", False)),
        *(("smpte2085", False), ("ycgco-re", False), ("ycgco-ro", False)),
    ],
)
def test_a_matrix_whose_codes_are_no_weighted_sum_is_not(matrix: str, *, exact: bool) -> None:
    """A constant luminance's colours would be near alone, YCgCo-R's white a grey."""
    assert bool(turned("yuv444p10le", color_space=matrix)) is exact
    assert turned("gray10le", color_space=matrix, color_range="tv")  # a grey has none


@pytest.mark.ffmpeg
@pytest.mark.parametrize("said", [None, "tv", "pc"])
def test_ffmpeg_takes_each_format_as_it_is(ffmpeg: str, said: str | None) -> None:
    """With no conversion of its own allowed: one it did not take would fail."""
    listed = tool(ffmpeg, "-v", "error", "-pix_fmts").splitlines()
    names = [line.split()[1] for line in listed if line[:2] == "IO"]
    held = {name: as_it_is(video(name, color_range=said)) for name in names}
    taken = {name: filters for name, filters in held.items() if filters}
    assert len(taken) >= 80
    chains = [
        f"color=s=16x16:d=0.04,scale,format={name},scale,{','.join(f.render() for f in filters)}[{name}]"
        for name, filters in taken.items()
    ]
    argv = [
        ffmpeg,
        "-v",
        "error",
        "-noauto_conversion_filters",
        "-filter_complex",
        ";".join(chains),
    ]
    for name in taken:
        argv += ["-map", f"[{name}]", "-f", "null", "-"]
    _ = tool(*argv)


def test_a_resize_to_an_odd_side_is_left_in_rgb() -> None:
    """The resize made it RGB: 4:2:0 named after it reached back to its pad, refused, or its crop."""

    def named(width: int, height: int, *, resized: bool, pix_fmt: str = "yuvj420p") -> bool:
        held, whole = video(pix_fmt), Fraction(1)
        frame = Frame(width, height, whole, held, squared=resized)
        return first(Open(("v",)), frame, Labels()) is not None

    assert named(64, 36, resized=True)
    assert not named(63, 36, resized=True)
    assert not named(64, 35, resized=True)
    assert named(63, 35, resized=False)  # its own size
    assert named(63, 35, resized=True, pix_fmt="yuvj444p")


@pytest.mark.parametrize("codec", ["mjpeg", "webp"])
def test_an_images_profile_goes_past_lut(codec: str) -> None:
    fx = Effects(
        parse_specs(["invert"]),
        Frame.resized(64, 36, video("yuvj420p", codec_name=codec)),
        Labels(),
    )
    made = chain(fx, Open(("v",)), restore=False).close("o").render()
    assert made == (
        "[v]split[bo][bs];"
        "[bs]format=yuvj420p,lut=c0=255-val:c1=256-val:c2=256-val[sft];"
        "[bo]format=yuvj420p[icc];[icc][sft]blend=all_mode=normal:all_opacity=0[o]"
    )


def drawn(*specs: str, pix_fmt: str = "yuv420p") -> Effects:
    return Effects(parse_specs(list(specs)), Frame.resized(64, 36, video(pix_fmt)), Labels())


@pytest.mark.parametrize("name", ["blur", "pixelate"])
@pytest.mark.parametrize(("pix_fmt", "clear"), [("yuv420p", False), ("yuva420p", True)])
def test_after_an_average_it_is_in_rgb(name: str, pix_fmt: str, *, clear: bool) -> None:
    """The averaged picture is RGB: back in the source's halved colours, it would lose some."""
    frame = Frame.resized(64, 36, video(pix_fmt), clear=clear)
    fx = Effects(parse_specs(["invert", name]), frame, Labels())
    whole = chain(fx, Open(("v",)), restore=True).close("o").render()
    for made in (whole, before_dither(fx, Open(("v",))).close("o").render()):
        assert "format=gbrp,negate" in made
        assert "lut=" not in made


def test_it_is_first_before_every_other() -> None:
    made = chain(drawn("halation", "invert"), Open(("v",)), restore=True).close("o").render()
    assert made.startswith("[v]format=yuv420p,lut=c0=251-val:c1=256-val:c2=256-val,")
    assert "negate" not in made


def test_a_picture_inverted_as_it_is_needs_nothing_more() -> None:
    """Neither the source's format given back, nor its alpha set apart."""
    for restore in (True, False):
        made = chain(drawn("invert", pix_fmt="rgba"), Open(("v",)), restore=restore)
        assert made.close("o").render() == "[v]format=rgba,negate[o]"


def test_a_mosh_inverts_once() -> None:
    """Before the melt, with the picture's own; never again after it."""
    fx, start = drawn("invert", "vhs"), Open(("v",))
    before = before_dither(fx, start, STAGE_A).close("o").render()
    assert before == "[v]format=yuv420p,lut=c0=251-val:c1=256-val:c2=256-val[o]"
    after = chain(fx, start, restore=True, stages=STAGE_B)
    assert Filter("negate") not in after.filters
    assert "lut=" not in after.close("o").render()
