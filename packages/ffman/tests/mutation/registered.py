"""A pytest plugin: Hypothesis's own random numbers registered as each run starts.

mutmut runs pytest once, hides every object from the garbage collector (``gc.freeze``), then forks a
worker a mutant. Registered only there, at a worker's first property, they have nothing Hypothesis
can see holding them, and it warns: an error (``filterwarnings``), so that property failed and every
mutant it reached counted as killed -- 59 of the packages' 60, no mutant asked for. mutmut's own run
registers them first, and each worker has them. A plugin, for Hypothesis imported before pytest is
another warning.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st


@given(st.none())
def drawn(_none: None) -> None:
    """A property run: Hypothesis registers its numbers at a process's first."""


@pytest.hookimpl(trylast=True)  # Hypothesis refuses one before its own plugin has started
def pytest_sessionstart() -> None:
    """The first property, before any test's."""
    drawn()
