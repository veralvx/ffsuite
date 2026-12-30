"""An AVIF's or a HEIC's picture put together: its tiles, its alpha, its crop and its turns.

Each stream as it was coded: ffmpeg's own crop and turns are off (``UNTOUCHED``), for it gives them
to each tile too, where the file marks it. Its own whole of a grid (``0:g:0``) is so turned twice,
loses the ICC profile, and is none of one tile (istg_parse_tile_grid, fftools/ffmpeg_demux.c, 9.0.2;
measured).
"""

from typing import Final

from ffman.graph import Filter, Labels, Open
from ffman.graph.light import with_profile
from ffman.graph.source import (
    LEVEL,
    depth,
    joined,
    named,
    opaque_format,
    reserved,
    tagged,
    transparent,
)
from ffman.media.heif import Change, Crop, Turn
from ffman.media.probe import Video
from ffman.media.still import Layer, Still

UNTOUCHED: Final = ("-noautorotate", "-apply_cropping", "codec")  # before the input: "-i"
# the turn a stream names, which an image's encoder would write again
_UNTURNED: Final = Filter("sidedata", (("mode", "delete"), ("type", "DISPLAYMATRIX")))
_QUARTERS: Final = {
    1: (Filter("transpose", (("dir", "cclock"),)),),
    2: (Filter("hflip"), Filter("vflip")),
    3: (Filter("transpose", (("dir", "clock"),)),),
}
_STRAIGHT: Final = (  # the colours divided by the alpha they come multiplied by
    Filter("setparams", (("alpha_mode", "premultiplied"),)),
    Filter("unpremultiply", (("inplace", "1"),)),
)


def assembled(video: Video, still: Still, labels: Labels) -> Open:
    """``still``, the picture ``video`` tells of, its colours straight and its profile kept."""
    colour = _layer(still.colour, still.changes)
    if still.alpha is not None:
        graph = _under(still.alpha, colour, still, video, labels)
    elif len(still.colour.tiles) > 1:
        graph = colour.then(*named(video))  # xstack's frames say none
    else:
        return colour.then(*reserved(video))
    if still.profiled:
        graph = _profiled(graph, still, video, labels)
    return graph.then(*_STRAIGHT) if still.multiplied and transparent(video) else graph


def _layer(layer: Layer, changes: tuple[Change, ...]) -> Open:
    """A layer's tiles in their places, what lies outside cut, then the changes."""
    graph = Open(tuple(f"0:{tile.stream}" for tile in layer.tiles))
    if len(layer.tiles) > 1:
        places = "|".join(f"{tile.x}_{tile.y}" for tile in layer.tiles)
        inputs = str(len(layer.tiles))
        graph = graph.then(Filter("xstack", (("inputs", inputs), ("layout", places))))
    else:
        graph = graph.then(_UNTURNED)
    if not layer.whole:
        graph = graph.then(_cut(Crop(layer.width, layer.height, 0, 0)))
    return graph.then(*(one for change in changes for one in _changed(change)))


def _changed(change: Change) -> tuple[Filter, ...]:
    if isinstance(change, Crop):
        return (_cut(change),)
    if isinstance(change, Turn):
        return _QUARTERS[change.quarters]
    return (Filter("vflip" if change.rows else "hflip"),)


def _cut(crop: Crop) -> Filter:
    """``exact``: an odd place or size kept, where the colours are halved."""
    size = (("w", str(crop.width)), ("h", str(crop.height)))
    return Filter("crop", (*size, ("x", str(crop.x)), ("y", str(crop.y)), ("exact", "1")))


def _under(alpha: Layer, colour: Open, still: Still, video: Video, labels: Labels) -> Open:
    """The colours under the alpha, every sample as it was coded, in ``video``'s format."""
    drawn, seen = labels.new("hc"), labels.new("ha")
    grey = still.colour.pix_fmt.startswith("gray")
    plain = f"gray{_suffix(video)}" if grey else opaque_format(video)
    # a grey's codes are RGB's once they run from the first to the last
    ready = (Filter("scale", (("out_range", "pc"),)),) if grey else ()
    chains = colour.then(*ready, Filter("format", (plain,)), LEVEL).end((drawn,))
    sized = (still.colour.width, still.colour.height)
    mask = _layer(alpha, ())
    if not alpha.pix_fmt.startswith("gray"):  # its luma, as it was coded
        mask = mask.then(Filter("extractplanes", ("y",)))
    if (alpha.width, alpha.height) != sized:
        mask = mask.then(Filter("scale", tuple(map(str, sized))))
    turned = (one for change in still.changes for one in _changed(change))
    mask = mask.then(LEVEL, *turned, Filter("format", (f"gray{_suffix(video)}",)), LEVEL)
    planes = ((0, 0),) * 3 if grey else ((0, 0), (0, 1), (0, 2))
    chains = (*chains, *mask.end((seen,)))
    return joined((drawn, seen), (*planes, (1, 0)), video.pixels, video, chains)


def _suffix(video: Video) -> str:
    """The depth of a plane of ``video``'s, as its format's name ends."""
    return f"{bits}le" if (bits := depth(video)) > 8 else ""  # noqa: PLR2004 -- a byte's


def _profiled(graph: Open, still: Still, video: Video, labels: Labels) -> Open:
    """The picture with its first stream's profile: xstack's frames hold none, nor mergeplanes'."""
    size = tuple(map(str, still.size))
    first = Open((f"0:{still.colour.tiles[0].stream}",)).then(
        _UNTURNED, Filter("scale", (*size, ("flags", "neighbor")))
    )
    return with_profile(graph, first, labels, video.pixels).then(*tagged(video))
