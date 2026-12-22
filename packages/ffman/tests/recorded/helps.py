"""What ffman says of itself: each command's help, the effects' catalogue."""

import contextlib
import io
from functools import partial
from typing import Final

from ffman.cli import main


def _said(*args: str) -> str:
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        status = main(args)
    return f"{said.getvalue()}exit {status}\n"


CASES: Final = {
    "ffman": partial(_said, "--help"),
    "convert": partial(_said, "convert", "--help"),
    "meta": partial(_said, "meta", "--help"),
    "effects-help": partial(_said, "effects", "video", "--help"),
    "effects-h": partial(_said, "effects", "-h"),
    "effects": partial(_said, "effects"),
    "effects-video": partial(_said, "effects", "video"),
    "effects-one": partial(_said, "effects", "video", "camcorder"),
}
