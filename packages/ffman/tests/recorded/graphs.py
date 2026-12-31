"""The effects' graphs, the resize's and the GIF's: a chain a line.

Every size an effect reads is met at its least, in between and past a rounding.
"""

from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from functools import partial
from typing import Final

from ffman.effects import parse_specs
from ffman.effects.dither import palette_graph
from ffman.effects.frame import Frame, Stamp
from ffman.effects.stages import STAGE_A, Effects, before_dither, chain
from ffman.graph import Filter, Graph, Labels, Open
from ffman.graph.gif import gif_tail
from ffman.graph.resize import BBlur, Picture, ResizeMode, head
from ffman.graph.sizes import Displayed, Target
from ffman.graph.source import transparent
from ffman.media.probe import Video

VIDEO: Final = Video(
    "h264", 320, 180, None, None, None, None, None, None, "yuv420p", None, None, None, None, None
)
PQ: Final = replace(VIDEO, pix_fmt="yuv420p10le", color_transfer="smpte2084")
HLG: Final = replace(PQ, color_transfer="arib-std-b67")
CLEAR: Final = replace(VIDEO, pix_fmt="yuva420p")
DEEP_CLEAR: Final = replace(VIDEO, pix_fmt="gbrap16le")
DEEP_GREY: Final = replace(VIDEO, pix_fmt="gray10le")
SMALL: Final = (320, 180)
TINY: Final = (40, 30)  # every auto size at its least
HD: Final = (1920, 1080)
TALL: Final = (720, 1280)
OFF: Final = Fraction(0)  # --bblur 0
SQUARE: Final = Displayed(320, 180, 320, 180, Fraction(1))
ANAMORPHIC: Final = Displayed(853, 480, 720, 480, Fraction(32, 27))
START: Final = Open(("0:v:0",))


def _effects(
    size: tuple[int, int],
    *specs: str,
    sar: Fraction | None = None,
    video: Video = VIDEO,
    restore: bool = False,
) -> Graph:
    """The effects over a frame: after a resize, or the source's own of pixels ``sar``."""
    clear = transparent(video)
    frame = Frame(*size, sar or Fraction(1), video, clear=clear, squared=sar is None)
    return chain(Effects(parse_specs(list(specs)), frame, Labels()), START, restore=restore).close(
        "v"
    )


def _dithered(size: tuple[int, int], *specs: str, video: Video) -> Graph:
    """The dither, its palette a second input, and ``specs`` over a transparent picture."""
    fx = Effects(parse_specs(["dither", *specs]), Frame.resized(*size, video, clear=True), Labels())
    return chain(fx, START, restore=False, palette="1:v").close("v")


def _all() -> Graph:
    """Every effect, its stages in order: the subtitles after the tape, the format given back."""
    stamp = Stamp("cam.ass", "fonts")
    frame = Frame(*SMALL, Fraction(1), VIDEO, stamp, squared=True)
    names = ("crt", "dither", "vhs", "camcorder", "halation", "chromatic-aberration")
    specs = parse_specs([*names, "invert", "pixelate", "blur"])
    fx = Effects(specs, frame, Labels(), Filter("ass", ("subs.ass",)))
    return chain(fx, START, restore=True, palette="1:v").close("v")


def _moshed_grey() -> Graph:
    """What is before a mosh, of a deep grey's own frames."""
    fx = Effects(parse_specs(["blur"]), Frame(*SMALL, Fraction(1), DEEP_GREY), Labels())
    return chain(fx, START, restore=False, stages=STAGE_A).close("v")


def _burned_grey() -> Graph:
    """Subtitles on a deep grey's own frames, then the display."""
    frame = Frame(*SMALL, Fraction(1), DEEP_GREY)
    fx = Effects(parse_specs(["crt"]), frame, Labels(), Filter("ass", ("subs.ass",)))
    return chain(fx, START, restore=True).close("v")


def _palette() -> Graph:
    """The dither's own pass: the picture as the dither sees it, its palette made."""
    fx = Effects(parse_specs(["dither"]), Frame.resized(*SMALL, VIDEO), Labels())
    return palette_graph(before_dither(fx, START), "16", fx.labels, clear=False, whole=False)


def _resized(
    mode: ResizeMode,
    bblur: BBlur = OFF,
    *,
    source: Displayed = SQUARE,
    moving: bool = True,
    measure: bool = False,
    size: tuple[int, int] = (240, 426),
    video: Video = VIDEO,
    clear: bool = False,
) -> Graph:
    picture = Picture(source, Target(*size, None), video, moving, clear)
    return head(mode, bblur, picture, Labels(), measure=measure)[0].close("v")


