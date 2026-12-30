"""ffprobe's JSON, as the bash ffman read it: the fields it used, typed.

Stage A reads exactly what bash's ``pq`` read (``jq -r "QUERY // empty"``): a
field absent or null is None, and so is empty text (every use tested it with
``[[ -z ]]``/``-n``); strings stay text and integers integers, the numbers below
typed. The streams bash meant (its VSEL and ASEL): the first video that is not
an attached picture (cover art), and the first audio. The rotation: the display
matrix's -- always an integer, as ffprobe writes it (``print_int``,
fftools/ffprobe.c, n8.1.2) -- else the legacy ``rotate`` tag; text, as bash
read it, for geometry to interpret.

Numbers are typed here, once, in the forms ffprobe prints (fftools/textformat/
avtextformat.c, n8.1.2): a ratio is ``%d/%d`` or ``%d:%d`` -- a ``Rational``,
exact and unreduced, ``0/0`` (unknown) kept, since its users tell those apart;
a duration is ``%f`` -- a ``Fraction``; the sample rate an integer. JSON never
holds "N/A": an optional field is left out (the JSON writer does not declare
AV_TEXTFORMAT_FLAG_SUPPORTS_OPTIONAL_FIELDS), so absent is None.
"""

import json
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Final, Literal, Protocol, Self, cast

from ffmeta import Chapter, Tag

from ffman.errors import refuse
from ffman.media.heif import Primary, primary
from ffman.media.paths import file_url
from ffman.media.still import Layer, Still, Tile, pictured
from ffman.values import round_half_up

_SECONDS: Final = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")  # %f, or any decimal (as awk read them)
_COUNT: Final = re.compile(r"0|[1-9][0-9]*")  # %d, unsigned: no leading zero
_NAMED: Final = frozenset(
    {"language", "title", "encoder", "duration"}
)  # a track's tags read apart, or its tool's
_MEASURED: Final = re.compile(  # of the stream as it was coded: a render's is another
    # its tool, its length, how it is turned; mkvmerge's statistics (BPS-eng, an old one's)
    r"encoder|duration|rotate|(?:BPS|NUMBER_OF_FRAMES|NUMBER_OF_BYTES|_STATISTICS_.*)(?:-\w+)?",
    re.IGNORECASE,
)
UNSAID: Final = frozenset({"unknown", "reserved"})  # ffprobe's names for no tag of a colour
_ASKED: Final = ("interlaced_frame", "top_field_first", "color_transfer", "color_primaries")
# the major brands of an image in a video's codec: AV1's (AVIF 1.2, 6.2 and 6.3), HEIF's own,
# HEVC's and H.264's (libheif's heif_brands.h)
_HEIF: Final = frozenset(
    {
        *("avif", "avis", "mif1", "mif2", "mif3", "msf1", "avci", "avcs"),
        *("heic", "heix", "heim", "heis", "hevc", "hevx", "hevm", "hevs"),
    }
)
_ICC: Final = "ICC Profile"  # ffprobe's name for it (libavcodec/packet.c)
_EXIF: Final = "EXIF metadata"
_ORIENTED: Final = frozenset({"mjpeg", "png", "tiff", "webp"})  # the decoders that read an EXIF
# the decoders that mark a frame's fields, their stream saying none (AV_FRAME_FLAG_INTERLACED in
# libavcodec, 9.0.2): not PNG, whose mark is of its own passes
_FRAMED: Final = frozenset(
    {
        *("cfhd", "dnxhd", "dvvideo", "ffv1", "mjpeg", "mpeg4"),
        *("prores", "utvideo", "v210", "vc1", "wmv3"),
    }
)
_STATISTIC: Final = re.compile(r"[0-9]+:[0-9]{2}:[0-9]{2}\.[0-9]{9}")  # matroskaenc.c's, a track's
_INTEGER: Final = re.compile(r"0|-?[1-9][0-9]*")  # %d: no leading zero, no "-0"


@dataclass(frozen=True, slots=True)
class Rational:
    """A ratio as ffprobe printed it: two integers, as they were (``0/0`` is unknown)."""

    num: int
    den: int

    @classmethod
    def parse(cls, text: str | None, sep: Literal["/", ":"] = "/") -> Self | None:
        """``%d{sep}%d`` as ffprobe prints a ratio (avtext_print_rational); else None."""
        num, found, den = (text or "").partition(sep)
        if not found or not (_INTEGER.fullmatch(num) and _INTEGER.fullmatch(den)):
            return None
        return cls(int(num), int(den))

    def text(self) -> str:
        """``num/den``, as ffprobe printed a rate or a time base."""
        return f"{self.num}/{self.den}"


