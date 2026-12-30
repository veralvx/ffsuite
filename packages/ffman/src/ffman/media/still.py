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


@dataclass(frozen=True, slots=True)
class Still:
    """A picture to be put together: its colours, its alpha, then what is done to both."""

    colour: Layer
    alpha: Layer | None
    multiplied: bool  # the colours, by the alpha
    changes: tuple[Change, ...]
    profiled: bool = False  # its first stream has an ICC profile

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
        if self.alpha is None:
            return self.colour.pix_fmt
        if held is None:
            return _DEEPEST
        planes, bits = held[1].replace("yuvj", "yuv"), held[2] or ""
        if planes in {"gray", "gbrp"}:
            return "gbrap" + (bits and f"{bits}le")
        planes = "yuv444p" if self.multiplied else planes
        bits = "16" if planes == "yuv420p" and bits == "12" else bits
        return planes.replace("yuv", "yuva") + (bits and f"{bits}le")


@dataclass(frozen=True, slots=True)
class Found:
    """What a file's picture is: to be put together, or a stream's own; what is told of it."""

    still: Still | None
    notes: tuple[str, ...] = ()


def pictured(primary: Primary, layers: Mapping[int, Layer], first: int) -> Found:
    """The picture ``primary`` names among ``layers``, by item; ``first``, the first's stream."""
    colour = layers.get(primary.item)
    if colour is None or primary.kind == "iovl":
        return Found(None, (f"a picture made of others ({primary.kind}): its first alone read",))
    alpha, notes = _alpha(primary, colour, layers)
    items = {primary.item, *(tile.item for tile in colour.tiles)}
    still = Still(colour, alpha, bool(items & primary.multiplied), primary.changes)
    cropped = any(isinstance(change, Crop) for change in primary.changes)
    plain = colour.whole and len(colour.tiles) == 1 and colour.tiles[0].stream == first
    return Found(None if plain and alpha is None and not cropped else still, notes)


def _alpha(
    primary: Primary, colour: Layer, layers: Mapping[int, Layer]
) -> tuple[Layer | None, tuple[str, ...]]:
    """The whole's alpha, else its tiles' own (``heif-enc --cut-tiles``) laid as they are."""
    whole = layers.get(primary.alphas.get(primary.item, -1))
    if whole is not None:
        return whole, ()
    own = [layers.get(primary.alphas.get(tile.item, -1)) for tile in colour.tiles]
    held = [layer for layer in own if layer is not None]
    if not held:
        return None, ()
    if len(held) < len(own):
        return None, ("transparency in some of its tiles alone: left out",)
    tiles = tuple(
        replace(tile, stream=layer.tiles[0].stream)
        for tile, layer in zip(colour.tiles, held, strict=True)
    )
    return replace(colour, tiles=tiles, pix_fmt=held[0].pix_fmt), ()
