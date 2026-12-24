"""A pytest plugin: each run's temporary folders under a root of its own (PYTEST_DONT_REWRITE).

mutmut runs pytest in many processes at once, and pytest prunes the old folders of the one root they
would share: two at it warn, an error (``filterwarnings``) after the tests, the mutant's verdict
lost -- 1 to 5 of ffman's 11,318 a run. Its retention options do not part them: a policy of ``none``
prunes folders in use.
"""

import os
import shutil
import tempfile
from typing import Final

import pytest

_ROOT: Final = "PYTEST_DEBUG_TEMPROOT"  # where pytest makes its folders, as it documents
_held: Final[list[tuple[str, str | None]]] = []  # each root made, and what it stood in for


@pytest.hookimpl(tryfirst=True)  # before what may fail: each unconfigure has its own to undo
def pytest_configure() -> None:
    """A new root, in the one given."""
    given = os.environ.get(_ROOT)
    made = tempfile.mkdtemp(dir=given)
    _held.append((made, given))
    os.environ[_ROOT] = made


def pytest_unconfigure() -> None:
    """The root gone, the one given back."""
    made, given = _held.pop()
    shutil.rmtree(made, ignore_errors=True)
    if given is None:
        del os.environ[_ROOT]
    else:
        os.environ[_ROOT] = given
