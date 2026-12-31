"""What the source holds, kept: its depth, alpha, fields, light and rate (graph/source.py...)."""

import json
from dataclasses import replace
from fractions import Fraction
from typing import Final, Literal, cast

import pytest

from ffman.effects import parse_specs
from ffman.effects.frame import Frame
from ffman.effects.stages import ALL, STAGE_A, Effects, chain, keeps_alpha
from ffman.errors import FfmanError
from ffman.graph import Labels, Open
from ffman.graph.gif import gif_tail
from ffman.graph.script import Held, halving
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import (
    deep,
    depth,
    fields_note,
    full_range,
    grey,
    halved,
    halved_down,
    held_in,
    interlaced,
    opaque,
    rgb,
    straight,
    tagged,
    transparent,
    without_alpha,
)
from ffman.media.probe import Rational, Video, parse
from ffman.plan.geometry import check_fit
from tests.support.media import tool

SQUARE: Final = Rational(1, 1)


def video(**stream: object) -> Video:
    shape = {"codec_type": "video", "codec_name": "ffv1", "width": 64, "height": 36, **stream}
    found = parse(json.dumps({"streams": [shape]})).video
    assert found is not None
    return found


@pytest.mark.parametrize(
    ("pix_fmt", "is_deep", "is_clear"),
    [
        (None, False, False),
        ("yuv420p", False, False),
        ("yuv410p", False, False),  # a subsampling, not a depth
        ("nv12", False, False),
        ("rgb24", False, False),
        ("pal8", False, True),
        ("rgba", False, True),
        ("ya8", False, True),
        ("gbrap", False, True),
        ("yuv420p9le", True, False),
        ("yuv420p10le", True, False),
        ("p010le", True, False),
        ("gray12be", True, False),
        ("gbrp16le", True, False),
        ("rgb48be", True, False),
        ("rgba64be", True, True),
        ("ya16be", True, True),
        ("yuva444p10le", True, True),
        ("gbrapf32le", True, True),
    ],
)
def test_a_format_s_depth_and_alpha(pix_fmt: str | None, *, is_deep: bool, is_clear: bool) -> None:
    held = video(pix_fmt=pix_fmt)
    assert (deep(held), transparent(held)) == (is_deep, is_clear)
    assert rgb(held) == ("gbrp16le" if is_deep else "gbrp")


@pytest.mark.ffmpeg
def test_every_format_ffmpeg_has(ffmpeg: str) -> None:
    listed = tool(ffmpeg, "-hide_banner", "-pix_fmts").split("-----", 1)[1]
    formats = [line.split() for line in listed.splitlines()[1:]]
    decoded = [f for f in formats if "H" not in f[0] and "B" not in f[0]]  # no device's memory
    assert len(decoded) > 200
    for _, name, components, _, depths in decoded:
        if name.startswith("bayer"):  # a sensor's: its component's bits a pixel's share
            continue
        held = video(pix_fmt=name)
        assert depth(held) == max(8, *(int(d) for d in depths.split("-"))), name
        assert transparent(held) == (int(components) in {2, 4} or name == "pal8"), name


@pytest.mark.parametrize(
    ("order", "fields"),
    [
        (None, False),
        ("progressive", False),
        ("unknown", False),
        *((o, True) for o in ("tt", "bb", "tb", "bt")),
    ],
)
def test_which_pictures_are_fields(order: str | None, *, fields: bool) -> None:
    assert interlaced(video(field_order=order)) is fields


@pytest.mark.parametrize("order", ["tt", "progressive"])
@pytest.mark.parametrize("rotation", [None, "0", "90", "180", "-180", "-90"])
def test_a_turned_pictures_fields_are_left(order: str, rotation: str | None) -> None:
    held = replace(video(field_order=order), rotation=rotation)
    rows = rotation in {None, "0", "180", "-180"}
    assert interlaced(held) is (order == "tt" and rows)
    told = {
        True: "interlaced: deinterlaced, a frame a pair of fields",
        False: "interlaced, and turned by its display matrix: its fields left as they are",
    }
    assert fields_note(held) == (told[rows] if order == "tt" else None)


@pytest.mark.parametrize(
    ("primaries", "transfer", "said"),
    [
        ("bt2020", "smpte2084", "setparams=color_primaries=bt2020:color_trc=smpte2084"),
        ("bt709", None, "setparams=color_primaries=bt709"),
        ("unknown", "bt709", "setparams=color_trc=bt709"),
        ("reserved", "unknown", None),
        (None, None, None),
    ],
)
def test_the_colours_names_a_merge_is_given(
    primaries: str | None, transfer: str | None, said: str | None
) -> None:
    held = video(color_primaries=primaries, color_transfer=transfer)
    assert [f.render() for f in tagged(held)] == ([] if said is None else [said])


