"""An AVIF's or a HEIC's primary picture, as its ``meta`` box names it: what ffprobe leaves unsaid.

ffmpeg makes a stream of every coded item (libavformat/mov.c, 9.0.2) and tells neither which holds
another's alpha, nor whether the colours come multiplied by it; a crop or a turn it applies to each
stream alone, a grid's tiles too, where the whole is turned (``avifenc --irot --grid`` marks both).

The boxes: ISO/IEC 14496-12, 8.11 (``pitm``, ``iinf``, ``iref``, ``iprp``); ISO/IEC 23008-12, 6.5
(``ispe``, ``auxC``, ``irot``, ``imir``); MIAF, ISO/IEC 23000-22, 7.3.6.7, the order of the three
that change the picture: ``clap``, ``irot``, ``imir``.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import BinaryIO, Final

_HEADER: Final = 8  # a box's: its size, its type
_LONG: Final = 16  # with a 64-bit size
# an alpha's names: MIAF's, HEVC's, H.264's (as libheif takes them, context.cc)
_ALPHA: Final = frozenset(
    {
        b"urn:mpeg:mpegB:cicp:systems:auxiliary:alpha",
        b"urn:mpeg:hevc:2015:auxid:1",
        b"urn:mpeg:avc:2015:auxid:1",
    }
)


@dataclass(frozen=True, slots=True)
class Crop:
    """The part shown: its size, and its place (``clap``)."""

    width: int
    height: int
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class Turn:
    """Quarter turns, anticlockwise (``irot``)."""

    quarters: int


@dataclass(frozen=True, slots=True)
class Mirror:
    """Left and right changed over, or, ``rows``, top and bottom (``imir``)."""

    rows: bool


type Change = Crop | Turn | Mirror


@dataclass(frozen=True, slots=True)
class Primary:
    """The picture the file is of."""

    item: int
    kind: str  # its item's type: a codec's, or "grid", "iovl": made of others
    changes: tuple[Change, ...]  # in order
    alphas: dict[int, int]  # each item's alpha, an item too
    multiplied: frozenset[int]  # the items whose colours come multiplied by their alpha


def primary(path: str) -> Primary | None:
    """``path``'s primary picture; None where its boxes name none, or cannot be read."""
    try:
        with Path(path).open("rb") as file:
            meta = _meta(file)
        return None if meta is None else _items(meta).primary()
    except OSError, ValueError, IndexError:
        return None


@dataclass(slots=True)
class _Items:
    """What the boxes say of the items, by their numbers."""

    main: int | None = None
    kinds: dict[int, str] = field(default_factory=dict[int, str])
    links: list[tuple[bytes, int, tuple[int, ...]]] = field(
        default_factory=list[tuple[bytes, int, tuple[int, ...]]]
    )
    properties: list[tuple[bytes, bytes]] = field(default_factory=list[tuple[bytes, bytes]])
    held: dict[int, tuple[int, ...]] = field(default_factory=dict[int, tuple[int, ...]])

    def primary(self) -> Primary | None:
        """The picture ``pitm`` names."""
        if self.main is None or self.main not in self.kinds:
            return None
        alphas = {
            master: item
            for kind, item, masters in self.links
            if kind == b"auxl" and self._is_alpha(item)
            for master in masters
        }
        multiplied = frozenset(
            item for kind, item, to in self.links if kind == b"prem" and alphas.get(item) in to
        )
        changes = tuple(_changes(self._of(self.main)))
        return Primary(self.main, self.kinds[self.main], changes, alphas, multiplied)

    def _of(self, item: int) -> list[tuple[bytes, bytes]]:
        """An item's properties; their numbers count from 1, a 0 for none."""
        last = len(self.properties)
        return [self.properties[n - 1] for n in self.held.get(item, ()) if 0 < n <= last]

    def _is_alpha(self, item: int) -> bool:
        return any(
            kind == b"auxC" and body[4:].partition(b"\0")[0] in _ALPHA
            for kind, body in self._of(item)
        )


def _number(data: bytes, at: int, size: int, *, signed: bool = False) -> int:
    """The number in the ``size`` bytes of ``data`` from ``at``; refused where it is cut."""
    held = data[at : at + size]
    if len(held) < size:
        msg = f"a box cut at {len(data)} bytes"
        raise ValueError(msg)
    return int.from_bytes(held, "big", signed=signed)


def _meta(file: BinaryIO) -> bytes | None:
    """The file's ``meta`` box, past its version and flags; its media is never read."""
    while len(header := file.read(_HEADER)) == _HEADER:
        size, kind, head = _number(header, 0, 4), header[4:], _HEADER
        if size == 1:
            size, head = _number(file.read(8), 0, 8), _LONG
        if kind == b"meta":
            return file.read(size - head if size else -1)[4:]
        if size < head:  # to the file's end, or no box
            return None
        _ = file.seek(size - head, 1)
    return None


