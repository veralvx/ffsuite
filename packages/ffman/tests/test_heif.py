"""An AVIF's or a HEIC's picture as its boxes name it, and the graph that puts it together."""

import json
import re
import struct
import subprocess
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final
from unittest.mock import Mock

import pytest

from ffman.errors import FfmanError
from ffman.graph import Labels
from ffman.graph.still import assembled
from ffman.jobs.convert import attach
from ffman.jobs.convert.options import validate
from ffman.media.heif import Colours, Crop, Mirror, Primary, Turn, primary
from ffman.media.probe import Video, read
from ffman.media.still import Layer, Still, Tile, pictured
from ffman.options import CONVERT, parse
from tests.support import heif
from tests.support.heif import Item, box, full

SIZE: Final = heif.sized(100, 60)


def held(tmp_path: Path, data: bytes) -> str:
    path = tmp_path / "i.avif"
    _ = path.write_bytes(data)
    return str(path)


@pytest.mark.parametrize("many", [False, True])
@pytest.mark.parametrize("wide", [False, True])
def test_the_picture_its_alphas_and_what_is_done_to_it(
    tmp_path: Path, *, wide: bool, many: bool
) -> None:
    """In either width of an item's number, and of a property's."""
    base = 70_000 if wide else 300
    clap = heif.clap(50, 1, 30, 1, 5, 1, -4, 1)
    items = [
        Item(base, (SIZE, clap, heif.irot(1), heif.imir(0), heif.irot(0)), kind=b"grid"),
        Item(base + 1, (heif.aux(b"urn:mpeg:hevc:2015:auxid:1"), SIZE)),
        Item(base + 2, (SIZE, heif.aux(heif.DEPTH))),
        Item(base + 3, (SIZE, heif.aux(b"urn:mpeg:avc:2015:auxid:1"))),
    ]
    links = [
        (b"auxl", base + 1, (base,)),
        (b"auxl", base + 2, (base, base + 1)),
        (b"auxl", base + 3, (base + 2, base + 3)),
        (b"thmb", base + 2, (base,)),
        (b"prem", base, (base + 9, base + 1)),
        (b"prem", base + 2, (base + 1,)),  # not its alpha
        (b"prem", base + 1, (base,)),  # it has none
    ]
    data = heif.heif(items, links, wide=wide, many=many)
    assert primary(held(tmp_path, data)) == Primary(
        base,
        "grid",
        (Crop(50, 30, 30, 11), Turn(1), Mirror(rows=True)),
        {base: base + 1, base + 2: base + 3, base + 3: base + 3},
        frozenset({base}),
    )


def test_more_properties_than_seven_bits_number(tmp_path: Path) -> None:
    before = tuple(heif.irot(1) for _ in range(150))  # an item's count is of eight bits
    items = [Item(1, before), Item(2, before), Item(3, (heif.irot(3), heif.imir(1)))]
    data = heif.heif([items[2], *items[:2]], many=True)
    assert primary(held(tmp_path, data)) == Primary(
        3, "av01", (Turn(3), Mirror(rows=False)), {}, frozenset()
    )
    data = heif.heif(items, many=True, primary=3)
    found = primary(held(tmp_path, data))
    assert found is not None
    assert found.changes == (Turn(3), Mirror(rows=False))


@pytest.mark.parametrize(
    ("numbers", "crop"),
    [
        ((100, 1, 60, 1, 0, 1, 0, 1), None),  # the whole
        ((99, 1, 60, 1, 1, 2, 0, 1), Crop(99, 60, 1, 0)),
        ((99, 1, 60, 1, -1, 2, 0, 1), Crop(99, 60, 0, 0)),
        ((100, 1, 59, 1, 0, 1, 1, 2), Crop(100, 59, 0, 1)),
        ((99, 1, 60, 1, 3, 2, 0, 1), None),  # outside, by one
        ((99, 1, 60, 1, -3, 2, 0, 1), None),
        ((100, 1, 59, 1, 0, 1, 3, 2), None),
        ((100, 1, 59, 1, 0, 1, -3, 2), None),
        ((101, 1, 60, 1, 0, 1, 0, 1), None),
        ((199, 2, 60, 1, 0, 1, 0, 1), None),  # half a pixel, kept whole
        ((97, 1, 60, 1, 0, 1, 0, 1), Crop(98, 60, 1, 0)),  # its edges amid two: both kept
        ((1, 1, 1, 1, 1, 2, 1, 2), Crop(1, 1, 50, 30)),
        ((100, 2, 60, 2, 0, 1, 0, 1), Crop(50, 30, 25, 15)),
        ((0, 1, 60, 1, 1, 2, 0, 1), None),  # of nothing
        ((50, 1, 0, 1, 0, 1, 1, 2), None),
        *(((*(50, 1, 30, 1, 0, 1, 0, 1)[:n], 0, *(50, 1, 30, 1, 0, 1, 0, 1)[n + 1:]), None)
          for n in (1, 3, 5, 7)),
    ],
)  # fmt: skip
def test_the_part_shown(tmp_path: Path, numbers: tuple[int, ...], crop: Crop | None) -> None:
    data = heif.heif([Item(1, (SIZE, heif.clap(*numbers)))])
    found = primary(held(tmp_path, data))
    assert found is not None
    assert found.changes == (() if crop is None else (crop,))