_UNSET: Final = Rational(0, 0)  # ffprobe's unknown rate


class Capturing(Protocol):
    """What reading needs of a runner: run a read-only tool, its output captured."""

    def capture(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """Run ``argv``; its status and output."""
        ...


@dataclass(frozen=True, slots=True)
class Video:
    """The picture stream's fields bash read."""

    codec: str | None
    width: int | None
    height: int | None
    rotation: str | None
    sar: Rational | None
    time_base: Rational | None
    duration: Fraction | None
    avg_frame_rate: Rational | None
    r_frame_rate: Rational | None
    pix_fmt: str | None
    field_order: str | None
    color_primaries: str | None
    color_transfer: str | None
    color_range: str | None
    color_space: str | None
    tags: tuple[tuple[str, str], ...] = ()  # its own: none that measures it as coded
    marks: tuple[str, ...] = ()  # its dispositions set
    heif: bool = False  # an AVIF's or a HEIC's: an image, in a video's codec
    still: Still | None = None  # and one put together: of tiles, an alpha, or a part shown
    notes: tuple[str, ...] = ()  # what of it is not read

    @property
    def pixels(self) -> str:
        """Its pixel format's name, empty where unknown."""
        return self.pix_fmt or ""

    def frame_rate(self) -> Rational | None:
        """The rate its frames come at: the average, else (ffprobe's 0/0) the base rate.

        As bash's convert chose it.
        """
        average = self.avg_frame_rate
        return average if average is not None and average != _UNSET else self.r_frame_rate

    def base_rate(self) -> Fraction | None:
        """Frames a second at its shortest frame's (``r_frame_rate``); None if unknown."""
        rate = self.r_frame_rate
        if rate is None or rate.num <= 0 or rate.den <= 0:
            return None
        return Fraction(rate.num, rate.den)

    def frame_time(self) -> Fraction | None:
        """A frame's duration in seconds, at ``frame_rate``; None if unknown.

        Where the rate varies, the average frame's.
        """
        rate = self.frame_rate()
        if rate is None or rate.num <= 0 or rate.den <= 0:
            return None
        return Fraction(rate.den, rate.num)


@dataclass(frozen=True, slots=True)
class Audio:
    """The audio stream's fields bash read."""

    codec: str | None
    profile: str | None
    channels: int | None
    sample_rate: int | None
    index: int | None = None  # among the file's streams


@dataclass(frozen=True, slots=True)
class Subtitle:
    """A subtitle stream: its codec, and what names it to a reader."""

    codec: str | None
    language: str | None
    title: str | None
    marks: tuple[str, ...] = ()  # its dispositions set: default, forced
    others: tuple[tuple[str, str], ...] = ()  # its other tags


@dataclass(frozen=True, slots=True)
class Attachment:
    """An attachment stream: the file it was, by name (a metadata file is told by it)."""

    filename: str | None


@dataclass(frozen=True, slots=True)
class Cover:
    """A picture marked attached_pic: its index among the video streams (``0:v:N``), codec, size."""

    index: int
    codec: str | None
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True, slots=True)
class Data:
    """A data stream: no picture, sound, text or file -- a timecode, a camera's telemetry."""

    codec: str | None
    tag: str | None  # its container's code: "tmcd", an MP4's timecode; "text", its chapters


@dataclass(frozen=True, slots=True)
class Media:
    """A probed file: its picture (None without one), its other streams, its length, its tags."""

    video: Video | None
    sounds: tuple[Audio, ...]  # each audio stream, in order
    subtitles: tuple[Subtitle, ...]  # each subtitle stream, in order
    attachments: tuple[Attachment, ...]  # each attachment stream, in order
    duration: Fraction | None
    creation_time: str | None
    tags: tuple[tuple[str, str], ...] = ()  # the file's, as ffprobe reads them, in order
    commented: bool = False  # Vorbis comments: ffmpeg reads their DESCRIPTION as comment
    tags_on_stream: bool = False  # an Ogg's: ffmpeg reads its comments as a stream's tags
    covers: tuple[Cover, ...] = ()  # pictures marked attached_pic (a Matroska cover.* too)
    others: tuple[Video, ...] = ()  # the pictures after the first
    chapters: tuple[Chapter, ...] = ()  # from the file's first moment, as ffmpeg copies them
    data: tuple[Data, ...] = ()  # each data stream, in order

    @property
    def pictures(self) -> tuple[Video, ...]:
        """The video streams not covers (``0:V``): a cover's place in an output comes after."""
        return () if self.video is None else (self.video, *self.others)

    @property
    def audio(self) -> Audio | None:
        """The first audio stream."""
        return next(iter(self.sounds), None)