@pytest.mark.ffmpeg
def test_every_full_range(ffprobe: str) -> None:
    """Said full, each format but an RGB's is; said nothing, a JPEG's alone."""
    shown = tool(ffprobe, "-v", "error", "-show_pixel_formats", "-of", "json")
    formats = cast("dict[str, list[dict[str, object]]]", json.loads(shown))["pixel_formats"]
    seen = 0
    for each in formats:
        name, flags = str(each["name"]), cast("dict[str, int]", each["flags"])
        if flags["hwaccel"] or flags["bitstream"] or name.startswith(("bayer", "xyz")):
            continue
        held = replace(video(), pix_fmt=name)
        rgb = bool(flags["rgb"] or flags["palette"])
        assert full_range(replace(held, color_range="pc")) is not rgb, name
        assert full_range(held) is name.startswith("yuvj"), name
        assert full_range(replace(held, color_range="tv")) is name.startswith("yuvj"), name
        seen += 1
    assert seen > 200


@pytest.mark.ffmpeg
def test_every_format_of_halved_colours(ffprobe: str) -> None:
    listed = tool(ffprobe, "-v", "error", "-show_pixel_formats", "-of", "json")
    formats = cast("dict[str, list[dict[str, object]]]", json.loads(listed))["pixel_formats"]
    for of in formats:
        flags = cast("dict[str, int]", of["flags"])
        if flags["hwaccel"] or str(of["name"]).startswith("bayer"):
            continue
        shifts = (of.get("log2_chroma_w"), of.get("log2_chroma_h"))
        assert halved(video(pix_fmt=str(of["name"]))) == any(shifts), of["name"]


@pytest.mark.ffmpeg
def test_every_transparent_format_less_its_alpha(ffprobe: str) -> None:
    listed = tool(ffprobe, "-v", "error", "-show_pixel_formats", "-of", "json")
    formats = cast("dict[str, list[dict[str, object]]]", json.loads(listed))["pixel_formats"]
    known = {str(of["name"]): of for of in formats}
    shape = ("log2_chroma_w", "log2_chroma_h")
    for name, of in known.items():
        if not transparent(video(pix_fmt=name)) or name.endswith("be"):
            continue
        left = without_alpha(video(pix_fmt=name))[-1].render().removeprefix("format=")
        flags = cast("dict[str, int]", known[left]["flags"])
        assert not flags["alpha"], (name, left)
        assert [known[left].get(k) for k in shape] == [of.get(k) for k in shape], (name, left)
        assert deep(video(pix_fmt=left)) == deep(video(pix_fmt=name)), (name, left)


@pytest.mark.parametrize(
    ("held", "left"),
    [
        ("yuva420p", ["format=yuv420p"]),
        ("yuva444p10le", ["format=yuv444p10le"]),
        ("gbrap", ["format=gbrp"]),
        ("gbrap12le", ["format=rgb48le", "format=gbrp12le"]),
        ("rgba", ["format=gbrp"]),
        ("ya8", ["format=gray"]),
        ("ya16le", ["format=gray16le"]),
        ("yaf32le", ["format=gbrp16le"]),
        ("ayuv64le", ["format=yuv444p16le"]),
        ("vuya", ["format=yuv444p"]),
    ],
)
def test_a_format_without_its_alpha(held: str, left: list[str]) -> None:
    assert [f.render() for f in without_alpha(video(pix_fmt=held))] == left


def test_a_script_alone_is_drawn_on_the_sources_own_format() -> None:
    clear = video(pix_fmt="yuva420p10le", color_range="tv", color_primaries="bt709")
    clear = replace(clear, color_space="bt709", sar=Rational(1, 1))
    frame = Frame.resized(64, 36, clear, clear=True)
    fx = Effects((), frame, Labels(), frame.ass("s", "f"))
    made = chain(fx, Open(("0:V:0",)), restore=True).close("v").render()
    ends = "format=yuva420p10le,setparams=range=tv:colorspace=bt709:color_primaries=bt709,format=yuva420p10le[v]"
    level = "setparams=range=pc:colorspace=unknown"
    assert made.startswith("[0:V:0]format=yuva420p10le,split=3[su][sb][sa];")
    assert "[sb]ass=filename=s:fontsdir=f[so];" in made
    # the picture's transparency as a grey of its own format, the colours' its pixels' mean
    grey = "map0s=0:map0p=3:map1s=0:map1p=3:map2s=0:map2p=3:format=yuv444p10le"
    mean = "scale=flags=area:out_h_chr_pos=128:out_v_chr_pos=128,format=yuv420p10le"
    assert f"[sa]{level},mergeplanes={grey},{mean},negate,split" in made
    assert made.endswith(ends)
    # an output that holds no alpha: on the colours as they are
    opaque = Effects((), Frame.resized(64, 36, clear), Labels(), frame.ass("s", "f"))
    made = chain(opaque, Open(("0:V:0",)), restore=True).close("v").render()
    assert made == "[0:V:0]ass=filename=s:fontsdir=f,format=yuva420p10le[v]"
    assert held_in(video(pix_fmt="gbrap12le"), own=True) == "gbrap12le"
    assert held_in(video(pix_fmt="gbrap12le"), own=False) == "gbrap16le"
    assert held_in(video(pix_fmt="rgba"), own=True) == "gbrap"
    assert held_in(video(pix_fmt="gbrapf32le"), own=True) == "gbrap16le"
    assert held_in(video(pix_fmt=None), own=True) == "gbrap"