def test_a_box_before_it_is_passed_however_long(tmp_path: Path) -> None:
    whole = heif.heif([Item(1, (SIZE,))])
    after = whole[int.from_bytes(whole[:4], "big") :]
    long = struct.pack(">I4sQ", 1, b"free", 16 + 5) + bytes(5)
    found = primary(held(tmp_path, long + after))
    assert found == Primary(1, "av01", (), {}, frozenset())
    # one that ends with the file, and one of a 64-bit size
    meta = after[: int.from_bytes(after[:4], "big")]
    assert primary(held(tmp_path, bytes(4) + meta[4:])) == found
    longer = struct.pack(">I4sQ", 1, b"meta", len(meta) + 8) + meta[8:] + b"past"
    assert primary(held(tmp_path, longer)) == found


def test_the_boxes_are_read_and_no_byte_past_them(tmp_path: Path) -> None:
    whole = heif.heif([Item(1, (SIZE,)), Item(2, (heif.irot(1),))])
    meta = whole[_at(whole) : _at(whole) + _size(whole)]
    found = Primary(1, "av01", (), {}, frozenset())
    # an empty box before it; after it, one that names another picture, but not of its own
    other = full(b"pitm", struct.pack(">H", 2))
    assert primary(held(tmp_path, box(b"free") + meta + other)) == found
    over = struct.pack(">I", len(meta) + 1) + meta[4:]  # past the file, by one
    assert primary(held(tmp_path, box(b"free") + over)) is None


def test_items_properties_may_be_told_in_boxes_apart(tmp_path: Path) -> None:
    told_ = [full(b"ipma", struct.pack(">IHBB", 1, item, 1, item)) for item in (1, 2)]
    parts = (
        full(b"pitm", struct.pack(">H", 1)),
        full(b"iinf", struct.pack(">H", 1), full(b"infe", bytes([0, 1, 0, 0]), b"av01", version=2)),
        box(b"iprp", box(b"ipco", heif.irot(3), heif.imir(0)), *told_),
    )
    found = primary(held(tmp_path, full(b"meta", *parts)))
    assert found == Primary(1, "av01", (Turn(3),), {}, frozenset())


def test_changes_are_in_miafs_order_however_listed_the_first_of_each(tmp_path: Path) -> None:
    clap = heif.clap(50, 1, 30, 1, 0, 1, 0, 1)
    listed = (heif.imir(1), heif.irot(3), clap, SIZE, heif.irot(1), heif.imir(0))
    found = primary(held(tmp_path, heif.heif([Item(1, listed)])))
    assert found is not None
    assert found.changes == (Crop(50, 30, 25, 15), Turn(3), Mirror(rows=False))
    unsized = primary(held(tmp_path, heif.heif([Item(1, (clap,))])))
    assert unsized is not None
    assert unsized.changes == ()


def test_the_colours_it_names(tmp_path: Path) -> None:
    icc = heif.profile(b"icc")
    for boxes, colours, profiled in (
        ((), None, False),
        ((icc,), None, True),
        ((box(b"colr", b"rICC"),), None, True),
        ((heif.named(1, 13, 0),), Colours("bt709", "iec61966-2-1", "gbr", "pc"), False),
        ((icc, heif.named(9, 16, 9, whole=False), heif.named(1, 1, 1)),
         Colours("bt2020", "smpte2084", "bt2020nc", "tv"), True),
        ((box(b"colr", b"nclx", struct.pack(">HHHB", 1, 1, 1, 0x7F)),),  # its other bits, reserved
         Colours("bt709", "bt709", "bt709", "tv"), False),
        ((heif.named(2, 3, 99),), Colours("unknown", "unknown", "unknown", "pc"), False),
    ):  # fmt: skip
        found = primary(held(tmp_path, heif.heif([Item(1, (SIZE, *boxes))])))
        assert found is not None
        assert (found.colours, found.profiled) == (colours, profiled)


def test_boxes_of_either_size_and_what_is_past_them(tmp_path: Path) -> None:
    whole = heif.heif([Item(1, (SIZE, heif.irot(1)))])
    parts = dict(_parts(whole[_at(whole) + 12 : _at(whole) + _size(whole)]))
    parts[b"iprp"] = box(b"free") + parts[b"iprp"]
    wide = struct.pack(">I4sQ", 1, b"iprp", len(parts[b"iprp"]) + 16) + parts[b"iprp"]
    rest = struct.pack(">I4s", 0, b"iprp") + parts[b"iprp"]
    first = [box(kind, parts[kind]) for kind in (b"pitm", b"iinf")]
    for last in (wide, rest, wide + b"\0\0\0", wide + bytes(8)):
        found = primary(held(tmp_path, full(b"meta", *first, last)))
        assert found == Primary(1, "av01", (Turn(1),), {}, frozenset())
    for bad in (wide[:7], struct.pack(">I4sQ", 1, b"iprp", 15) + bytes(8), b"\0\0\0\7iprp"):
        found = primary(held(tmp_path, full(b"meta", *first, bad)))
        assert (found is None) == (len(bad) > 7)


def _at(data: bytes) -> int:
    return data.index(b"meta") - 4


