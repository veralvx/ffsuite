"""A picture whose matrix ``ass`` or swscale has not: drawn on its codes, scaled under no name."""

from dataclasses import replace
from fractions import Fraction
from typing import Final

import pytest

from ffman.effects import parse_specs
from ffman.effects.frame import Frame, Stamp
from ffman.effects.stages import Effects, chain
from ffman.graph import Filter, Labels, Open
from ffman.graph.resize import Picture, ResizeMode, head
from ffman.graph.script import Held, drawn, halving
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import measured, transparent, undrawn, unnamed, without_alpha
from ffman.jobs.convert.burn import detection_chain
from ffman.jobs.convert.options import validate
from ffman.media.probe import Video
from ffman.options import CONVERT, parse
from tests.support.matrices import UNDRAWN
from tests.support.probed import video as sized

ICTCP: Final = replace(
    sized(64, 36),
    pix_fmt="yuv420p10le",
    color_space="ictcp",
    color_range="tv",
    color_primaries="bt2020",
    color_transfer="smpte2084",
)
SQUARE: Final = Fraction(1)
LEVEL: Final = "setparams=range=pc:colorspace=unknown"
NAMED: Final = "setparams=range=tv:colorspace=ictcp:color_primaries=bt2020:color_trc=smpte2084"
IN_RGB: Final = "mergeplanes=map0s=0:map0p=0:map1s=0:map1p=1:map2s=0:map2p=2:format"


def step() -> Filter:
    return Filter("scale", ("32", "18"))


def script() -> Filter:
    return Filter("ass", ("s",))


def rendered(filters: tuple[Filter, ...]) -> list[str]:
    return [f.render() for f in filters]


def on(video: Video, form: str | None = None, size: tuple[int, int] = (64, 36)) -> str:
    """A script over ``video``."""
    held = Held(form or video.pixels, *size)
    return drawn(Open(("0:v",)), (script(),), held, video, Labels()).close("v").render()


@pytest.mark.parametrize("matrix", UNDRAWN)
def test_a_matrix_neither_has(matrix: str) -> None:
    told = replace(ICTCP, color_space=matrix)
    assert undrawn(told) == matrix
    assert undrawn(replace(told, pix_fmt="gbrp10le")) is None  # an RGB is coded by none
    # a luma of fewer bits than its chromas is full there: what is filled black is 0
    none = LEVEL if matrix.startswith("ycgco") else "setparams=colorspace=unknown"
    assert rendered(unnamed(told, step())) == [
        none,
        "scale=32:18",
        "format=yuv420p10le",
        NAMED.replace("ictcp", matrix),
    ]
    assert unnamed(replace(told, pix_fmt="gbrp10le"), step()) == (step(),)


def test_ycgco_is_drawn_in_and_not_scaled() -> None:
    told = replace(ICTCP, color_space="ycgco")
    assert undrawn(told) is None
    assert rendered(unnamed(told, step()))[0] == "setparams=colorspace=unknown"
    assert on(told) == "[0:v]ass=s[v]"


@pytest.mark.parametrize("matrix", [None, "unknown", "bt709", "bt2020nc", "smpte240m", "fcc"])
def test_a_matrix_both_have(matrix: str | None) -> None:
    told = replace(ICTCP, color_space=matrix)
    assert undrawn(told) is None
    assert unnamed(told, step()) == (step(),)
    assert measured(told) == ()
    assert on(told) == "[0:v]ass=s[v]"


@pytest.mark.parametrize(
    ("matrix", "said"),
    [
        ("ictcp", ["setparams=colorspace=unknown"]),
        ("ycgco", ["setparams=colorspace=unknown"]),
        ("ycgco-re", [LEVEL, r"lut=c0=min(val*4\,maxval)"]),
        ("ycgco-ro", [LEVEL, r"lut=c0=min(val*2\,maxval)"]),
    ],
)
def test_a_bar_is_measured_on_all_of_the_lumas_codes(matrix: str, said: list[str]) -> None:
    told = replace(ICTCP, color_space=matrix)
    assert rendered(measured(told)) == said
    assert measured(replace(told, pix_fmt="gbrp")) == ()


def test_an_alpha_is_dropped_under_no_name() -> None:
    clear = replace(ICTCP, pix_fmt="yuva420p10le")
    assert rendered(without_alpha(clear)) == [
        "setparams=colorspace=unknown",
        "format=yuv420p10le",
        NAMED,
    ]