type _Json = dict[str, object]


def parse(text: str, primary: Primary | None = None) -> Media:
    """Media from ffprobe's JSON: its streams, their groups, its format, its chapters.

    ``primary``: an AVIF's or a HEIC's picture, as its boxes name it (``heif.py``).
    """
    root = _object(cast("object", json.loads(text)))
    streams = [_object(s) for s in _list(root.get("streams"))]
    sounds = tuple(_audio(s) for s in streams if _kind(s) == "audio")
    videos = [s for s in streams if _kind(s) == "video"]
    shape = _object(root.get("format"))
    ogg = shape.get("format_name") == "ogg"
    begins = _seconds(shape.get("start_time")) or Fraction(0)
    heif = _object(shape.get("tags")).get("major_brand") in _HEIF
    pictures = [replace(_video(s), heif=heif) for s in videos if _attached_pic(s) == 0]
    if primary is not None and pictures:
        coded = [s for s in videos if _attached_pic(s) == 0]
        video = _still(primary, coded, _list(root.get("stream_groups")), pictures[0])
        used = {_index(coded[0])} if video.still is None else video.still.streams
        rest = [p for p, s in zip(pictures, coded, strict=True) if _index(s) not in used]
        pictures = [video, *rest]
    tags = _comments(streams) if ogg else _object(shape.get("tags"))
    return Media(
        video=pictures[0] if pictures else None,
        sounds=sounds,
        subtitles=tuple(_subtitle(s) for s in streams if _kind(s) == "subtitle"),
        attachments=tuple(_attachment(s) for s in streams if _kind(s) == "attachment"),
        duration=_seconds(shape.get("duration")),
        creation_time=_text(tags.get("creation_time")),
        tags=_pairs(tags),
        commented=ogg or shape.get("format_name") == "flac",
        tags_on_stream=ogg,
        covers=tuple(_cover(i, s) for i, s in enumerate(videos) if _attached_pic(s) != 0),
        others=tuple(pictures[1:]),
        chapters=_chapters(root, begins),
        data=tuple(
            Data(_text(s.get("codec_name")), _text(s.get("codec_tag_string")))
            for s in streams
            if _kind(s) == "data"
        ),
    )


def _still(primary: Primary, streams: list[_Json], groups: list[object], others: Video) -> Video:
    """The picture ``primary`` names, by its first stream; ``others``, the first stream's own."""
    layers = _layers(streams)
    coded = {layer.tiles[0].stream: layer for layer in layers.values()}
    grids = [
        (_hexed(group), _list(group.get("streams")), _object(grid))
        for group in map(_object, groups)
        for grid in _list(group.get("components"))
    ]
    for item, members, grid in grids:
        if (laid := _grid(grid, [_index(_object(s)) for s in members], coded)) is not None:
            layers[item] = _levelled(laid, item, primary)
    found = pictured(primary, layers, _index(streams[0]))
    if (still := found.still) is None:
        return replace(others, notes=found.notes)
    held = next(s for s in streams if _index(s) == still.colour.tiles[0].stream)
    video, still, notes = _coloured(_video(held), still, primary, _sided(held))
    if any(item == primary.item and _EXIF in _sided(grid) for item, _, grid in grids):
        notes = (*notes, "the EXIF of a picture of tiles: left out")
    width, height = still.size
    return replace(
        video,
        width=width,
        height=height,
        rotation=None,
        pix_fmt=still.pix_fmt,
        heif=True,
        still=still,
        notes=(*found.notes, *notes),
    )