def _size(data: bytes) -> int:
    return int.from_bytes(data[_at(data) : _at(data) + 4], "big")


def _parts(data: bytes) -> list[tuple[bytes, bytes]]:
    found: list[tuple[bytes, bytes]] = []
    while data:
        size = int.from_bytes(data[:4], "big")
        found.append((data[4:8], data[8:size]))
        data = data[size:]
    return found


@pytest.mark.parametrize("size", [1 << 40, (1 << 63) + 5, 15])
def test_a_size_past_the_file_names_none(tmp_path: Path, size: int) -> None:
    """As it was read, the memory asked for was the size's, not the file's."""
    whole = heif.heif([Item(1, (SIZE,))])
    data = struct.pack(">I4sQ", 1, b"meta", size) + whole[_at(whole) + 8 :]
    assert primary(held(tmp_path, data)) is None


def test_an_alpha_is_told_once_however_many_links_name_it(tmp_path: Path) -> None:
    """Each link read its item's names anew: a file of 1.6 MB took minutes."""
    name = full(b"auxC", heif.ALPHA[:-1] + b"x" * 200_000)
    items = [Item(1, (SIZE,)), Item(2, (name,) * 60)]
    links = [(b"auxl", 2, (n,)) for n in range(1, 5000)]
    data = held(tmp_path, heif.heif(items, links))
    began = time.process_time()
    found = primary(data)
    assert found is not None
    assert found.alphas == {}
    assert time.process_time() - began < 2


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\0\0\0",
        box(b"ftyp", b"avif"),
        struct.pack(">I4s", 0, b"mdat") + bytes(20),  # to the end
        struct.pack(">I4s", 4, b"mdat") + full(b"meta"),  # no box
        struct.pack(">I4sI", 1, b"mdat", 0),  # its size cut
        full(b"meta"),
        full(b"meta", box(b"pitm")),
        full(b"meta", full(b"pitm", b"\0")),
        full(b"meta", full(b"pitm", b"\0\1")),  # of no item
        full(b"meta", struct.pack(">I4s", 7, b"free")),
        full(b"meta", struct.pack(">I4s", 9, b"free")),
        heif.heif([Item(1, (box(b"clap"), SIZE))]),
        heif.heif([Item(1, (box(b"irot"),))]),
    ],
)
def test_boxes_that_name_no_picture(tmp_path: Path, data: bytes) -> None:
    assert primary(held(tmp_path, data)) is None


def test_no_file_names_none(tmp_path: Path) -> None:
    assert primary(str(tmp_path / "none.avif")) is None


def test_an_old_items_type_is_not_told_and_a_propertys_number_may_be_none(tmp_path: Path) -> None:
    kinds = (
        full(b"infe", struct.pack(">HH", 1, 0), b"name\0"),
        full(b"infe", struct.pack(">HH", 2, 0), b"av01", version=2),
    )
    held_ = full(
        b"ipma", struct.pack(">IHBBBB", 1, 2, 3, 0x80, 0x81, 0x83)
    )  # none, the one, past it
    parts = (
        full(b"iinf", struct.pack(">H", 2), *kinds),
        box(b"iprp", box(b"ipco", heif.irot(2), heif.imir(0)), held_),
    )
    first, second = (full(b"meta", full(b"pitm", struct.pack(">H", n)), *parts) for n in (1, 2))
    assert primary(held(tmp_path, first)) is None
    assert primary(held(tmp_path, second)) == Primary(2, "av01", (Turn(2),), {}, frozenset())


def layer(*streams: int, form: str = "yuv420p", whole: bool = True) -> Layer:
    return Layer(tuple(Tile(n, n + 1) for n in streams), 100, 60, form, whole=whole)


ONE: Final = Primary(1, "av01", (), {}, frozenset())


def test_a_plain_picture_is_not_put_together() -> None:
    layers = {1: layer(0), 2: layer(1, form="gray")}
    assert pictured(ONE, layers, 0).still is None
    assert pictured(replace(ONE, changes=(Turn(1),)), layers, 0).still is None  # ffmpeg turns it
    crop = Crop(1, 2, 3, 4)
    for told, first, held_ in (
        (ONE, 1, layers),  # not the first
        (replace(ONE, changes=(Turn(1), crop)), 0, layers),
        (ONE, 0, {1: layer(0, whole=False)}),
        (ONE, 0, {1: layer(0, 1)}),
    ):
        found = pictured(told, held_, first)
        assert found.still == Still(held_[1], None, multiplied=False, changes=told.changes)
        assert found.notes == ()


def test_an_alpha_is_found_by_its_item() -> None:
    layers = {1: layer(0), 2: layer(1, form="gray"), 3: layer(2, form="gray")}
    found = pictured(replace(ONE, alphas={1: 3}), layers, 0)
    assert found.still is not None
    assert found.still == Still(layers[1], layers[3], multiplied=False, changes=())
    assert found.still.streams == {0, 2}
    gone = pictured(replace(ONE, alphas={1: 9}), layers, 0)  # of no stream
    assert (gone.still, gone.notes) == (None, ())
    for items in ({1}, {2}):  # the whole's word, or a tile's
        grid = {9: replace(layer(0, 1), tiles=(Tile(0, 1), Tile(1, 2, 50)))}
        told = Primary(9, "grid", (), {}, frozenset(items))
        still = pictured(told, grid, 0).still
        assert still is not None
        assert still.multiplied
    assert pictured(replace(ONE, alphas={1: 3}, multiplied=frozenset({7})), layers, 0) == found


