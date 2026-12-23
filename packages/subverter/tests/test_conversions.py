"""Every conversion is what was recorded, to the character (``subverter_support.conversions``)."""

import pytest
from subverter_support.conversions import FILES, TEXTS, converted


@pytest.mark.parametrize("source", FILES)
def test_a_files_conversions_are_as_recorded(source: str) -> None:
    assert converted(source) == (TEXTS / f"{source}.txt").read_text(encoding="utf-8")


def test_a_record_a_source() -> None:
    assert {path.stem for path in TEXTS.iterdir()} == FILES.keys()