def _boxes(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """The boxes in ``data``: each its type and its bytes."""
    at = 0
    while at < len(data):
        size = _number(data, at, 4)
        if not _HEADER <= size <= len(data) - at:
            msg = f"a box's size: {size}"
            raise ValueError(msg)
        yield data[at + 4 : at + _HEADER], data[at + _HEADER : at + size]
        at += size


def _items(meta: bytes) -> _Items:
    """What ``meta`` says of its items."""
    items = _Items()
    for kind, body in _boxes(meta):
        match kind:
            case b"pitm":
                items.main = _number(body, 4, _wide(body))
            case b"iinf":
                items.kinds = _kinds(body)
            case b"iref":
                items.links = list(_links(body))
            case b"iprp":
                _properties(items, body)
            case _:
                pass
    return items


def _wide(body: bytes) -> int:
    """The bytes of an item's number, by the box's version: four past its first."""
    return 4 if body[0] else 2


def _kinds(body: bytes) -> dict[int, str]:
    """``iinf``: each item's type; an entry before version 2 has none."""
    found: dict[int, str] = {}
    for _, entry in _boxes(body[4 + _wide(body) :]):
        if entry[0] in {2, 3}:
            size = 4 if entry[0] == 3 else 2  # noqa: PLR2004 -- infe's version, its number's size
            at = 4 + size + 2  # past its number and its protection's
            found[_number(entry, 4, size)] = entry[at : at + 4].decode("latin-1")
    return found


def _links(body: bytes) -> Iterator[tuple[bytes, int, tuple[int, ...]]]:
    """``iref``: each link's kind, the item it is from, those it is to."""
    size = _wide(body)
    for kind, link in _boxes(body[4:]):
        first = size + 2  # past its item's number, and how many there are
        to = (_number(link, first + n * size, size) for n in range(_number(link, size, 2)))
        yield kind, _number(link, 0, size), tuple(to)


def _properties(items: _Items, body: bytes) -> None:
    """``iprp``: the properties, and the numbers of each item's."""
    for kind, inner in _boxes(body):
        if kind == b"ipco":
            items.properties = list(_boxes(inner))
        elif kind == b"ipma":
            items.held |= _held(inner)


def _held(body: bytes) -> dict[int, tuple[int, ...]]:
    """``ipma``: each item's properties, by number; the top bit says only whether it is needed."""
    size, wide = 2 if body[3] & 1 else 1, _wide(body)
    mask = 0x7FFF if size > 1 else 0x7F
    at = 8
    found: dict[int, tuple[int, ...]] = {}
    for _ in range(_number(body, 4, 4)):
        first = at + wide + 1
        after = first + _number(body, at + wide, 1) * size
        numbers = (_number(body, place, size) & mask for place in range(first, after, size))
        found[_number(body, at, wide)] = tuple(numbers)
        at = after
    return found


def _changes(properties: list[tuple[bytes, bytes]]) -> Iterator[Change]:
    """What the item's properties do to its picture; one that does nothing left out."""
    size: tuple[int, int] = (0, 0)
    for kind, body in properties:  # its size before what changes it: MIAF's order
        if kind == b"ispe":
            size = (_number(body, 4, 4), _number(body, 8, 4))
        elif kind == b"clap" and (crop := _crop(size, body)) is not None:
            yield crop
        elif kind == b"irot" and body[0] & 3:
            yield Turn(body[0] & 3)
        elif kind == b"imir":
            yield Mirror(rows=not body[0] & 1)


def _crop(size: tuple[int, int], body: bytes) -> Crop | None:
    """``clap``'s part of a picture of ``size``, as ffmpeg takes it; None of the whole, or outside.

    Its size, then its centre's distance from the picture's, each a fraction.
    """
    w, wd, h, hd, x, xd, y, yd = (
        _number(body, 4 * n, 4, signed=n in {4, 6})
        for n in range(8)  # the distances: either way
    )
    if 0 in {wd, hd, xd, yd}:
        return None
    (left, width) = _span(size[0], Fraction(w, wd), Fraction(x, xd))
    (top, height) = _span(size[1], Fraction(h, hd), Fraction(y, yd))
    inside = left >= 0 and top >= 0 and left + width <= size[0] and top + height <= size[1]
    if not inside or width < 1 or height < 1 or (width, height) == size:
        return None
    return Crop(width, height, left, top)


def _span(whole: int, length: Fraction, off: Fraction) -> tuple[int, int]:
    """Where ``length``, ``off`` the middle of ``whole``, begins, and its whole pixels."""
    first = Fraction(whole - 1, 2) + off - (length - 1) / 2
    after = whole - 1 - (first + length - 1)
    if first < 0 or after < 0:
        return -1, 0
    return int(first), whole - int(first) - int(after)