def test_each_tiles_alpha_lies_where_it_does() -> None:
    colour = replace(layer(0, 2), tiles=(Tile(0, 1, 5, 6), Tile(2, 3, 50, 7)), whole=False)
    layers = {9: colour, 1: layer(0), 3: layer(2)}
    layers |= {2: layer(1, form="gray"), 4: layer(3, form="gray10le")}  # as its first is
    grid = Primary(9, "grid", (), {1: 2, 3: 4}, frozenset())
    found = pictured(grid, layers, 0)
    assert found.still is not None
    alpha = replace(colour, tiles=(Tile(1, 1, 5, 6), Tile(3, 3, 50, 7)), pix_fmt="gray")
    assert (found.still.alpha, found.notes) == (alpha, ())
    some = pictured(replace(grid, alphas={3: 4}), layers, 0)
    assert some.still is not None
    assert some.still.alpha is None
    assert some.notes == ("transparency in some of its tiles alone: left out",)


def test_tiles_alphas_of_another_size_are_left_out() -> None:
    layers = {9: layer(0, 2), 1: layer(0), 3: layer(2), 2: layer(1, form="gray")}
    layers[4] = replace(layer(3, form="gray"), width=50)
    found = pictured(Primary(9, "grid", (), {1: 2, 3: 4}, frozenset()), layers, 0)
    assert found.still is not None
    assert found.still.alpha is None
    assert found.notes == ("transparency of another size than its tiles': left out",)


def test_a_picture_ffmpeg_makes_no_stream_of_is_told() -> None:
    found = pictured(replace(ONE, kind="j2k1"), {2: layer(0)}, 0)
    note = "a picture ffmpeg cannot read (j2k1): another of its file's"
    assert (found.still, found.notes) == (None, (note,))


@pytest.mark.parametrize(
    ("kind", "layers"),
    [("iovl", {1: layer(0)}), ("iden", {2: layer(0)}), ("tmap", {}), ("grid", {2: layer(0)})],
)
def test_a_picture_made_another_way_is_told(kind: str, layers: dict[int, Layer]) -> None:
    found = pictured(replace(ONE, kind=kind), layers, 0)
    note = f"a picture made of others ({kind}): its first alone read"
    assert (found.still, found.notes) == (None, (note,))


@pytest.mark.parametrize(
    ("changes", "size"),
    [
        ((), (100, 60)),
        ((Turn(1),), (60, 100)),
        ((Turn(2), Mirror(rows=True)), (100, 60)),
        ((Crop(10, 20, 3, 4), Turn(3)), (20, 10)),
        ((Turn(1), Turn(3), Crop(10, 20, 3, 4)), (10, 20)),
    ],
)
def test_its_size(changes: tuple[Turn | Crop | Mirror, ...], size: tuple[int, int]) -> None:
    assert Still(layer(0), None, multiplied=False, changes=changes).size == size


@pytest.mark.parametrize(
    ("coded", "held_", "divided"),
    [
        ("yuvj420p", "yuva420p", "yuva444p"),
        ("yuv422p", "yuva422p", "yuva444p"),
        ("yuv444p10le", "yuva444p10le", "yuva444p10le"),
        ("yuv420p10le", "yuva420p10le", "yuva444p10le"),
        ("yuv420p12le", "yuva420p16le", "yuva444p12le"),
        ("yuv422p12le", "yuva422p12le", "yuva444p12le"),
        ("gray", "gbrap", "gbrap"),
        ("gray10le", "gbrap10le", "gbrap10le"),
        ("gbrp", "gbrap", "gbrap"),
        ("gbrp12le", "gbrap12le", "gbrap12le"),
        ("yuv440p", "gbrap16le", "gbrap16le"),
    ],
)
def test_its_format_with_an_alpha(coded: str, held_: str, divided: str) -> None:
    colour = layer(0, form=coded)
    still = Still(colour, None, multiplied=False, changes=())
    assert still.pix_fmt == coded
    clear = replace(still, alpha=layer(1))
    assert clear.pix_fmt == held_
    assert replace(clear, multiplied=True).pix_fmt == divided


