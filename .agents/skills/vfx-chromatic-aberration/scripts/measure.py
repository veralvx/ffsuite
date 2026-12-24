"""vfx-chromatic-aberration's SKILL.md, its figures of ffmpeg and of ffman measured again.

    python3 measure.py [FFMPEG [PYTHON]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). Needs numpy.
Prints each figure beside what the skill says of it; exit 1 if one differs.
"""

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
SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"
SOFT = 3  # a spot's sigma, px
FAILED: list[str] = []


def check(name: str, measured: float, said: float, within: float = 0) -> None:
    """A figure beside the skill's."""
    good = abs(measured - said) <= within
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured:.4g} (said {said:g})")
    if not good:
        FAILED.append(name)


def drawn(name: str, source: str, *how: str) -> str:
    """One frame of a lavfi source, in a file."""
    argv = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, "-frames:v", "1", *how, name]
    _ = subprocess.run(argv, check=True)
    return name


def light(name: str, width: int, height: int, *how: str) -> np.ndarray:
    """A file's first frame, red, green and blue, as sRGB's light."""
    argv = [FFMPEG, "-v", "error", "-i", name, *how, "-frames:v", "1", "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", "gbrp16le", "-"], capture_output=True, check=True)
    coded = np.frombuffer(out.stdout, "<u2").reshape(3, height, width)[[2, 0, 1]] / 65535
    return np.where(coded <= 0.04045, coded / 12.92, ((coded + 0.055) / 1.055) ** 2.4)


def aberrated(source: str, out: str, px: str = "") -> str:
    """ffman's ``--vfx chromatic-aberration`` of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    spec = f"chromatic-aberration{px and ':'}{px}"
    argv = [PYTHON, "-c", code, "convert", "-i", source, "--vfx", spec, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def spot(name: str, width: int, height: int, x: float, y: float) -> str:
    """A soft white spot at ``x``, ``y``."""
    bell = f"exp(-((X+0.5-{x})^2+(Y+0.5-{y})^2)/{2 * SOFT**2})"
    code = f"65535*if(lte({bell},0.0031308),12.92*{bell},1.055*pow({bell},1/2.4)-0.055)"
    planes = ":".join(f"{c}='{code}'" for c in "rgb")
    return drawn(name, f"nullsrc=s={width}x{height},format=gbrp16le,geq={planes}")


def shifts(lit: np.ndarray) -> list[tuple[float, float]]:
    """How far green's and blue's centroids are from red's, across and down."""
    height, width = lit.shape[1:]
    across, down = np.arange(width), np.arange(height)[:, None]
    at = [(np.sum(p * across) / np.sum(p), np.sum(p * down) / np.sum(p)) for p in lit]
    return [(float(x - at[0][0]), float(y - at[0][1])) for x, y in at[1:]]


def strengths() -> None:
    """The table's own: the share of the distance from the centre."""
    source = spot("s.png", 1920, 1080, 1440, 810)  # 480 px across from the centre, 270 down
    for px, share in (("1", 0.10), ("", 0.83)):
        (_, green_down), (across, down) = shifts(light(aberrated(source, "o.png", px), 1920, 1080))
        name = f"ffman, {px or 'auto'} at 1080 lines"
        check(f"{name}: blue across, % of the distance", 100 * across / 480, share, 0.006)
        check(f"{name}: blue down, %", 100 * down / 270, share, 0.006)
        check(f"{name}: green down, %", 100 * green_down / 270, share / 2, 0.006)
    source = spot("t.png", 1080, 1920, 810, 1440)
    (_, down) = shifts(light(aberrated(source, "o.png"), 1080, 1920))[1]
    check("ffman, auto, turned: blue down, %", 100 * down / 480, 0.83, 0.006)
    source = spot("c.png", 320, 180, 160, 90)
    moved = np.abs(shifts(light(aberrated(source, "o.png", "3"), 320, 180))).max()
    check("ffman at the centre, px", float(moved), 0, 0.002)


