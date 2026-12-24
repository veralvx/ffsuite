"""``python -m timed run``: mutmut, without its timer (3.10.0's ``workers/timeout.py``).

That timer signals a worker's process number when its time is up, and is never cancelled: the
worker long done, the number may be another process's -- another mutant's worker, "timed out" after
18 s of its 585, or a tool a test runs. An endless loop is ended by the CPU limit mutmut sets each
worker too, which the kernel holds, and a test that waits by pytest-timeout (``_run``).
"""

import runpy
from typing import Final
from unittest import mock

TIMER: Final = "mutmut.workers.isolation.register_timeout"  # gone in another version: refused


def untimed(pid: int, timeout_s: float) -> None:
    """``register_timeout``, registering none."""
    del pid, timeout_s


def main() -> None:
    """mutmut's command line."""
    with mock.patch(TIMER, untimed):
        _ = runpy.run_module("mutmut", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