def _layers(streams: list[_Json]) -> dict[int, Layer]:
    """Each stream's picture, by its item.

    ffmpeg gives a stream, or a grid's group, its item's number for an id (``heif_add_stream``,
    ``mov_parse_tiles``, libavformat/mov.c, n9.0.2). A sequence's tracks, whose numbers are their
    own, come after the items: the first of a number is the item.
    """
    layers: dict[int, Layer] = {}
    for stream in streams:
        tile = Tile(_index(stream), _hexed(stream))
        size = (_int(stream.get("width")) or 0, _int(stream.get("height")) or 0)
        limited = stream.get("color_range") == "tv"
        own = Layer((tile,), *size, _text(stream.get("pix_fmt")) or "", limited=limited)
        _ = layers.setdefault(tile.item, own)
    return layers


def _grid(grid: _Json, members: list[int], coded: dict[int, Layer]) -> Layer | None:
    """A grid's tiles, each a stream in its place, named by its place among the group's own."""
    made: list[Tile] = []
    for part in map(_object, _list(grid.get("subcomponents"))):
        at = _int(part.get("stream_index"))
        own = coded.get(members[at]) if at is not None and 0 <= at < len(members) else None
        if own is None:
            return None
        x, y = (_int(part.get(f"tile_{way}_offset")) or 0 for way in ("horizontal", "vertical"))
        made.append(replace(own.tiles[0], x=x, y=y))
    if not made:
        return None
    width, height = (_int(grid.get(name)) or 0 for name in ("width", "height"))
    whole = (width, height) == (_int(grid.get("coded_width")), _int(grid.get("coded_height")))
    first = coded[made[0].stream]
    return replace(first, tiles=tuple(made), width=width, height=height, whole=whole)


def _levelled(layer: Layer, item: int, primary: Primary) -> Layer:
    """A grid in the range the file names for it, if it does: its tiles' else."""
    if item != primary.item or primary.colours is None:
        return layer
    return replace(layer, limited=primary.colours.levels == "tv")


def _sided(held: _Json) -> set[object]:
    """The kinds of side data a stream or a grid has."""
    return {_object(d).get("side_data_type") for d in _list(held.get("side_data_list"))}


def _coloured(
    video: Video, still: Still, primary: Primary, sided: set[object]
) -> tuple[Video, Still, tuple[str, ...]]:
    """``video``, its first stream's, in the picture's own colours; what of them is left out."""
    notes: tuple[str, ...] = ()
    if primary.kind == "grid":  # what the whole says of its colours, ffmpeg passes over
        if (says := primary.colours) is not None:
            video = replace(
                video,
                color_primaries=says.primaries,
                color_transfer=says.transfer,
                color_space=says.matrix,
                color_range=says.levels,
            )
            still = replace(still, named=True)
        if primary.profiled and _ICC not in sided:
            notes = ("an ICC profile its tiles have not: left out",)
    if still.colour.grey and still.colour.limited:
        video = replace(video, color_range="pc")  # it is made so
    if still.pix_fmt.startswith("gbrap"):
        video = replace(video, color_space="gbr", color_range="pc")
        if _ICC in sided and still.colour.grey:  # an RGB's now, which it is not of
            notes = ("a grey's ICC profile, under a transparency: left out",)
    return video, replace(still, described=not sided.isdisjoint({_ICC, _EXIF})), notes


def _index(stream: _Json) -> int:
    return _int(stream.get("index")) or 0


def _hexed(held: _Json) -> int:
    """A stream's or a group's id, as ffprobe writes it: ``0x1f``; -1 where it has none."""
    return int(_text(held.get("id")) or "-1", 0)


def _chapters(root: _Json, begins: Fraction) -> tuple[Chapter, ...]:
    """The chapters, exactly, counted from ``begins``, the file's start time.

    As ffmpeg copies them (``copy_chapters``, fftools/ffmpeg_mux_init.c, n9.0.2): the start time in
    the chapter's own time base, to the nearest; one begun before it, at 0; one over by it, none.
    """
    found: list[Chapter] = []
    for held in map(_object, _list(root.get("chapters"))):
        unit = _rational(held.get("time_base"), "/")
        start, end = _int(held.get("start")), _int(held.get("end"))
        if unit is None or unit.num <= 0 or unit.den <= 0 or start is None or end is None:
            continue
        second = Fraction(unit.den, unit.num)
        shift = round_half_up(begins * second)
        if end >= shift:
            first = max(start - shift, 0)
            tags = tuple(Tag(name, value) for name, value in _pairs(held.get("tags")))
            found.append(Chapter(first / second, max(end - shift, first) / second, tags))
    return tuple(found)


