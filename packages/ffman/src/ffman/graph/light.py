"""Light: the transfer curves undone and redone around a blur (lutrgb expressions, 16-bit).

Blurs average light, so they run on it (Poynton's Gamma FAQ: simulating a lens
needs linear light). The stream's transfer is undone, then redone: sRGB
(IEC 61966-2-1) for a stream so tagged, or an image untagged; else BT.1886,
the display's 2.4; PQ and HLG, theirs, by zscale. The bash ffman's light_luts, its
expressions raw -- ffman.graph escapes them.
"""

from typing import Final, Literal

from ffman.errors import refuse
from ffman.graph import Filter
from ffman.graph.source import packed
from ffman.media.probe import Video

type Transfer = Literal["srgb", "bt1886"]

_IMAGE_CODECS: Final = frozenset(
    {"png", "mjpeg", "webp", "gif", "bmp", "tiff", "jpeg2000", "jpegxl"}
)
_SRGB: Final = "iec61966-2-1"

# sRGB's piecewise curve on 16-bit values: linear below 0.04045 (2651/65535) encoded,
# 0.0031308 (205/65535) linear; the 2.4 power with its 0.055 offset above.
DECODE: Final[dict[Transfer, str]] = {
    "srgb": "if(lte(val,2651),val/12.92,pow((val/65535+0.055)/1.055,2.4)*65535)",
    "bt1886": "pow(val/65535,2.4)*65535",
}
ENCODE: Final[dict[Transfer, str]] = {
    "srgb": "if(lte(val,205),val*12.92,(1.055*pow(val/65535,1/2.4)-0.055)*65535)",
    "bt1886": "pow(val/65535,1/2.4)*65535",
}


# the HDR transfers, as ffprobe and zscale both name them: PQ, SMPTE ST 2084; HLG, ARIB STD-B67
HDR: Final = frozenset({"smpte2084", "arib-std-b67"})
_RGB16: Final = Filter("format", ("gbrp16le",))


def check_blur(flag: str, width: int, height: int) -> None:
    """Refused: a blur of one pixel -- gblur writes outside its memory there, and ffmpeg aborts.

    vf_gblur.c, n9.0.2.
    """
    if (width, height) == (1, 1):
        refuse(f"{flag}: a picture of one pixel has none beside it to blur with")


def transfer(video: Video) -> Transfer:
    """The curve to undo: sRGB when tagged so, or an image untagged; else BT.1886 (light_luts)."""
    tag = video.color_transfer
    untagged_image = video.codec in _IMAGE_CODECS and tag in (None, "unknown")
    return "srgb" if tag == _SRGB or untagged_image else "bt1886"


def to_light(video: Video) -> tuple[Filter, ...]:
    """The picture in RGB, its transfer undone: 16-bit, or a PQ's or HLG's in floats.

    Those reach 10,000 and 1,000 nits: in 16 bits their darks, where the eye is finest, would
    share few values. zimg's curves (zscale), redone by ``from_light``'s same ones.
    """
    if (hdr := video.color_transfer) in HDR:
        undone = Filter("zscale", (("transferin", hdr), ("transfer", "linear")))
        return (*packed(video), _RGB16, undone, Filter("format", ("gbrpf32le",)))
    return (*packed(video), _RGB16, _curves(DECODE[transfer(video)]))


def from_light(video: Video) -> tuple[Filter, ...]:
    """``to_light`` undone."""
    if (hdr := video.color_transfer) in HDR:
        return (Filter("zscale", (("transferin", "linear"), ("transfer", hdr))), _RGB16)
    return (_curves(ENCODE[transfer(video)]),)


def _curves(expression: str) -> Filter:
    """``expression`` applied to each RGB channel."""
    return Filter("lutrgb", (("r", expression), ("g", expression), ("b", expression)))
