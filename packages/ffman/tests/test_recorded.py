"""What ffman writes for its tools is what was recorded, to the character (``tests/recorded``)."""

import pytest

from tests.recorded import KINDS, TEXTS


@pytest.mark.parametrize(
    ("kind", "case"), [(kind, case) for kind, cases in KINDS.items() for case in cases]
)
def test_the_text_is_as_recorded(kind: str, case: str) -> None:
    assert KINDS[kind][case]() == (TEXTS / kind / f"{case}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", KINDS)
def test_a_record_a_case(kind: str) -> None:
    assert {path.stem for path in (TEXTS / kind).iterdir()} == set(KINDS[kind])