@pytest.mark.parametrize(
    ("form", "down"),
    [
        *(("yuv420p", True), ("yuvj420p", True), ("nv12", True), ("nv21", True), ("p016le", True)),
        *(("yuv422p", False), ("nv16", False), ("nv20le", False), ("p210le", False)),
    ],
)
def test_whose_colours_are_halved_down(form: str, *, down: bool) -> None:
    assert halved_down(video(pix_fmt=form)) == down


def built(pix_fmt: str) -> str:
    frame = Frame.resized(64, 36, video(pix_fmt=pix_fmt))
    fx = Effects(parse_specs(["invert"]), frame, Labels())
    return chain(fx, Open(("0:V:0",)), restore=True).close("v").render()


def test_an_alpha_is_put_back_after_the_effects() -> None:
    whole = "map0s=0:map0p=0:map1s=0:map1p=1:map2s=0:map2p=2:map3s=1:map3p=0"
    assert built("yuva444p10le") == (
        "[0:V:0]format=gbrap16le,split[ac][aw];[aw]extractplanes=a[aa];"
        "[ac]format=rgb48le,format=gbrp16le,negate,format=gbrp16le[ad];"
        f"[ad][aa]mergeplanes={whole}:format=gbrap16le,format=yuva444p10le[v]"
    )
    assert f"mergeplanes={whole}:format=gbrap,format=ya8[v]" in built("ya8")


@pytest.mark.parametrize(
    ("pix_fmt", "own"),
    [("gray10le", "gbrp10le"), ("gray16be", "gbrp16le"), ("grayf32le", "gbrp16le")],
)
@pytest.mark.parametrize(
    ("said", "matrix"),
    [(None, "unknown"), ("reserved", "unknown"), ("unknown", "unknown"), ("bt709", "bt709")],
)
def test_a_deep_greys_way_back(pix_fmt: str, own: str, said: str | None, matrix: str) -> None:
    assert [f.render() for f in grey(video(pix_fmt=pix_fmt, color_space=said))] == [
        "colorchannelmixer=gr=0.299:gg=0.587:gb=0.114",
        "zscale",
        f"format={own}",
        "extractplanes=g",
        f"setparams=colorspace={matrix}",
    ]


@pytest.mark.parametrize("pix_fmt", ["gray", "yuv420p10le", "gbrp16le", "ya16le", None])
def test_no_other_goes_that_way(pix_fmt: str | None) -> None:
    assert grey(video(pix_fmt=pix_fmt)) == ()


def test_a_deep_alphas_colours_go_packed_where_swscale_loses_rows() -> None:
    assert [f.render() for f in opaque(video(pix_fmt="gbrap16le"))] == [
        "format=rgb48le",
        "format=gbrp16le",
    ]
    assert [f.render() for f in opaque(video(pix_fmt="gbrap10le"))] == ["format=gbrp16le"]
    assert [f.render() for f in opaque(video(pix_fmt="gbrap"))] == ["format=gbrp"]


def test_whose_alpha_is_kept() -> None:
    clear, opaque = (Frame.resized(64, 36, video(pix_fmt=p)) for p in ("rgba", "rgb24"))
    asked = parse_specs(["blur"])
    assert keeps_alpha(Effects(asked, clear, Labels()), ALL)
    assert not keeps_alpha(Effects(asked, opaque, Labels()), ALL)
    assert not keeps_alpha(Effects((), clear, Labels()), ALL)
    drawn = clear.ass("s.ass", "f")
    assert keeps_alpha(Effects((), clear, Labels(), drawn), ALL)
    assert not keeps_alpha(Effects((), opaque, Labels(), drawn), ALL)
    assert not keeps_alpha(Effects(asked, clear, Labels()), STAGE_A)


