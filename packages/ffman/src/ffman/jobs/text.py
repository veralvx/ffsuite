"""A text file a job writes, a metadata file or subtitles: its notes told, its text whole."""

from collections.abc import Iterable
from pathlib import Path

from ffman.media.paths import partial_output
from ffman.media.run import Runner, note, put


def tell(notes: Iterable[str]) -> None:
    """Each note, on stderr."""
    for line in notes:
        note(line)


def write_text(text: str, target: Path, runner: Runner) -> None:
    """``text`` written through a partial file, in UTF-8, and its path printed.

    Under --dry-run nothing is written.
    """
    if runner.dry_run:
        return
    with partial_output(target) as partial:
        try:
            _ = partial.write_bytes(text.encode())
        except OSError as error:  # a write names no file (a disk full)
            raise OSError(error.errno, error.strerror, str(target)) from error
    put(str(target))