def test_a_halved_picture_is_drawn_on_plane_by_plane() -> None:
    wide = "scale=64:36:flags=neighbor,crop=w=64:h=36:x=0:y=0:exact=1,setsar=1:max=1"
    apart = "mergeplanes=map0s=0:map0p=0:map1s=1:map1p=0:map2s=2:map2p=0:format=gbrp10le"
    mean = "scale=flags=area:out_h_chr_pos=128:out_v_chr_pos=128,format=yuv420p10le"
    assert on(ICTCP) == ";".join(
        [
            f"[0:v]{LEVEL},format=yuv420p10le,setsar=1:max=1,split[do][db]",
            "[db]extractplanes=y+u+v[cl][cb][cr]",
            f"[cb]{wide}[cw]",
            f"[cr]{wide}[cw2]",
            f"[cl][cw][cw2]{apart},ass=s,{IN_RGB}=yuv444p10le,{LEVEL},{mean}[sft]",
            # the original's frames, whose light is told: the drawing over all of them
            "[do]format=yuv420p10le[icc]",
            f"[icc][sft]blend=all_mode=normal:all_opacity=0,{NAMED}[v]",
        ]
    )


@pytest.mark.parametrize(
    ("form", "size", "wide", "centre"),
    [
        ("yuv420p", (65, 37), "66:38", ("128", "128")),
        ("yuv422p12le", (65, 37), "66:37", ("128", "128")),
        ("yuv440p", (65, 37), "65:38", ("128", "128")),
        ("yuv411p", (65, 37), "68:37", ("384", "128")),
        ("yuv410p", (65, 37), "68:40", ("384", "384")),
    ],
)
def test_what_pixels_share_a_chroma(
    form: str, size: tuple[int, int], wide: str, centre: tuple[str, str]
) -> None:
    made = on(replace(ICTCP, pix_fmt=form), size=size)
    crop = f"crop=w={size[0]}:h={size[1]}:x=0:y=0:exact=1"
    assert made.count(f"scale={wide}:flags=neighbor,{crop},setsar=1:max=1") == 2
    assert f"scale=flags=area:out_h_chr_pos={centre[0]}:out_v_chr_pos={centre[1]}" in made


def test_a_whole_picture_is_called_an_rgb() -> None:
    made = on(replace(ICTCP, pix_fmt="yuv444p12le"))
    drawing = f"{IN_RGB}=gbrp12le,ass=s,{IN_RGB}=yuv444p12le,{LEVEL}[sft]"
    assert made.startswith(
        f"[0:v]{LEVEL},format=yuv444p12le,setsar=1:max=1,split[do][db];[db]{drawing}"
    )


@pytest.mark.parametrize("form", ["gray10le", "ya8"])
def test_a_greys_matrix_is_passed_over(form: str) -> None:
    """ffmpeg's filters call a grey's frames of none: it has no colours for one to code."""
    told = replace(ICTCP, pix_fmt=form)
    assert undrawn(told) is None
    assert measured(told) == ()
    assert unnamed(told, step()) == (step(),)
    assert on(told) == "[0:v]ass=s[v]"


@pytest.mark.parametrize("matrix", [*UNDRAWN, "ycgco"])
def test_no_rgb_is_made_under_no_name(matrix: str) -> None:
    """A scale's next would have it, by the wrong matrix: its own format is said first."""
    told = replace(ICTCP, color_space=matrix)
    assert rendered(unnamed(told, step()))[-2] == "format=yuv420p10le"
    spread = Filter("format", ("yuv444p10le",))
    assert rendered(unnamed(told, spread, step()))[-2] == "format=yuv444p10le"
    said = rendered(unnamed(told, step(), spread))
    assert said.count("format=yuv444p10le") == 1  # said already: once
    assert unnamed(told, Filter("format", ("gbrp16le",)), step())[0].name == "format"  # refused


@pytest.mark.parametrize(
    ("form", "apart"),
    [
        ("nv12", "yuv420p"),
        ("nv21", "yuv420p"),
        ("nv16", "yuv422p"),
        ("uyvy422", "yuv422p"),
        ("yuv440p10be", "yuv440p10le"),
        ("p010le", "yuv420p10le"),
        ("yuv422p10be", "yuv422p10le"),
        ("xv36le", "yuv444p12le"),
    ],
)
def test_a_packed_one_is_taken_apart_and_put_back(form: str, apart: str) -> None:
    made = on(replace(ICTCP, pix_fmt=form))
    assert made.startswith(f"[0:v]{LEVEL},format={apart},setsar=1:max=1,split")
    assert made.endswith(f"[icc][sft]blend=all_mode=normal:all_opacity=0,format={form},{NAMED}[v]")


def test_four_of_a_line_are_met_at_their_middle() -> None:
    assert rendered(halving(Held("", 4, 4), (4, 4), "yuv410p")) == [
        "pad=8:8",
        "fillborders=right=4:bottom=4",
        "scale=flags=area:out_h_chr_pos=384:out_v_chr_pos=384",
        "format=yuv410p",
        "crop=w=4:h=4:x=0:y=0:exact=1",
    ]


