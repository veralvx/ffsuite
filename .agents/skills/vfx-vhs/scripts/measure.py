"""vfx-vhs's SKILL.md: its table worked out, its command run as written, and ffman's tape measured.

    python3 measure.py [FFMPEG [PYTHON]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). Needs numpy.
Prints each figure beside what the skill says of it; exit 1 if one differs.
"""

import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
PYTHON = sys.argv[2] if len(sys.argv) > 2 else sys.executable
SKILL = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
LINE = 63.556 - 1.5 - 9.2  # us
MHZ = LINE * 3 / 4  # cycles a picture height
HALF = math.sqrt(0.5)
W, H = 1440, 1080
FAILED: list[str] = []


def check(name: str, measured: float, said: float, within: float) -> None:
    """A figure beside the skill's."""
    good = abs(measured - said) <= within
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured:.4g} (said {said:.4g}, within {within:.3g})")
    if not good:
        FAILED.append(name)


def run(*args: str) -> bytes:
    """Its stdout; it must succeed."""
    done = subprocess.run(args, capture_output=True, check=False)
    if done.returncode:
        sys.exit(f"{shlex.join(args)}\n{done.stderr.decode()}")
    return done.stdout


def ffmpeg(*args: str) -> bytes:
    return run(FFMPEG, "-v", "error", "-y", *args)


def still(name: str, picture: str, *codec: str) -> None:
    """Four frames of a geq's ``picture``."""
    source = f"color=gray:s={W}x{H}:r=10:d=0.4,format=yuv444p,geq={picture}"
    ffmpeg("-f", "lavfi", "-i", source, *(codec or ("-c:v", "ffv1")), name)


def planes(name: str) -> np.ndarray:
    """Its frames: Y, Cb and Cr, of 8 bits."""
    whole = ffmpeg("-i", name, "-pix_fmt", "yuv444p16le", "-f", "rawvideo", "-")
    return np.frombuffer(whole, "<u2").reshape(-1, 3, H, W) / 256


def ours() -> np.ndarray:
    run(PYTHON, "-m", "ffman", "convert", "-i", "in.mkv", "--vfx", "vhs", "-o", "o.mkv", "-y")
    return planes("o.mkv")


def written() -> np.ndarray:
    """The skill's command, as written but its codecs, which would blur the measure."""
    block = re.findall(r"```sh\n(.*?)```", SKILL, re.DOTALL)[0]
    for old, new in (
        ("ffmpeg -i in.mp4", f"{shlex.quote(FFMPEG)} -v error -y -i in.mkv"),
        (",format=yuv420p", ""),
        ("-c:a copy out.mp4", "-c:v ffv1 w.mkv"),
    ):
        assert block.count(old) == 1, old
        block = block.replace(old, new)
    run("sh", "-ec", block)
    return planes("w.mkv")


def kept(line: np.ndarray, cycles: float) -> float:
    """What is left of a sine of 60, its cycles a pixel."""
    first = len(line) // 8
    count = round(math.floor(len(line) * 5 / 8 * cycles) / cycles)
    x = np.arange(first, first + count)
    return 2 * abs((line[x] * np.exp(-2j * np.pi * x * cycles)).mean()) / 60


def figures() -> None:
    """The tables, from the format's numbers."""
    check("a line's picture, us", LINE, 52.856, 1e-9)
    check("cycles a height, 1 MHz", MHZ, 39.64, 0.005)
    check("lines at 3 MHz", 2 * LINE * 3 * 3 / 4, 238, 0.5)
    one = math.sqrt(math.log(2)) / (2 * math.pi)
    for cycles, share, at in ((2 * MHZ, 598, 1.81), (240, 1811, 0.60), (0.4 * MHZ, 120, 9.03), (60, 453, 2.39)):
        check(f"{cycles:.1f} cycles: the height over", cycles / one, share, 0.6)
        check(f"{cycles:.1f} cycles: sigma at 1080", one * 1080 / cycles, at, 0.006)
    w = np.arange(4096) * 2 * np.pi / 4096

    def left(across: float, down: float) -> float:
        each = [((1 + s * s / 6 * (1 - np.cos(w))) ** -12).mean() for s in (across, down)]
        return math.sqrt(each[0] * each[1])

    check("the light's noise left", left(1.14, 0.66), 0.38, 0.005)
    check("the colour's noise left", left(9.16, 2.43), 0.062, 0.0005)
    white = math.sqrt((99**2 - 1) / 12)
    check("the light's gain", 219 / 10 ** (43 / 20) / white / left(1.14, 0.66), 0.144, 0.001)
    check("the colour's gain", 224 / 10 ** (40 / 20) / white / left(9.16, 2.43), 1.26, 0.01)