def _pairs(tags: object) -> tuple[tuple[str, str], ...]:
    """Tags in their order: each a name and its text."""
    return tuple((name, value) for name, value in _object(tags).items() if isinstance(value, str))


def _comments(streams: list[_Json]) -> _Json:
    """An Ogg's tags: its sound's comments, then its picture's, the first of a name (covers apart).

    Not Matroska's DURATION, which a remux leaves on a stream: no user's word, and soon false.
    """
    found: _Json = {}
    pictures = [s for s in streams if _kind(s) == "video" and _attached_pic(s) == 0]
    for stream in (*(s for s in streams if _kind(s) == "audio"), *pictures):
        for name, value in _object(stream.get("tags")).items():
            timed = name.upper() == "DURATION" and _STATISTIC.fullmatch(str(value))
            if not timed and name.lower() not in {held.lower() for held in found}:
                found[name] = value
    return found


def stream_tags(text: str) -> tuple[frozenset[tuple[str, str]], ...]:
    """Each stream's tags, their names lower-cased: ffprobe's ``stream_tags``, in the same JSON."""
    root = _object(cast("object", json.loads(text)))
    return tuple(
        frozenset((name.lower(), str(value)) for name, value in _object(tags).items())
        for tags in (_object(s).get("tags") for s in _list(root.get("streams")))
    )


def tag_names(text: str) -> frozenset[str] | None:
    """The format's tag names, lower-cased: ffprobe's ``-show_entries format_tags -of json``.

    None where the text is not that shape (unreadable, not tagless).
    """
    try:
        root = _dict(cast("object", json.loads(text)))
    except ValueError:  # no JSON
        return None
    found = _dict(root.get("format", {})) if root is not None else None
    tags = _dict(found.get("tags", {})) if found is not None else None
    return None if tags is None else frozenset(name.lower() for name in tags)


def read(path: str, runner: Capturing) -> Media:
    """Probe ``path`` (read-only: it runs under --dry-run too), with bash's refusals."""
    if not Path(path).is_file():
        refuse(f"no such file: {path}")
    shown = ("-show_streams", "-show_stream_groups", "-show_format", "-show_chapters")
    result = runner.capture(["ffprobe", "-v", "error", *shown, "-of", "json", "--", file_url(path)])
    if result.returncode != 0:
        refuse(f"ffprobe cannot read: {path}")
    try:
        media = _named(parse(result.stdout), result.stdout, path)
    except ValueError:  # not JSON: bash's jq read nothing from it
        refuse(f"ffprobe cannot read: {path}")
    video = media.video
    if video is None:
        return media
    turned = video.codec in _ORIENTED and video.rotation is None
    fielded = video.codec in _FRAMED and video.field_order in {None, "unknown"}
    untold = video.heif and video.color_transfer in {None, *UNSAID}
    if not (turned or fielded or untold):
        return media
    frame = _first_frame(path, runner, video)
    if turned:
        video = replace(video, rotation=_turn(frame))
    if fielded and _int(frame.get("interlaced_frame")) == 1:
        video = replace(video, field_order="tt" if frame.get("top_field_first") == 1 else "bb")
    if untold:  # ffmpeg's own AVIF of a PNG: its colr says unknown, its AV1 header sRGB
        said = {name: _text(frame.get(name)) for name in ("color_transfer", "color_primaries")}
        video = replace(video, **{name: value for name, value in said.items() if value})
    return replace(media, video=video)


def _named(media: Media, said: str, path: str) -> Media:
    """``media``, an AVIF's or a HEIC's picture as its boxes name it."""
    if media.video is None or not media.video.heif:
        return media
    if (named := primary(path)) is not None:
        return parse(said, named)
    notes = ("boxes that name no picture: its first alone read",) if media.others else ()
    return replace(media, video=replace(media.video, notes=notes))


def _first_frame(path: str, runner: Capturing, video: Video) -> _Json:
    """The picture's first frame: a photo's rotation, its EXIF orientation's; fields; colours."""
    stream = "V:0" if video.still is None else str(video.still.colour.tiles[0].stream)
    first = ("-select_streams", stream, "-read_intervals", "%+#1")
    shown = (
        *first,
        "-show_entries",
        "frame=" + ",".join(_ASKED) + ":frame_side_data=rotation",
        "-of",
        "json",
    )
    result = runner.capture(["ffprobe", "-v", "error", *shown, "--", file_url(path)])
    try:
        root = _object(cast("object", json.loads(result.stdout)))
    except ValueError:
        return {}
    frames = _list(root.get("frames"))
    return _object(frames[0]) if frames else {}