@pytest.mark.parametrize(
    ("rate", "loop", "fps"),
    [
        (None, "loop", ""),
        (None, "reverse", ""),
        (Fraction(50), "loop", ""),
        (Fraction(51), "loop", "fps=50,"),
        (Fraction(60), "once", "fps=50,"),
        (Fraction(60), "reverse", "fps=50,"),
        (Fraction(30000, 1001), "reverse", "fps=30000/1001,"),
        (Fraction(25), "once", ""),
    ],
)
def test_a_gif_s_rate(
    rate: Fraction | None, loop: Literal["once", "loop", "reverse"], fps: str
) -> None:
    text = gif_tail(Open(("a",)), loop, Labels(), rate=rate).close("v").render()
    assert text.startswith(f"[a]{fps}split")


def test_a_gif_keeps_a_colour_for_a_transparency_it_has() -> None:
    kept = [
        gif_tail(Open(("a",)), "once", Labels(), clear=clear).close("v").render()
        for clear in (True, False)
    ]
    assert ["reserve_transparent=1" in text for text in kept] == [True, False]


@pytest.mark.parametrize(
    ("num", "den", "rate"),
    [
        (25, 1, Fraction(25)),
        (30000, 1001, Fraction(30000, 1001)),
        (1, 2, Fraction(1, 2)),
        (0, 1, None),
        (1, 0, None),
    ],
)
def test_a_base_rate(num: int, den: int, rate: Fraction | None) -> None:
    assert Rational(num, den) == video(r_frame_rate=f"{num}/{den}").r_frame_rate
    assert video(r_frame_rate=f"{num}/{den}").base_rate() == rate
    assert video().base_rate() is None


@pytest.mark.parametrize(
    ("size", "target", "video_", "fits"),
    [
        ((1000, 4), (100, 100), True, False),  # 0.4 of a row
        ((1000, 15), (100, 100), True, True),  # 1.5, 2
        ((1000, 14), (100, 100), True, False),  # 1.4: 1, a video's 0
        ((1000, 14), (100, 100), False, True),  # an image's 1
        ((1000, 4), (100, 100), False, False),
        ((1000, 5), (100, 100), False, True),  # 0.5: 1
        ((4, 1000), (100, 100), False, False),  # no column
        ((4, 1000), (4, 1000), True, True),
    ],
)
def test_a_fit_too_thin(
    size: tuple[int, int], target: tuple[int, int], *, video_: bool, fits: bool
) -> None:
    source, into = Displayed(*size, *size, Fraction(1)), Target(*target, None)
    if fits:
        check_fit(source, into, video=video_)
        return
    with pytest.raises(FfmanError) as refused:
        check_fit(source, into, video=video_)
    shapes = f"{size[0]}x{size[1]} into {target[0]}x{target[1]}"
    why = f"a fit of {shapes} leaves no picture: --resize-mode cover or stretch"
    assert str(refused.value) == why


@pytest.mark.parametrize(
    ("codec", "form", "divided"),
    [
        ("jpegxl", "rgba", True),
        ("jpegxl_anim", "rgba", True),
        ("exr", "gbrapf32le", True),
        ("exr", "gbrpf32le", False),
        ("png", "rgba", False),
        (None, "rgba", False),
    ],
)
def test_colours_that_may_come_multiplied_are_made_straight(
    codec: str | None, form: str, *, divided: bool
) -> None:
    said = tuple(f.render() for f in straight(replace(video(pix_fmt=form), codec=codec)))
    assert said == ((f"format=pix_fmts={form}:alpha_modes=straight",) if divided else ())


@pytest.mark.parametrize(
    ("size", "pair", "padded"),
    [
        ((64, 48), (2, 2), None),
        ((65, 48), (2, 2), (66, 48)),
        ((3, 5), (2, 2), (4, 6)),
        ((2, 40), (2, 2), (4, 40)),  # swscale makes no mean of a side's only two
        ((1, 1), (2, 2), (2, 2)),
        ((1, 1), (2, 1), (2, 1)),  # a side not halved: as it is
        ((4, 2), (2, 1), None),
    ],
)
def test_a_halved_grey_is_padded_to_its_pairs(
    size: tuple[int, int], pair: tuple[int, int], padded: tuple[int, int] | None
) -> None:
    made = [f.render() for f in halving(Held("", *size), pair, "yuv420p")]
    if padded is None:
        assert [f.partition("=")[0] for f in made] == ["scale", "format"]
        return
    right, bottom = padded[0] - size[0], padded[1] - size[1]
    assert made[0] == f"pad={padded[0]}:{padded[1]}"
    assert made[1] == f"fillborders=right={right}:bottom={bottom}"
    assert made[-1] == f"crop=w={size[0]}:h={size[1]}:x=0:y=0:exact=1"