@pytest.mark.parametrize(
    ("form", "changes", "spread"),
    [
        ("yuv420p", (Crop(50, 30, 1, 0),), True),
        ("yuv420p", (Crop(50, 30, 0, 1),), True),
        ("yuv420p", (Crop(51, 31, 2, 2),), False),  # its odd sides last: each colour under its own
        ("yuv420p", (Crop(51, 30, 2, 2), Turn(2)), True),
        ("yuv420p", (Crop(50, 31, 2, 2), Mirror(rows=True)), True),
        ("yuv420p", (Turn(1), Mirror(rows=True)), False),
        ("yuv422p10le", (Turn(1),), True),
        ("yuv422p10le", (Turn(2),), False),
        ("yuv422p10le", (Mirror(rows=False),), False),
        ("yuv444p", (Crop(51, 31, 1, 1), Turn(1)), False),
        ("gray", (Crop(51, 31, 1, 1), Turn(1)), False),
        ("yuv440p", (Crop(51, 31, 1, 1), Turn(1)), False),
    ],
)
def test_halved_colours_are_made_whole_where_they_would_part_from_their_pixels(
    form: str, changes: tuple[Turn | Crop | Mirror, ...], *, spread: bool
) -> None:
    still = Still(layer(0, form=form), None, multiplied=False, changes=changes)
    assert still.spread is spread
    assert (still.pix_fmt == form) is not spread
    if spread:
        assert still.pix_fmt == form.replace("420", "444").replace("422", "444")
        clear = replace(still, alpha=layer(1))
        assert clear.pix_fmt == still.pix_fmt.replace("yuv", "yuva")


# what ffprobe tells of a grid of two tiles and their alpha: streams 0 and 2, 3 and 4
def told(**first: object) -> str:
    def stream(index: int, item: int, form: str, **more: object) -> dict[str, object]:
        size = {"width": 64, "height": 64, "pix_fmt": form}
        return {"index": index, "id": hex(item), "codec_type": "video", **size, **more}

    def group(item: int, streams: list[dict[str, object]]) -> dict[str, object]:
        parts = [
            {"stream_index": n, "tile_horizontal_offset": 64 * n, "tile_vertical_offset": 32 * n}
            for n in range(2)
        ]
        size = {"coded_width": 128, "coded_height": 64, "width": 100, "height": 60}
        return {
            "id": hex(item),
            "streams": streams,
            "components": [{**size, "subcomponents": parts}],
        }

    colour = [stream(n, n + 20, "yuv420p", **first) for n in (0, 2)]
    alpha = [stream(n, n + 20, "gray") for n in (3, 4)]
    return json.dumps(
        {
            "streams": [
                colour[0],
                stream(1, 31, "yuvj420p", tags={"title": "T"}),
                colour[1],
                *alpha,
            ],
            "stream_groups": [group(10, colour), group(11, alpha), {"id": "0x5"}],
            "format": {"tags": {"major_brand": "avif"}},
        }
    )


GRID: Final = [
    Item(10, (SIZE, heif.irot(1)), kind=b"grid"),
    Item(11, (SIZE, heif.aux()), kind=b"grid"),
]


def test_a_grid_and_its_alpha_probed(tmp_path: Path) -> None:
    source = held(tmp_path, heif.heif(GRID, [(b"auxl", 11, (10,))]))
    icc = [{"side_data_type": "Display Matrix", "rotation": 90}, {"side_data_type": "ICC Profile"}]
    asked = list[list[str]]()
    answers = [
        told(side_data_list=icc, color_range="pc", color_space="bt470bg", codec_name="av1"),
        '{"frames": [{"color_transfer": "smpte2084"}]}',
    ]

    def capture(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        asked.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, answers.pop(0), "")

    media = read(source, Mock(capture=capture))
    video = media.video
    assert video is not None
    colour = Layer((Tile(0, 20), Tile(2, 22, 64, 32)), 100, 60, "yuv420p", whole=False)
    alpha = Layer((Tile(3, 23), Tile(4, 24, 64, 32)), 100, 60, "gray", whole=False)
    assert video.still == Still(colour, alpha, multiplied=False, changes=(Turn(1),), described=True)
    assert (video.width, video.height, video.rotation, video.pix_fmt) == (60, 100, None, "yuva420p")
    assert (video.color_range, video.color_space, video.color_transfer) == (
        "pc",
        "bt470bg",
        "smpte2084",
    )
    assert (video.codec, video.heif, video.notes) == ("av1", True, ())
    assert [other.tags for other in media.others] == [(("title", "T"),)]
    assert asked[1][3:5] == ["-select_streams", "0"]  # its first tile


def test_a_picture_not_the_first_stream_is_the_files(tmp_path: Path) -> None:
    source = held(tmp_path, heif.heif([Item(31, (SIZE,))]))
    capture = Mock(
        return_value=subprocess.CompletedProcess([], 0, told(color_transfer="bt709"), "")
    )
    media = read(source, Mock(capture=capture))
    assert media.video is not None
    assert media.video.still == Still(
        Layer((Tile(1, 31),), 64, 64, "yuvj420p"), None, multiplied=False, changes=()
    )
    assert len(media.others) == 4
    assert capture.call_args.args[0][3:5] == ["-select_streams", "1"]
    # the first, and no more: read as any other
    source = held(tmp_path, heif.heif([Item(20, (SIZE,))]))
    media = read(source, Mock(capture=capture))
    assert media.video is not None
    assert (media.video.still, media.video.pix_fmt) == (None, "yuv420p")
    assert [other.pix_fmt for other in media.others] == ["yuvj420p", "yuv420p", "gray", "gray"]


def test_what_ffprobe_does_not_say(tmp_path: Path) -> None:
    """A stream of no number is no item's; one of no size or format is still its item's."""
    whole = Item(1, (SIZE, heif.clap(50, 1, 30, 1, 0, 1, 0, 1)))
    source = held(tmp_path, heif.heif([whole]))
    streams = [
        {"index": 0, "codec_type": "video"},
        {"index": 1, "id": "0x1", "codec_type": "video"},
    ]
    said = json.dumps({"streams": streams, "format": {"tags": {"major_brand": "avif"}}})
    capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
    video = read(source, Mock(capture=capture)).video
    assert video is not None
    assert video.still is not None
    assert video.still.colour == Layer((Tile(1, 1),), 0, 0, "")


