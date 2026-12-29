import re
from dataclasses import replace

import pytest

from ffman.effects import parse_specs
from ffman.effects.dither import dithered, palette_graph
from ffman.effects.frame import Frame
from ffman.effects.stages import STAGE_A, STAGE_B, Effects, before_dither, chain
from ffman.graph import Filter, Labels, Open
from ffman.media.probe import Video


def video() -> Video:
    return Video(
        "h264",
        320,
        180,
        None,
        None,
        None,
        None,
        None,
        None,
        "yuv420p",
        None,
        None,
        None,
        None,
        None,
    )


def test_the_dither_and_its_palette() -> None:
    fx = Effects(parse_specs(["dither:8"]), Frame.resized(320, 180, video()), Labels())
    assert dithered(fx.requests) == "8"
    assert dithered(parse_specs(["dither"])) == "16"
    assert dithered(()) is None
    before = before_dither(fx, Open(("0:v:0",)))
    made = palette_graph(before, "8", Labels(), clear=False, whole=False).render()
    assert made == "[0:v:0]null,palettegen=max_colors=8:stats_mode=full:reserve_transparent=0[p]"
    with pytest.raises(ValueError, match=r"^a dither needs its palette's stream$"):
        _ = chain(fx, Open(("0:v:0",)), restore=False)


def test_a_format_to_give_back_must_be_known() -> None:
    unknown = replace(video(), pix_fmt=None)
    fx = Effects(parse_specs(["invert"]), Frame.resized(320, 180, unknown), Labels())
    said = "an unknown pixel format to give back: check_restorable refuses it first"
    with pytest.raises(ValueError, match=f"^{re.escape(said)}$"):
        _ = chain(fx, Open(("0:v:0",)), restore=True)


def test_the_camcorder_needs_its_script_written() -> None:
    fx = Effects(parse_specs(["camcorder"]), Frame.resized(320, 180, video()), Labels())
    with pytest.raises(ValueError, match="the camcorder's script must be written first"):
        _ = chain(fx, Open(("0:v:0",)), restore=False)


def test_the_subtitles_are_not_moshed() -> None:
    # bash's mosh_prepare: the picture's and the lens's effects only; the text is drawn after
    fx = Effects(
        (),
        Frame.resized(320, 180, video()),
        Labels(),
        subtitles=Filter("ass", (("filename", "s.ass"),)),
    )
    assert before_dither(fx, Open(("0:v:0",)), STAGE_A).close().render() == "[0:v:0]null"
    assert "ass=filename=s.ass" in before_dither(fx, Open(("0:v:0",)), STAGE_B).close().render()
    assert "ass=filename=s.ass" in before_dither(fx, Open(("0:v:0",))).close().render()