def by_hand() -> None:
    """The graph of the skill, run as written; and what whole pixels leave out."""
    clip = drawn("in.mp4", "testsrc=s=1920x1080:d=0.08", "-pix_fmt", "yuv420p")
    command = re.search(r"```sh\n(.*?)```", SKILL.read_text(), re.S)
    assert command is not None
    argv = shlex.split(command[1].replace("\\\n", ""), comments=True)
    ran = subprocess.run([FFMPEG, "-v", "error", "-nostdin", *argv[1:]], check=False)
    check(f"the command as written, of an untagged {clip}: its exit", ran.returncode, 0)
    graph = re.search(r'-filter_complex "(.*?)format=yuv420p\[v\]"', SKILL.read_text(), re.S)
    assert graph is not None
    whole = graph[1].replace("\\\n", "").replace("bt709", "iec61966-2-1")
    source = spot("s.png", 1920, 1080, 1440, 810)
    argv = [FFMPEG, "-v", "error", "-y", "-i", source, "-filter_complex", f"{whole}null[v]"]
    _ = subprocess.run([*argv, "-map", "[v]", "-frames:v", "1", "h.png"], check=True)
    green, blue = shifts(light("h.png", 1920, 1080))
    check("by hand: green at the sides, px", green[0] * 2, 1, 0.002)
    check("by hand: blue at the sides, px", blue[0] * 2, 2, 0.002)
    check("by hand: blue at the top, px", blue[1] * 2, 2 * 9 / 16, 0.002)
    small = spot("m.png", 320, 180, 240, 135)
    lit = light(small, 320, 180, "-vf", "scale=322:180:flags=bicubic,crop=320:180")
    height = np.arange(180)[:, None]
    was = np.sum(light(small, 320, 180)[1] * height) / np.sum(light(small, 320, 180)[1])
    check("scaled to 322x180: down, px", float(np.sum(lit[1] * height) / np.sum(lit[1]) - was), 0, 0.002)
    asked = light(aberrated(small, "o.png", "1"), 320, 180)[1]
    check("ffman's: down, px", float(np.sum(asked * height) / np.sum(asked) - was), 0.14, 0.002)
    middle = spot("c.png", 320, 180, 160, 90)
    red = shifts(light(middle, 320, 180, "-vf", "format=gbrp16le,rgbashift=rh=6:edge=smear"))
    check("rgbashift at the centre, px", -red[0][0], 6, 0.01)


def joined() -> None:
    """What ffman's graph asks of ``zscale`` and ``blend``: the kernel, the SAR, every frame."""
    source = drawn("k.png", "color=black:s=16x4,format=gray16le,geq=lum=65535*eq(X\\,8)")
    grown = "zscale=32:8:filter=bicubic"
    was, *others = (
        light(source, 32, 8, "-vf", f"{grown}{more}")
        for more in ("", ":param_a=0:param_b=0.5", ":param_a=0.3333:param_b=0.3333")
    )
    check("zscale's bicubic is Catmull-Rom's", float(np.abs(was - others[0]).max()), 0)
    check("and not Mitchell's", float(np.abs(was - others[1]).max() > 0), 1)
    clip = ("-t", "0.2", "-frames:v", "5", "-c:v", "ffv1")
    held = drawn("v.mkv", "testsrc2=s=64x48:r=25,format=gbrp,setsar=4/3", *clip)
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    asked = ("--vfx", "chromatic-aberration", "--video-codec", "ffv1", "-o", "o.mkv", "-y")
    argv = [PYTHON, "-c", code, "convert", "-i", held, *asked]
    _ = subprocess.run(argv, check=True, capture_output=True)
    seen = [FFMPEG, "-i", "o.mkv", "-vf", "showinfo", "-f", "null", "-"]
    told = subprocess.run(seen, check=True, capture_output=True, text=True).stderr
    check("a clip's frames, of its own SAR", len(re.findall(r" n: *\d+ .*sar:4/3 ", told)), 5)


def lines() -> None:
    """A pixel wide: their light, moved as codes and as light."""
    source = drawn("l.png", "color=black:s=640x360,format=gray,geq=lum=255*eq(mod(X\\,20)\\,10)")
    was = light(source, 640, 360)[1][:, 100:540].mean()
    codes = "format=gray,scale=644:362:flags=bicubic,crop=640:360"
    as_codes = light(source, 640, 360, "-vf", codes)[1][:, 100:540].mean() / was
    as_light = light(aberrated(source, "o.png", "3"), 640, 360)[1][:, 100:540].mean() / was
    check("lines' light, moved as codes", float(as_codes), 0.8, 0.02)
    check("lines' light, ffman's", float(as_light), 1.1, 0.02)


def clear() -> None:
    """The colour hidden around a square, and its fringes' alpha."""
    where = "between(X,140,169)*between(Y,80,119)"
    each = f"r='128*{where}':g=128:b='128*{where}':a='255*{where}'"
    source = drawn("a.png", f"color=black:s=200x200,format=rgba,geq={each}")
    argv = [FFMPEG, "-v", "error", "-i", aberrated(source, "o.png", "8"), "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", "rgba", "-"], capture_output=True, check=True).stdout
    row = np.frombuffer(out, np.uint8).reshape(200, 200, 4)[100].astype(int)
    check("clear: green hidden, at the inner edge", row[140, 1], 0)
    check("clear: red's own there", row[140, 0], 128)
    check("clear: the outer fringe's alpha", row[173, 3], 255)
    check("clear: past the fringe", row[177, 3], 0)


def main() -> None:
    """Every figure, in a folder of its own."""
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        for part in (strengths, by_hand, joined, lines, clear):
            part()
        os.chdir("/")
    if FAILED:
        sys.exit(f"{len(FAILED)} differ: {', '.join(FAILED)}")


if __name__ == "__main__":
    main()