@pytest.mark.parametrize("sized", [True, False])
def test_a_grid_of_one_tile(tmp_path: Path, *, sized: bool) -> None:
    """Whole where its size is its tiles'; ffprobe's size for it, none where it says none."""
    clap = heif.clap(50, 1, 30, 1, 0, 1, 0, 1)
    source = held(tmp_path, heif.heif([Item(1, (SIZE, clap), kind=b"grid")]))
    size = {"width": 64, "height": 48, "coded_width": 64, "coded_height": 48} if sized else {}
    group = {
        "id": "0x1",
        "streams": [{"index": 0}],
        "components": [{**size, "subcomponents": [{"stream_index": 0}]}],
    }
    stream = {"index": 0, "id": "0x2", "codec_type": "video", "pix_fmt": "gray"}
    shape = {"tags": {"major_brand": "avif"}}
    said = json.dumps({"streams": [stream], "stream_groups": [group], "format": shape})
    capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
    video = read(source, Mock(capture=capture)).video
    assert video is not None
    assert video.still is not None
    laid = Layer((Tile(0, 2),), *((64, 48) if sized else (0, 0)), "gray", whole=sized)
    assert video.still.colour == laid


def test_a_sequences_tracks_come_after_its_items(tmp_path: Path) -> None:
    """Their numbers are their own: an item of the same is the picture."""
    streams = [
        {
            "index": n,
            "id": "0x1",
            "codec_type": "video",
            "width": 9 - n,
            "height": 9,
            "pix_fmt": "gray",
        }
        for n in range(2)
    ]
    shape = {"tags": {"major_brand": "avis"}}
    said = json.dumps({"streams": streams, "format": shape})
    source = held(tmp_path, heif.heif([Item(1, (SIZE, heif.clap(5, 1, 9, 1, 0, 1, 0, 1)))]))
    capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
    video = read(source, Mock(capture=capture)).video
    assert video is not None
    assert video.still is not None
    assert video.still.colour == Layer((Tile(0, 1),), 9, 9, "gray")


def test_a_grid_with_a_tile_that_is_no_stream_is_none(tmp_path: Path) -> None:
    source = held(tmp_path, heif.heif(GRID, [(b"auxl", 11, (10,))]))
    held_ = told()
    second = '"stream_index": 1,'
    none = re.sub(r'"subcomponents": \[.*?\]', '"subcomponents": []', held_, count=1)
    for said in (
        none,
        *(held_.replace(second, f'"stream_index": {at},', 1) for at in (2, -1, "null")),
    ):
        capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
        video = read(source, Mock(capture=capture)).video
        assert video is not None
        assert video.notes == ("a picture made of others (grid): its first alone read",)