def _video(s: _Json) -> Video:
    return Video(
        codec=_text(s.get("codec_name")),
        width=_int(s.get("width")),
        height=_int(s.get("height")),
        rotation=_rotation(s),
        sar=_rational(s.get("sample_aspect_ratio"), ":"),
        time_base=_rational(s.get("time_base"), "/"),
        duration=_seconds(s.get("duration")),
        avg_frame_rate=_rational(s.get("avg_frame_rate"), "/"),
        r_frame_rate=_rational(s.get("r_frame_rate"), "/"),
        pix_fmt=_text(s.get("pix_fmt")),
        field_order=_text(s.get("field_order")),
        color_primaries=_text(s.get("color_primaries")),
        color_transfer=_text(s.get("color_transfer")),
        color_range=_text(s.get("color_range")),
        color_space=_text(s.get("color_space")),
        tags=tuple(tag for tag in _pairs(s.get("tags")) if not _MEASURED.fullmatch(tag[0])),
        marks=_marks(s),
    )


def _audio(s: _Json) -> Audio:
    return Audio(
        codec=_text(s.get("codec_name")),
        profile=_text(s.get("profile")),
        channels=_int(s.get("channels")),
        sample_rate=_count(s.get("sample_rate")),
        index=_int(s.get("index")),
    )


def _rotation(s: _Json) -> str | None:
    """bash: ``[.side_data_list[]? | .rotation | numbers][0] // .tags.rotate``."""
    return _turn(s) or _text(_object(s.get("tags")).get("rotate"))


def _turn(s: _Json) -> str | None:
    """A stream's or a frame's display matrix's rotation."""
    for entry in _list(s.get("side_data_list")):
        rotation = _object(entry).get("rotation")
        if _is_number(rotation):
            return _number_text(rotation)
    return None


def _subtitle(s: _Json) -> Subtitle:
    tags = _object(s.get("tags"))
    named = {name.lower(): value for name, value in tags.items()}  # a Matroska tag's in capitals
    return Subtitle(
        _text(s.get("codec_name")),
        _text(named.get("language")),
        _text(named.get("title")),
        _marks(s),
        tuple(
            (name, value)
            for name, value in tags.items()
            if isinstance(value, str) and name.lower() not in _NAMED
        ),
    )


def _marks(s: _Json) -> tuple[str, ...]:
    """A stream's dispositions set."""
    return tuple(name for name, value in _object(s.get("disposition")).items() if value == 1)


def _attachment(s: _Json) -> Attachment:
    tags = _object(s.get("tags"))
    return Attachment(_text(tags.get("filename")))


def _kind(s: _Json) -> object:
    return s.get("codec_type")


def _attached_pic(s: _Json) -> object:
    """bash: ``.disposition.attached_pic // 0``."""
    flag = _object(s.get("disposition")).get("attached_pic")
    return 0 if flag is None or flag is False else flag


def _dict(value: object) -> _Json | None:
    return cast("_Json", value) if isinstance(value, dict) else None


def _object(value: object) -> _Json:
    return _dict(value) or {}


def _list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def _text(value: object) -> str | None:
    """A string field as ``pq`` gave it; empty or not a string reads as None."""
    return value if isinstance(value, str) and value else None


def _rational(value: object, sep: Literal["/", ":"]) -> Rational | None:
    return Rational.parse(_text(value), sep)


def _seconds(value: object) -> Fraction | None:
    """A time as ffprobe prints it (``%f``), exactly; else None."""
    text = _text(value)
    return Fraction(text) if text is not None and _SECONDS.fullmatch(text) else None


def _count(value: object) -> int | None:
    """An unsigned integer printed as text (ffprobe's sample rate); else None."""
    text = _text(value)
    return int(text) if text is not None and _COUNT.fullmatch(text) else None


def _cover(index: int, s: _Json) -> Cover:
    return Cover(index, _text(s.get("codec_name")), _int(s.get("width")), _int(s.get("height")))


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _is_number(value: object) -> bool:
    """An int or a float, never a bool (jq's ``numbers``)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _number_text(value: object) -> str:
    """A JSON number as ``jq -r`` prints it; ffprobe's rotation is always an integer."""
    return str(value)
