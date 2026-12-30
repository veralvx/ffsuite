"""HEIF files made without a tool: their boxes by hand (ISO/IEC 14496-12, 23008-12), no pytest.

ffmpeg writes no grid, no premultiplied alpha, no crop; its AV1 pictures are taken apart
(``coded``) and set in files that have them.
"""

import struct
from collections.abc import Sequence
from dataclasses import dataclass

ALPHA = b"urn:mpeg:mpegB:cicp:systems:auxiliary:alpha"
DEPTH = b"urn:mpeg:mpegB:cicp:systems:auxiliary:depth"


def box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", len(body) + 8, kind) + body


def full(kind: bytes, *parts: bytes, version: int = 0, flags: int = 0) -> bytes:
    return box(kind, bytes([version]), flags.to_bytes(3, "big"), *parts)


def sized(width: int, height: int) -> bytes:
    return full(b"ispe", struct.pack(">II", width, height))


def aux(urn: bytes = ALPHA) -> bytes:
    return full(b"auxC", urn, b"\0")


def irot(quarters: int) -> bytes:
    """Anticlockwise."""
    return box(b"irot", bytes([quarters]))


def imir(axis: int) -> bytes:
    """0: top and bottom changed over; 1: left and right."""
    return box(b"imir", bytes([axis]))


def clap(*numbers: int) -> bytes:
    """Width, height, then the centre's distance across and down: each a fraction."""
    return box(b"clap", struct.pack(">IIIIiIiI", *numbers))


def profile(icc: bytes) -> bytes:
    return box(b"colr", b"prof", icc)


def named(primaries: int, transfer: int, matrix: int, *, whole: bool = True) -> bytes:
    """``nclx``: H.273's codes; ``whole``, of a full range."""
    codes = struct.pack(">HHHB", primaries, transfer, matrix, 0x80 * whole)
    return box(b"colr", b"nclx", codes)


def grid(rows: int, columns: int, width: int, height: int) -> bytes:
    """A grid item's own bytes: its tiles are those its ``dimg`` names."""
    return bytes([0, 0, rows - 1, columns - 1]) + struct.pack(">HH", width, height)


@dataclass(frozen=True, slots=True)
class Item:
    number: int
    properties: tuple[bytes, ...] = ()
    data: bytes = b""
    kind: bytes = b"av01"


type Link = tuple[bytes, int, tuple[int, ...]]  # its kind, from, to


def coded(avif: bytes) -> tuple[bytes, bytes]:
    """The one picture of ffmpeg's AVIF: its ``av1C`` box, its AV1."""
    at = avif.index(b"av1C") - 4
    held = avif[at : at + int.from_bytes(avif[at : at + 4], "big")]
    return held, avif[avif.index(b"mdat") + 4 :]


def meta(
    items: Sequence[Item],
    links: Sequence[Link] = (),
    *,
    primary: int = 1,
    wide: bool = False,
    begins: int = 0,
    many: bool = False,
) -> bytes:
    """A ``meta`` box; ``wide``, items' numbers of 32 bits; ``many``, properties' of 15."""
    code, version = ("I", 1) if wide else ("H", 0)
    properties = [one for item in items for one in item.properties]
    held, numbered, places, at = b"", 1, b"", begins
    for item in items:
        count = len(item.properties)
        numbers = range(numbered, numbered + count)
        numbered += count
        held += struct.pack(f">{code}B", item.number, count)
        held += b"".join(  # each marked as needed: the top bit
            (n | (0x8000 if many else 0x80)).to_bytes(2 if many else 1, "big") for n in numbers
        )
        places += struct.pack(f">{code}HHII", item.number, 0, 1, at, len(item.data))
        at += len(item.data)
    kinds = b"".join(
        full(b"infe", struct.pack(f">{code}H", one.number, 0), one.kind, b"\0", version=2 + wide)
        for one in items
    )
    named = b"".join(
        box(kind, struct.pack(f">{code}H{len(to)}{code}", item, len(to), *to))
        for kind, item, to in links
    )
    # iloc: 4-byte offsets and lengths; its version 2 numbers items in 32 bits, with a method
    count = struct.pack(f">{code}", len(items))
    if wide:
        places = b"".join(
            struct.pack(">IHHHII", one.number, 0, 0, 1, start, len(one.data))
            for one, start in zip(items, _starts(items, begins), strict=True)
        )
    return full(
        b"meta",
        full(b"hdlr", bytes(4), b"pict", bytes(13)),
        full(b"pitm", struct.pack(f">{code}", primary), version=version),
        full(b"iloc", b"\x44\0", count, places, version=2 * version),
        full(b"iinf", count, kinds, version=version),
        full(b"iref", named, version=version),
        box(
            b"iprp",
            box(b"ipco", *properties),
            full(b"ipma", struct.pack(">I", len(items)), held, version=version, flags=int(many)),
        ),
    )


def _starts(items: Sequence[Item], begins: int) -> list[int]:
    starts = [begins]
    for item in items[:-1]:
        starts.append(starts[-1] + len(item.data))
    return starts


def heif(
    items: Sequence[Item],
    links: Sequence[Link] = (),
    *,
    primary: int | None = None,
    wide: bool = False,
    many: bool = False,
) -> bytes:
    """A file of ``items``, the first its picture unless another is ``primary``."""
    kind = box(b"ftyp", b"avif", bytes(4), b"avifmif1miaf")
    primary = items[0].number if primary is None else primary

    def held(begins: int) -> bytes:
        return meta(items, links, primary=primary, wide=wide, begins=begins, many=many)

    begins = len(kind) + len(held(0)) + 8
    return kind + held(begins) + box(b"mdat", *(item.data for item in items))