def tape(name: str, made) -> None:  # noqa: ANN001
    """One of the two, measured."""
    for plane, mhz in ((0, 2), (1, 0.4)):
        cycles = mhz * MHZ / H
        wave = f"128+60*sin(2*PI*X*{cycles})"
        still("in.mkv", f"lum='{wave}':cb=128:cr=128" if plane == 0 else f"lum=128:cb='{wave}':cr=128")
        line = made()[:, plane, :800].mean((0, 1))
        check(f"{name}: left at {mhz} MHz", kept(line, cycles), HALF, 0.02)
    still("in.mkv", "lum=16:cb=128:cr=240")
    flat = made()[:, :, 100:1000, 300:-300]
    check(f"{name}: the light's noise", flat[:, 0].std(), 1.55, 0.1)
    check(f"{name}: the colour's noise", flat[:, 1:].std((0, 2, 3)).mean(), 2.24, 0.35)
    for plane, level in enumerate((16, 128, 240)):
        check(f"{name}: plane {plane}'s level", flat[:, plane].mean(), level, 1.2)


def switched() -> None:
    """The foot of ffman's: how far right an edge has moved, in samples of 13.5 MHz."""
    still("in.mkv", "lum='if(lt(X,W/2),40,200)':cb=128:cr=128")
    rows = ours()[:, 0].mean(0)
    late = [(int(np.argmax(rows[y] > 120)) - W // 2) * LINE * 13.5 / W for y in (1060, 1066, 1070, 1075)]
    for row, by, said in zip((1060, 1066, 1070, 1075), late, (0, 76, 50, 34), strict=True):
        check(f"ffman: row {row} late", by, said, 1.5)


def clipped() -> None:
    """Noise drawn on the picture, at the strength the colour needs at 2160 lines."""
    drawn = "noise=c2s=99:c2f=t+u,noise=c2s=99:c2f=t+u,noise=c2s=99:c2f=t+u,noise=c2s=99:c2f=t+u"
    still("in.mkv", "lum=81:cb=90:cr=240")
    ffmpeg("-i", "in.mkv", "-vf", drawn, "-c:v", "ffv1", "o.mkv")
    level = planes("o.mkv")[:, 2].mean()
    print(f"{'ok  ' if level < 220 else 'DIFF'} noise on the picture: Cr 240 comes out {level:.0f}")
    if level >= 220:
        FAILED.append("clipped")


def alpha() -> None:
    """chromashift's."""
    ffmpeg("-f", "lavfi", "-i", "color=red@0.5:s=64x64,format=yuva444p16le", "-vf",
           "chromashift=cbh=2", "-frames:v", "1", "-c:v", "ffv1", "a.mkv")
    whole = ffmpeg("-i", "a.mkv", "-vf", "extractplanes=a", "-f", "rawvideo", "-")
    check("chromashift's alpha of a half", int(np.frombuffer(whole, "<u2").max()), 0, 0)


def main() -> None:
    with tempfile.TemporaryDirectory() as held:
        os.chdir(held)
        figures()
        tape("as written", written)
        tape("ffman", ours)
        switched()
        clipped()
        alpha()
        os.chdir("/")
    sys.exit(f"differ: {', '.join(FAILED)}" if FAILED else 0)


if __name__ == "__main__":
    main()