def test_a_grids_own_colours_are_its_tiles(tmp_path: Path) -> None:
    """ffmpeg passes over them; a plain picture's it gives its stream."""
    own = (heif.named(9, 16, 9, whole=False), heif.profile(b"icc"))
    note = "an ICC profile its tiles have not: left out"
    says = {"color_primaries": "bt709", "color_transfer": "bt709", "color_range": "pc"}
    icc = {"side_data_list": [{"side_data_type": "ICC Profile"}]}
    for more, notes in ((says, (note,)), (says | icc, ())):
        source = held(tmp_path, heif.heif([replace(GRID[0], properties=(SIZE, *own))]))
        done = subprocess.CompletedProcess([], 0, told(**more), "")
        video = read(source, Mock(capture=Mock(return_value=done))).video
        assert video is not None
        assert video.still is not None
        assert (video.still.named, video.still.described, video.notes) == (True, not notes, notes)
        named = (video.color_primaries, video.color_transfer, video.color_space, video.color_range)
        assert named == ("bt2020", "smpte2084", "bt2020nc", "tv")
    source = held(tmp_path, heif.heif([Item(20, (SIZE, heif.clap(9, 1, 9, 1, 0, 1, 0, 1), *own))]))
    done = subprocess.CompletedProcess([], 0, told(**says), "")
    video = read(source, Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.still is not None
    assert (video.still.named, video.color_primaries, video.notes) == (False, "bt709", ())


def test_a_file_whose_boxes_cannot_be_read_is_told(tmp_path: Path) -> None:
    done = subprocess.CompletedProcess([], 0, told(color_transfer="bt709"), "")
    video = read(held(tmp_path, b"none"), Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.still is None
    assert video.notes == ("boxes that name no picture: its first alone read",)
    said = json.dumps({"streams": [{"codec_type": "video", "color_transfer": "bt709"}],
                       "format": {"tags": {"major_brand": "avif"}}})  # fmt: skip
    done = subprocess.CompletedProcess([], 0, said, "")
    video = read(held(tmp_path, b"none"), Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.notes == ()


@pytest.mark.parametrize("levels", ["tv", ""])
@pytest.mark.parametrize("profiled", [False, True])
def test_a_greys_profile_under_an_alpha_is_told(
    tmp_path: Path, *, profiled: bool, levels: str
) -> None:
    source = held(
        tmp_path,
        heif.heif([Item(20, (SIZE,)), Item(23, (SIZE, heif.aux()))], [(b"auxl", 23, (20,))]),
    )
    icc = {"side_data_list": [{"side_data_type": "ICC Profile"}]} if profiled else {}
    said = told(color_transfer="bt709", color_space="bt470bg", color_range=levels, **icc)
    said = said.replace("yuv420p", "gray")
    capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
    video = read(source, Mock(capture=capture)).video
    assert video is not None
    assert video.still is not None
    assert video.still.described is profiled
    note = "a grey's ICC profile, under a transparency: left out"
    assert video.notes == ((note,) if profiled else ())
    assert (video.pix_fmt, video.color_space, video.color_range) == ("gbrap", "gbr", "pc")


VIDEO: Final = Video(
    *("av1", 100, 60, None, None, None, None, None, None),
    *("yuva420p", None, "bt709", "iec61966-2-1", "pc", "bt470bg"),
)
LEVEL: Final = "setparams=range=pc:colorspace=unknown"
UNTURNED: Final = "sidedata=mode=delete:type=DISPLAYMATRIX"
MERGED: Final = "mergeplanes=map0s=0:map0p=0:map1s=0:map1p={}:map2s=0:map2p={}:map3s=1:map3p=0:format={},setparams="
NAMES: Final = "color_primaries=bt709:color_trc=iec61966-2-1"
OWN: Final = f"range=pc:colorspace=bt470bg:{NAMES}"


def text(still: Still, form: str) -> list[str]:
    return assembled(replace(VIDEO, pix_fmt=form), still, Labels()).close("v").render().split(";")


def test_a_grids_graph() -> None:
    colour = replace(layer(3, 4), tiles=(Tile(3, 4), Tile(4, 5, 64)), whole=False)
    changes = (
        Crop(51, 33, 29, 15),
        Turn(1),
        Turn(2),
        Turn(3),
        Mirror(rows=True),
        Mirror(rows=False),
    )
    still = Still(colour, None, multiplied=True, changes=changes)
    grid = (
        "[0:3][0:4]xstack=inputs=2:layout=0_0|64_0,crop=w=100:h=60:x=0:y=0:exact=1,format=yuv420p,"
        "crop=w=51:h=33:x=29:y=15:exact=1,transpose=dir=cclock,hflip,vflip,transpose=dir=clock,"
        f"vflip,hflip,setparams={OWN}"
    )
    assert text(still, "yuv420p") == [f"{grid}[v]"]
    assert text(replace(still, described=True), "yuv420p") == [
        f"{grid}[sft]",
        f"[0:3]{UNTURNED},scale=51:33:flags=neighbor,format=yuv420p[icc]",
        f"[icc][sft]blend=all_mode=normal:all_opacity=0,setparams={NAMES}[v]",
    ]


def test_one_streams_graph() -> None:
    still = Still(layer(1), None, multiplied=False, changes=(Mirror(rows=True),), described=True)
    assert text(still, "yuv420p") == [f"[0:1]{UNTURNED},vflip[v]"]
    assert text(replace(still, named=True), "yuv420p") == [
        f"[0:1]{UNTURNED},vflip,setparams={OWN}[v]"
    ]
    quarter = replace(still, colour=layer(1, form="yuv422p"), changes=(Turn(1),))
    assert text(quarter, "yuv444p") == [f"[0:1]{UNTURNED},format=yuv444p,transpose=dir=cclock[v]"]
    video = replace(VIDEO, color_transfer="reserved")
    graph = assembled(video, still, Labels()).close("v").render()
    assert graph == f"[0:1]{UNTURNED},vflip,setparams=color_trc=unknown[v]"


def test_a_transparent_ones_graph() -> None:
    still = Still(layer(0), layer(1, form="gray"), multiplied=False, changes=(Turn(3),))
    clock = "transpose=dir=clock"
    assert text(still, "yuva420p") == [
        f"[0:0]{UNTURNED},{clock},format=yuv420p,{LEVEL}[hc]",
        f"[0:1]{UNTURNED},{LEVEL},{clock},format=gray,{LEVEL}[ha]",
        f"[hc][ha]{MERGED.format(1, 2, 'yuva420p')}{OWN}[v]",
    ]
    assert ",format=gray9le," in text(still, "yuva420p9le")[1]
    described = text(replace(still, described=True), "yuva420p")[3]  # with its profile
    assert described == (f"[0:0]{UNTURNED},scale=60:100:flags=neighbor,format=yuva420p[icc]")
    parted = replace(
        still, colour=layer(0, form="yuv422p")
    )  # its colours made whole, without alpha
    assert text(parted, "yuva444p")[0] == (
        f"[0:0]{UNTURNED},format=yuv444p,{clock},format=yuv444p,{LEVEL}[hc]"
    )
    # multiplied, its alpha a YUV's luma of another size
    alpha = replace(layer(1, form="yuv420p10le"), height=30)
    given = replace(still, alpha=alpha, multiplied=True, changes=())
    assert text(given, "yuva444p10le") == [
        f"[0:0]{UNTURNED},format=yuv444p10le,{LEVEL}[hc]",
        f"[0:1]{UNTURNED},extractplanes=y,scale=100:60,{LEVEL},format=gray10le,{LEVEL}[ha]",
        (
            f"[hc][ha]{MERGED.format(1, 2, 'yuva444p10le')}{OWN},"
            "setparams=alpha_mode=premultiplied,unpremultiply=inplace=1[v]"
        ),
    ]
    narrow = replace(given, alpha=replace(layer(1, form="gray"), width=50))
    assert "scale=100:60" in text(narrow, "yuva444p")[1]


def test_a_limited_greys_codes_are_made_full() -> None:
    """swscale leaves a grey's codes as they are, whatever its ranges: black was 16 of 255."""
    grey = replace(layer(0, form="gray"), limited=True)
    bare = "sidedata=mode=delete:type=ICC_PROFILE"
    full = r"geq=lum=clip(round((lum(X\,Y)-16)*255/219)\,0\,255),format=gray"
    still = Still(grey, None, multiplied=False, changes=())
    assert text(still, "gray") == [f"[0:0]{UNTURNED},{full},setparams={OWN}[v]"]
    clear = replace(still, alpha=layer(1, form="gray"), described=True)
    assert text(clear, "gbrap") == [
        f"[0:0]{UNTURNED},{full},format=gray,{LEVEL}[hc]",
        f"[0:1]{UNTURNED},{LEVEL},format=gray,{LEVEL}[ha]",
        f"[hc][ha]{MERGED.format(0, 0, 'gbrap')}{NAMES}[sft]",
        f"[0:0]{UNTURNED},{bare},scale=100:60:flags=neighbor,format=gbrap[icc]",
        f"[icc][sft]blend=all_mode=normal:all_opacity=0,setparams={NAMES}[v]",
    ]
    deep = replace(still, colour=replace(grey, pix_fmt="gray12le"))
    assert r"(lum(X\,Y)-256)*4095/3504)\,0\,4095)" in text(deep, "gray12le")[0]
    colours = replace(still, colour=replace(layer(0), limited=True))
    assert "geq" not in text(colours, "yuv420p")[0]


def test_a_limited_grey_is_put_together(tmp_path: Path) -> None:
    source = held(tmp_path, heif.heif([Item(20, (SIZE,))]))
    for levels, limited in (("tv", True), ("pc", False)):
        said = told(color_transfer="bt709", color_range=levels).replace("yuv420p", "gray")
        done = subprocess.CompletedProcess([], 0, said, "")
        video = read(source, Mock(capture=Mock(return_value=done))).video
        assert video is not None
        assert (video.still is not None) is limited
        assert video.color_range == "pc"
    grid = [replace(GRID[0], properties=(SIZE, heif.named(1, 1, 1, whole=False)))]
    video = read(held(tmp_path, heif.heif(grid)), Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.still is not None
    assert video.still.colour.limited  # as the whole says, not its tiles


def test_an_exif_is_kept_or_told(tmp_path: Path) -> None:
    sided = {"side_data_list": [{"side_data_type": "EXIF metadata"}]}
    clear = [Item(20, (SIZE,)), Item(23, (SIZE, heif.aux()))]
    source = held(tmp_path, heif.heif(clear, [(b"auxl", 23, (20,))]))
    done = subprocess.CompletedProcess([], 0, told(color_transfer="bt709", **sided), "")
    video = read(source, Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.still is not None
    assert (video.still.described, video.notes) == (True, ())
    root = told(color_transfer="bt709").replace(
        '"coded_width"', f'{json.dumps(sided)[1:-1]}, "coded_width"', 1
    )
    done = subprocess.CompletedProcess([], 0, root, "")
    video = read(held(tmp_path, heif.heif(GRID)), Mock(capture=Mock(return_value=done))).video
    assert video is not None
    assert video.notes == ("the EXIF of a picture of tiles: left out",)


def test_a_transparent_greys_graph() -> None:
    still = Still(layer(0, form="gray10le"), layer(1, form="gray10le"), False, ())  # noqa: FBT003
    assert text(still, "gbrap10le") == [
        f"[0:0]{UNTURNED},format=gray10le,{LEVEL}[hc]",
        f"[0:1]{UNTURNED},{LEVEL},format=gray10le,{LEVEL}[ha]",
        f"[hc][ha]{MERGED.format(0, 0, 'gbrap10le')}{NAMES}[v]",
    ]


def test_subtitles_are_not_added_to_a_picture_of_several_streams(tmp_path: Path) -> None:
    """Its tiles and its alpha would each be copied as a video of its own."""
    source = held(tmp_path, heif.heif(GRID, [(b"auxl", 11, (10,))]))
    said = told(color_transfer="bt709")
    capture = Mock(return_value=subprocess.CompletedProcess([], 0, said, ""))
    o = validate(parse("convert", CONVERT, ["-i", source, "--add-subs", "a.srt", "-o", "o.mkv"]))
    with pytest.raises(FfmanError) as refused:
        attach.run(o, Mock(capture=capture))
    message = f"--add-subs copies the picture, but this one is put together of 4: {source}"
    assert str(refused.value) == message
