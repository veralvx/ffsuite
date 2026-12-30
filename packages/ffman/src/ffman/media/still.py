"""An AVIF's or a HEIC's picture as the streams ffmpeg makes of it: its tiles, its alpha's.

What the boxes name (``heif.py``) found among ffprobe's streams and stream groups, whose ids are the
items' numbers. A picture of one stream that nothing is added to or cut from is no ``Still``: it is
read as any other.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Final

from ffman.media.heif import Change, Crop, Primary, Turn

# a coded picture's format (libdav1d.c, hevc_ps.c, n9.0.2): its planes, its depth
_CODED: Final = re.compile(r"(gray|gbrp|yuvj?4(?:20|22|44)p)(?:(10|12)le)?")
# the pictures made of others, but a grid (ISO/IEC 23008-12, 6.6.2; tmap: its amendment's gain map)
_MADE: Final = frozenset({"iden", "iovl", "tmap"})
_DEEPEST: Final = "gbrap16le"


@dataclass(frozen=True, slots=True)
class Tile:
    """A stream, and where in the picture it lies."""

    stream: int
    item: int
    x: int = 0
    y: int = 0


@dataclass(frozen=True, slots=True)
class Layer:
    """A picture of one tile or more: what is seen of them is its first ``width`` by ``height``."""

    tiles: tuple[Tile, ...]
    width: int
    height: int
    pix_fmt: str
    whole: bool = True  # nothing of its tiles lies outside
    limited: bool = False  # its codes run from 16 to 235 of 255, not from the first to the last

    @property
    def grey(self) -> bool:
        """Whether it is of one plane."""
        return self.pix_fmt.startswith("gray")


@dataclass(frozen=True, slots=True)
class Still:
    """A picture to be put together: its colours, its alpha, then what is done to both."""

    colour: Layer
    alpha: Layer | None
    multiplied: bool  # the colours, by the alpha
    changes: tuple[Change, ...]
    described: bool = False  # its first stream has an ICC profile, or an EXIF
    named: bool = False  # its colours are named by the file alone: its streams say others, or none

    @property
    def streams(self) -> frozenset[int]:
        """The streams it is made of."""
        layers = (self.colour, *(() if self.alpha is None else (self.alpha,)))
        return frozenset(tile.stream for layer in layers for tile in layer.tiles)

    @property
    def size(self) -> tuple[int, int]:
        """Its size once put together."""
        width, height = self.colour.width, self.colour.height
        for change in self.changes:
            if isinstance(change, Crop):
                width, height = change.width, change.height
            elif isinstance(change, Turn) and change.quarters % 2:
                width, height = height, width
        return width, height

    @property
    def pix_fmt(self) -> str:
        """Its format once put together: its colours' own, or that with an alpha.

        Four planes at the colours' depth. A grey's are RGB; colours to be divided by their alpha
        are one for a pixel; 12 bits of 4:2:0 are held in 16, for ffmpeg has no such format of 12.
        """
        held = _CODED.fullmatch(self.colour.pix_fmt)
        if self.alpha is None and not self.spread:
            return self.colour.pix_fmt
        if held is None:
            return _DEEPEST
        planes, bits = held[1].replace("yuvj", "yuv"), held[2] or ""
        planes = "yuv444p" if self.spread else planes
        if self.alpha is None:
            return planes + (bits and f"{bits}le")
        if planes in {"gray", "gbrp"}:
            return "gbrap" + (bits and f"{bits}le")
        planes = "yuv444p" if self.multiplied else planes
        bits = "16" if planes == "yuv420p" and bits == "12" else bits
        return planes.replace("yuv", "yuva") + (bits and f"{bits}le")

    @property
    def spread(self) -> bool:
        """Whether its halved colours are made one for a pixel before what is done to it.

        They would no longer lie under their pixels: cut from an odd place, or turned about an odd
        side. Nor does a 4:2:2 turned a quarter stay one.
        """
        held = _CODED.fullmatch(self.colour.pix_fmt)
        if held is None or not held[1].endswith(("420p", "422p")):
            return False
        width, height = self.colour.width, self.colour.height
        for change in self.changes:
            if isinstance(change, Crop):
                width, height = change.width, change.height
                if change.x % 2 or change.y % 2:
                    return True
            elif (
                width % 2
                or height % 2
                or (isinstance(change, Turn) and change.quarters % 2 and held[1].endswith("422p"))
            ):
                return True
        return False


@dataclass(frozen=True, slots=True)
class Found:
    """What a file's picture is: to be put together, or a stream's own; what is told of it."""

    still: Still | None
    notes: tuple[str, ...] = ()


def pictured(primary: Primary, layers: Mapping[int, Layer], first: int) -> Found:
    """The picture ``primary`` names among ``layers``, by item; ``first``, the first's stream."""
    colour = layers.get(primary.item)
    if primary.kind in _MADE or (colour is None and primary.kind == "grid"):
        return Found(None, (f"a picture made of others ({primary.kind}): its first alone read",))
    if colour is None:
        return Found(
            None, (f"a picture ffmpeg cannot read ({primary.kind}): another of its file's",)
        )
    alpha, notes = _alpha(primary, colour, layers)
    items = {primary.item, *(tile.item for tile in colour.tiles)}
    still = Still(colour, alpha, bool(items & primary.multiplied), primary.changes)
    cropped = any(isinstance(change, Crop) for change in primary.changes)
    levelled = colour.grey and colour.limited  # swscale would leave its codes, and call them full
    plain = (
        not levelled and colour.whole and len(colour.tiles) == 1 and colour.tiles[0].stream == first
    )
    return Found(None if plain and alpha is None and not cropped else still, notes)


def _alpha(
    primary: Primary, colour: Layer, layers: Mapping[int, Layer]
) -> tuple[Layer | None, tuple[str, ...]]:
    """The whole's alpha, else its tiles' own (``heif-enc --cut-tiles``) laid as they are."""
    clear = {of: layers[item] for of, item in primary.alphas.items() if item in layers}
    whole = clear.get(primary.item)
    if whole is not None:
        return whole, ()
    own = [clear.get(tile.item) for tile in colour.tiles]
    held = [layer for layer in own if layer is not None]
    if not held:
        return None, ()
    if len(held) < len(own):
        return None, ("transparency in some of its tiles alone: left out",)
    sizes = [(layer.width, layer.height) for layer in held]
    if sizes != [(layers[t.item].width, layers[t.item].height) for t in colour.tiles]:
        return None, ("transparency of another size than its tiles': left out",)
    tiles = tuple(
        replace(tile, stream=layer.tiles[0].stream)
        for tile, layer in zip(colour.tiles, held, strict=True)
    )
    return replace(colour, tiles=tiles, pix_fmt=held[0].pix_fmt), ()
