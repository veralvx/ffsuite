"""ffman's entry: the ``ffman`` command (pyproject's scripts) and ``python -m ffman``.

ffman runs its tools as POSIX does -- process groups, SIGHUP (``media/run.py``) -- so on
Windows its command line cannot even be imported: the platform is checked first, the command
line imported after.
"""

import io
import os
import signal
import sys
from pathlib import Path
from typing import Final, cast

from ffman.errors import PROG

WINDOWS: Final = f"{PROG}: error: ffman runs on Linux and macOS; on Windows, run it in WSL\n"


def main() -> int:
    """The exit status: refused on Windows, else the command line's."""
    if sys.platform == "win32":
        _ = sys.stderr.write(WINDOWS)
        return 1
    _streams()
    try:
        from ffman.cli import main as command_line  # noqa: PLC0415 -- after the check, as above

        return command_line()
    except KeyboardInterrupt:  # before the command line's own handlers: silent, as theirs
        return 128 + signal.SIGINT


def _streams() -> None:
    """Standard output and error there to write to, and a path printed as its own bytes.

    A closed one (``>&-``) is None to Python. A name that is not UTF-8 is surrogates, which
    Python before 3.15 writes to no UTF-8 locale's output.
    """
    if sys.stdout is None:  # typeshed: never None
        sys.stdout = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115 -- the process's
    if sys.stderr is None:  # typeshed: never None
        sys.stderr = Path(os.devnull).open("w", encoding="utf-8")  # noqa: SIM115 -- as above
    out = cast("io.TextIOWrapper", sys.stdout)  # the process's own: a text file
    encoding = sys.getfilesystemencoding()
    io.TextIOWrapper.reconfigure(out, encoding=encoding, errors="surrogateescape")


if __name__ == "__main__":
    sys.exit(main())