_GRAPHS: Final[dict[str, Callable[[], Graph]]] = {
    "blur": lambda: _effects(SMALL, "blur"),
    "blur-given": lambda: _effects(SMALL, "blur:2.5"),
    "blur-large": lambda: _effects(SMALL, "blur:400"),
    "blur-large-anamorphic": lambda: _effects(HD, "blur:1024", sar=Fraction(1, 2)),
    "blur-wider-than-the-frame": lambda: _effects(SMALL, "blur:200", sar=Fraction(1, 2)),
    "blur-clear": lambda: _effects(SMALL, "blur", video=DEEP_CLEAR),
    "blur-clear-inverted": lambda: _effects(SMALL, "blur", "invert", video=DEEP_CLEAR),
    "blur-anamorphic": lambda: _effects((720, 480), "blur", sar=Fraction(32, 27)),
    "blur-anamorphic-tall": lambda: _effects((480, 720), "blur", sar=Fraction(32, 27)),
    "pixelate": lambda: _effects(SMALL, "pixelate"),
    "pixelate-tiny": lambda: _effects(TINY, "pixelate"),
    "pixelate-hd": lambda: _effects(HD, "pixelate"),
    "pixelate-given": lambda: _effects(SMALL, "pixelate:9"),
    "pixelate-anamorphic": lambda: _effects((720, 480), "pixelate", sar=Fraction(32, 27)),
    "pixelate-anamorphic-tall": lambda: _effects((480, 720), "pixelate", sar=Fraction(32, 27)),
    # past pixelize's 1024 across, in two parts and three; wider than the frame; under a pixel
    "pixelate-wide": lambda: _effects((2100, 1080), "pixelate:1024", sar=Fraction(1, 2)),
    "pixelate-widest": lambda: _effects((3840, 2160), "pixelate:1000", sar=Fraction(1, 3)),
    "pixelate-wider-than-the-frame": lambda: _effects(SMALL, "pixelate:300", sar=Fraction(1, 2)),
    "pixelate-as-wide-as-the-frame": lambda: _effects(
        (3073, 1000), "pixelate:1000", sar=Fraction(1, 4)
    ),
    "pixelate-narrow": lambda: _effects(SMALL, "pixelate:2", sar=Fraction(5)),
    "pixelate-hdr": lambda: _effects(SMALL, "pixelate", video=PQ),
    "pixelate-deep-grey-16": lambda: _effects(
        SMALL, "pixelate", video=replace(VIDEO, pix_fmt="gray16le")
    ),
    "pixelate-deep-grey": lambda: _effects(SMALL, "pixelate", video=DEEP_GREY),
    "halation-deep-grey": lambda: _effects(SMALL, "halation", video=DEEP_GREY, restore=True),
    "crt-deep-grey": lambda: _effects(SMALL, "crt", video=DEEP_GREY, restore=True),
    "crt-deep-grey-burned": _burned_grey,
    "blur-deep-grey-moshed": _moshed_grey,
    "invert-deep-grey-hdr": lambda: _effects(
        SMALL, "invert", video=replace(DEEP_GREY, color_transfer="smpte2084"), restore=True
    ),
    "invert-deep-grey": lambda: _effects(SMALL, "invert", video=DEEP_GREY, restore=True),
    "pixelate-clear": lambda: _effects(SMALL, "pixelate", video=CLEAR),
    "pixelate-clear-blurred-inverted": lambda: _effects(
        SMALL, "invert", "pixelate", "blur", video=DEEP_CLEAR
    ),
    "invert": lambda: _effects(SMALL, "invert"),
    "invert-hdr": lambda: _effects(SMALL, "invert", video=PQ, restore=True),
    "invert-hdr-of-8-bits": lambda: _effects(
        SMALL, "invert", video=replace(PQ, pix_fmt="yuv420p"), restore=True
    ),
    "invert-hlg": lambda: _effects(SMALL, "invert", video=HLG, restore=True),
    "invert-in-rgb": lambda: _effects(SMALL, "invert", video=replace(VIDEO, pix_fmt="pal8")),
    "chromatic-aberration": lambda: _effects(SMALL, "chromatic-aberration"),
    "chromatic-aberration-tiny": lambda: _effects(TINY, "chromatic-aberration"),
    "chromatic-aberration-hd": lambda: _effects(HD, "chromatic-aberration"),
    "chromatic-aberration-given": lambda: _effects(TALL, "chromatic-aberration:5"),
    "chromatic-aberration-anamorphic": lambda: _effects(
        (720, 480), "chromatic-aberration", sar=Fraction(32, 27)
    ),
    # as it is; padded down alone; to the most a side is, and past it
    "chromatic-aberration-whole": lambda: _effects((1280, 640), "chromatic-aberration:4"),
    "chromatic-aberration-4k": lambda: _effects((3840, 2160), "chromatic-aberration:1"),
    "chromatic-aberration-8k": lambda: _effects((7680, 4320), "chromatic-aberration:1"),
    "chromatic-aberration-hdr": lambda: _effects(SMALL, "chromatic-aberration", video=PQ),
    "chromatic-aberration-image": lambda: _effects(
        SMALL, "chromatic-aberration", video=replace(VIDEO, codec="png", pix_fmt="rgb24")
    ),
    "chromatic-aberration-image-clear": lambda: _effects(
        SMALL, "chromatic-aberration", video=replace(CLEAR, codec="png", pix_fmt="rgba")
    ),
    # the inversion between two that draw the alpha, and after the last, once under it
    "chromatic-aberration-clear-between": lambda: _effects(
        SMALL, "chromatic-aberration", "invert", "pixelate", video=CLEAR
    ),
    "blur-clear-inverted-halated": lambda: _effects(
        SMALL, "blur", "invert", "halation", video=CLEAR
    ),
    "chromatic-aberration-clear": lambda: _effects(SMALL, "chromatic-aberration", video=CLEAR),
    "chromatic-aberration-clear-inverted": lambda: _effects(
        SMALL, "chromatic-aberration", "invert", video=CLEAR
    ),
    "chromatic-aberration-clear-blurred-inverted": lambda: _effects(
        SMALL, "chromatic-aberration", "invert", "blur", "halation", video=DEEP_CLEAR
    ),
    "chromatic-aberration-clear-palette": lambda: before_dither(
        Effects(
            parse_specs(["dither", "chromatic-aberration"]),
            Frame.resized(*SMALL, CLEAR, clear=True),
            Labels(),
        ),
        START,
    ).close("v"),
    "halation": lambda: _effects(SMALL, "halation"),
    "halation-tall": lambda: _effects(TALL, "halation"),
    "halation-anamorphic": lambda: _effects((720, 480), "halation", sar=Fraction(32, 27)),
    "halation-8k": lambda: _effects((7680, 4320), "halation"),
    "halation-image": lambda: _effects(
        SMALL, "halation", video=replace(VIDEO, codec="png", pix_fmt="rgb24")
    ),
    "halation-clear": lambda: _effects(SMALL, "halation", video=CLEAR),
    "halation-clear-image": lambda: _effects(
        SMALL, "halation", video=replace(CLEAR, codec="png", pix_fmt="rgba")
    ),
    # what follows the last that draws the alpha is drawn under it
    "pixelate-clear-inverted": lambda: _effects(SMALL, "pixelate", "invert", video=CLEAR),
    "halation-clear-taped": lambda: _effects(SMALL, "halation", "vhs", video=CLEAR),
    "halation-clear-inverted": lambda: _effects(SMALL, "halation", "invert", video=CLEAR),
    "halation-deep": lambda: _effects(SMALL, "halation", video=PQ),
    "vhs": lambda: _effects(SMALL, "vhs"),
    "vhs-tiny": lambda: _effects(TINY, "vhs"),
    "vhs-tall": lambda: _effects(TALL, "vhs"),
    "vhs-hd": lambda: _effects(HD, "vhs"),
    "vhs-4k": lambda: _effects((3840, 2160), "vhs"),
    # where the noise's strength turns on its rule's last digits: its kernel's radius, its rounding
    **{f"vhs-{h}": partial(_effects, (640, h), "vhs") for h in (38, 78, 364, 1169, 1226, 4312)},
    "crt": lambda: _effects(SMALL, "crt"),
    "crt-720": lambda: _effects((960, 720), "crt"),
    "crt-hd": lambda: _effects(HD, "crt"),
    "crt-of-as-many-rows": lambda: _effects((320, 240), "crt"),
    "crt-out-of-step": lambda: _effects((640, 481), "crt"),
    "crt-anamorphic": lambda: _effects((720, 480), "crt", sar=Fraction(32, 27)),
    "crt-hdr": lambda: _effects(HD, "crt", video=PQ),
    "crt-image": lambda: _effects(HD, "crt", video=replace(VIDEO, codec="png", pix_fmt="rgb24")),
    "crt-image-clear": lambda: _effects(
        HD, "crt", video=replace(CLEAR, codec="png", pix_fmt="rgba")
    ),
    "crt-image-small": lambda: _effects(
        SMALL, "crt", video=replace(VIDEO, codec="png", pix_fmt="rgb24")
    ),
    "crt-clear": lambda: _effects(HD, "crt", video=CLEAR),
    "crt-clear-small": lambda: _effects(SMALL, "crt", video=CLEAR),
    "crt-clear-dithered": lambda: _dithered((640, 480), "crt", video=CLEAR),
    "every-effect": _all,
    "dither-palette": _palette,
    "gif-once": lambda: gif_tail(START, "once", Labels()).close("v"),
    "gif-loop": lambda: gif_tail(START, "loop", Labels()).close("v"),
    "gif-reverse": lambda: gif_tail(START, "reverse", Labels()).close("v"),
    "bars-deep-grey": lambda: _resized("fit", Fraction(4), video=DEEP_GREY),
    "stretch": lambda: _resized("stretch"),
    "cover": lambda: _resized("cover"),
    "fit": lambda: _resized("fit"),
    "fit-still": lambda: _resized("fit", moving=False),
    "fit-anamorphic": lambda: _resized("fit", source=ANAMORPHIC),
    "fit-blurred": lambda: _resized("fit", "auto"),
    "fit-blurred-still": lambda: _resized("fit", Fraction(5, 2), moving=False),
    "fit-blurred-anamorphic": lambda: _resized("fit", "auto", source=ANAMORPHIC),
    # an HDR picture's light covers a tall target by its height, a wide one by its width
    "fit-blurred-hdr": lambda: _resized("fit", "auto", video=PQ),
    "fit-blurred-hdr-wide": lambda: _resized("fit", "auto", size=(430, 180), video=PQ),
    "fit-blurred-clear": lambda: _resized("fit", "auto", video=DEEP_CLEAR, clear=True),
    "fit-blurred-deep-clear": lambda: _resized("fit", "auto", video=DEEP_CLEAR),
    # laid where overlay would be wrong: over an alpha, or of a depth it does not hold
    "fit-blurred-clear-halved": lambda: _resized("fit", "auto", video=CLEAR, clear=True),
    "fit-blurred-clear-shown": lambda: _resized("fit", "auto", video=CLEAR),
    "fit-blurred-clear-still": lambda: _resized(
        "fit", "auto", video=replace(CLEAR, codec="webp"), clear=True, moving=False
    ),
    "fit-blurred-palette": lambda: _resized(
        "fit", "auto", video=replace(VIDEO, pix_fmt="pal8"), clear=True
    ),
    "fit-blurred-deep": lambda: _resized("fit", "auto", video=replace(PQ, pix_fmt="yuv444p12le")),
    "fit-blurred-deep-rgb": lambda: _resized(
        "fit", "auto", video=replace(VIDEO, pix_fmt="gbrp10le")
    ),
    "fit-blurred-deep-rgb-16": lambda: _resized(
        "fit", "auto", video=replace(VIDEO, pix_fmt="gbrp16le")
    ),
    "fit-blurred-deep-grey-clear": lambda: _resized(
        "fit", "auto", video=replace(DEEP_GREY, pix_fmt="ya16be"), clear=True
    ),
    "fit-blurred-grey-clear": lambda: _resized(
        "fit", "auto", video=replace(VIDEO, pix_fmt="ya8"), clear=True
    ),
    "fit-blurred-clear-422": lambda: _resized(
        "fit", "auto", video=replace(CLEAR, pix_fmt="yuva422p"), clear=True
    ),
    "fit-blurred-deep-440": lambda: _resized(
        "fit", "auto", video=replace(PQ, pix_fmt="yuv440p12le")
    ),
    "fit-blurred-deep-semi": lambda: _resized("fit", "auto", video=replace(PQ, pix_fmt="p012le")),
    "fit-blurred-deep-grey": lambda: _resized("fit", "auto", video=DEEP_GREY),
    # and where it is right
    "fit-blurred-deep-halved": lambda: _resized(
        "fit", "auto", video=replace(PQ, pix_fmt="yuv422p12le")
    ),
    "fit-blurred-10-bits": lambda: _resized(
        "fit", "auto", video=replace(PQ, pix_fmt="yuv444p10le")
    ),
    "fit-blurred-10-bits-still": lambda: _resized("fit", "auto", video=PQ, moving=False),
    # a still's odd side, its colours halved
    "fit-still-odd-width": lambda: _resized("fit", moving=False, size=(159, 90)),
    "fit-still-odd-height": lambda: _resized("fit", moving=False, size=(160, 87)),
    "fit-still-odd-clear": lambda: _resized("fit", moving=False, size=(159, 87), video=CLEAR),
    "fit-blurred-still-odd": lambda: _resized("fit", "auto", moving=False, size=(159, 287)),
    "fit-blurred-clear-still-odd": lambda: _resized(
        "fit", "auto", video=CLEAR, clear=True, moving=False, size=(159, 287)
    ),
    "fit-odd": lambda: _resized("fit", size=(159, 87)),
    "fit-measured": lambda: _resized("fit", "auto", measure=True),
}


def _text(graph: Callable[[], Graph]) -> str:
    return "".join(f"{chained.render()}\n" for chained in graph().chains)


CASES: Final = {name: partial(_text, graph) for name, graph in _GRAPHS.items()}
