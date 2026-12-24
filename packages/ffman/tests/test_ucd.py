"""subs.ucd: the generator's output, byte for byte, from Unicode 15.1's files."""

import os
from pathlib import Path

import pytest

from ffman.subs import ucd
from tests.support.ucd import source

UCD = Path(os.environ.get("FFMAN_UCD", "/usr/share/texlive/texmf-dist/tex/generic/unicode-data"))
FILES = ("LineBreak.txt", "PropList.txt", "Scripts.txt", "EastAsianWidth.txt")
DATA = "UnicodeData.txt"  # no version in it: 15.1's own characters checked instead
EMOJI = "emoji-data.txt"  # its version in a line of its own


@pytest.mark.skipif(
    not all((UCD / name).is_file() for name in (*FILES, DATA, EMOJI)),
    reason="the Unicode Character Database: FFMAN_UCD, which nix flake check sets",
)
def test_the_module_is_unicodes() -> None:
    """ucd.py is what the generator makes of Unicode 15.1's files."""
    for name in FILES:
        assert (
            f"{name.removesuffix('.txt')}-15.1.0" in (UCD / name).read_text(encoding="utf-8")[:40]
        )
    assert "\n# Used with Emoji Version 15.1 " in (UCD / EMOJI).read_text(encoding="utf-8")[:400]
    data = (UCD / DATA).read_text(encoding="utf-8")
    assert ";<CJK Ideograph Extension I, First>;" in data  # new in 15.1
    assert ";TODHRI LETTER A;" not in data  # new in 16.0
    assert source(UCD) == Path(ucd.__file__).read_text(encoding="utf-8")


def test_a_table_is_its_spans_ends_in() -> None:
    assert ucd.points((0x61, 0x63), (0x66, 0x66)) == frozenset("abcf")
    assert ucd.points() == frozenset()