def test_a_line_of_one_over_four_is_two_fours() -> None:
    assert rendered(halving(Held("", 5, 8), (4, 1), "yuv411p"))[0] == "pad=8:8"
    assert rendered(halving(Held("", 6, 8), (4, 1), "yuv411p"))[0] == "pad=8:8"


def _drawing(video: Video, *specs: str, sar: Fraction = SQUARE) -> str:
    frame = Frame(64, 36, sar, video, Stamp("cam", "f"), clear=transparent(video))
    fx = Effects(parse_specs(list(specs)), frame, Labels(), frame.ass("s", "f"))
    return chain(fx, Open(("0:v",)), restore=False).close("v").render()


def test_a_transparent_one_is_drawn_on_its_codes_too() -> None:
    made = _drawing(replace(ICTCP, pix_fmt="yuva444p10le"))
    ass = "ass=filename=s:fontsdir=f"
    on_codes = f"{IN_RGB}=gbrp10le,{ass},{IN_RGB}=yuv444p10le,{LEVEL}"
    assert f"[sb]{LEVEL},setsar=1:max=1,{on_codes}[so]" in made
    # what it covers is found as it is drawn, on codes too: twice, over the clear and over nothing
    assert f"[ae]{on_codes}[ag]" in made
    assert f"lut=c0=0:c1=0:c2=0,{on_codes}[ah]" in made


def test_pixels_of_another_shape_keep_it() -> None:
    held = Held("yuv420p10le", 64, 36, Fraction(128, 117))
    made = drawn(Open(("0:v",)), (script(),), held, ICTCP, Labels()).close("v").render()
    assert made.count("setsar=128/117:max=128") == 3  # the picture's, and each chroma's, scaled
    assert made.count("setsar") == 3


def test_a_transparent_one_of_halved_colours_is_too() -> None:
    made = _drawing(replace(ICTCP, pix_fmt="yuva420p10le"), sar=Fraction(128, 117))
    # the picture four times -- under, drawn on, its alpha, over --, and two chromas scaled at each
    # of three drawings: over it, over the clear and over nothing
    assert made.count("setsar=128/117:max=128") == 4 + 2 * 3
    assert made.count("setsar") == 10
    assert made.count("ass=") == 3


@pytest.mark.parametrize("matrix", ["ictcp", "bt709"])
def test_a_stamp_and_the_subtitles_are_drawn_at_once(matrix: str) -> None:
    """Where the planes are taken apart, once; where not, each as it stood."""
    made = _drawing(replace(ICTCP, color_space=matrix), "camcorder")
    assert made.count("ass=") == 2
    assert made.count("split") == (1 if matrix == "ictcp" else 0)


@pytest.mark.parametrize("mode", ["stretch", "cover", "fit"])
def test_a_resize_is_under_no_name(mode: ResizeMode) -> None:
    source = Displayed(48, 36, 64, 36, Fraction(3, 4))
    picture = Picture(source, Target(32, 32, None), ICTCP, moving=True)
    text = head(mode, Fraction(0), picture, Labels())[0].close("v").render()
    assert text.startswith("[0:V:0]setparams=colorspace=unknown,scale=iw*sar:ih:")
    assert text.endswith(f",{NAMED},setsar=1[v]")
    assert text.count("setparams") == 2


@pytest.mark.parametrize(
    ("sar", "first"),
    [(Fraction(1), "[0:V:0]split"), (Fraction(3, 4), "[0:V:0]setparams=colorspace=unknown,scale")],
)
def test_what_is_before_blurred_bars_is_under_no_name(sar: Fraction, first: str) -> None:
    source = Displayed(48, 36, 64, 36, sar)
    picture = Picture(source, Target(32, 64, None), ICTCP, moving=True)
    text = head("fit", "auto", picture, Labels())[0].close("v").render()
    assert text.startswith(first)
    fit = "force_original_aspect_ratio=decrease:force_divisible_by=2:"
    assert f"setparams=colorspace=unknown,scale=32:64:{fit}" in text


@pytest.mark.parametrize(
    ("form", "matrix", "ends"),
    [
        ("yuv420p10le", "bt709", ""),
        ("yuv420p10le", "ictcp", "setparams=colorspace=unknown,"),
        ("yuva420p10le", "ictcp", f",format=yuv420p10le,{NAMED},setparams=colorspace=unknown,"),
    ],
)
def test_a_bar_is_looked_for_under_no_name(form: str, matrix: str, ends: str) -> None:
    o = validate(parse("convert", CONVERT, ["-i", "a.mkv", "--burn-subs", "x.srt"]))
    told = replace(ICTCP, pix_fmt=form, color_space=matrix)
    made = detection_chain(o, None, told, clear=False, whole=False)
    assert made.endswith(ends)
    assert ("setparams" in made) == (matrix == "ictcp")
