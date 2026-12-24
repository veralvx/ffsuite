"""vfx-halation's SKILL.md, its figures worked out and measured again.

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
SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"
BASE, INDEX = 0.125, 1.48  # mm; acetate's
FAILED: list[str] = []


def check(name: str, measured: float, said: float, within: float = 0) -> None:
    """A figure beside the skill's."""
    good = abs(measured - said) <= within
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured:.4g} (said {said:g})")
    if not good:
        FAILED.append(name)


def reflected(angle: np.ndarray) -> np.ndarray:
    """Fresnel's reflectance from the base to air, of light of no polarization."""
    out = np.minimum(INDEX * np.sin(angle), 1)
    inside, outside = np.cos(angle), np.sqrt(1 - out**2)
    across = ((INDEX * inside - outside) / (INDEX * inside + outside)) ** 2
    along = ((inside - INDEX * outside) / (inside + INDEX * outside)) ** 2
    return np.where(out >= 1, 1, (across + along) / 2)


def nearest(law: np.ndarray, radii: np.ndarray) -> tuple[float, float, float]:
    """What comes back by ``law``, and the Gaussian nearest to it along an edge: sigma, most off."""
    each = 2 * math.pi * radii * law * reflected(np.arctan(radii / (2 * BASE)))
    each *= np.gradient(radii)
    total = float(np.sum(each))
    past = np.linspace(0, 2, 81)  # mm into the dark from an edge
    sides = [np.arccos(np.minimum(x / radii, 1)) * (radii > x) for x in past]
    edge = np.array([np.sum(each * side) for side in sides]) / (math.pi * total)

    def gaussian(sigma: float) -> np.ndarray:
        return np.array([math.erfc(x / sigma / math.sqrt(2)) / 2 for x in past])

    sigmas = np.linspace(0.1, 0.9, 161)
    best = float(min(sigmas, key=lambda s: float(np.sum((gaussian(s) - edge) ** 2))))
    return total, best, float(np.abs(gaussian(best) - edge).max())


def spread() -> None:
    """The law, for light scattered as by a matt surface, and evenly every way."""
    check("the ring's radius, mm", 2 * BASE / math.sqrt(INDEX**2 - 1), 0.23, 0.002)
    radii = np.geomspace(1e-4, 60, 60000)
    far = radii**2 + 4 * BASE**2
    total, best, off = nearest(4 * BASE**2 / math.pi / far**2, radii)
    check("what comes back of the base's light, %", 100 * total, 58, 0.5)
    check("the nearest Gaussian's sigma, mm", best, 0.385, 0.0026)
    check("its most from the law", off, 0.022, 0.001)
    for film, height, share in (("Super 35", 14, 36), ("Academy", 16, 42), ("Super 16", 7.04, 18)):
        check(f"{film}: the picture's height in sigmas", height / best, share, 0.5)
    _, best, _ = nearest(BASE / math.pi / far**1.5, radii)
    check("scattered evenly, the Gaussian's sigma, mm", best, 0.71, 0.01)


def drawn(name: str, source: str, *how: str) -> str:
    """One frame of a lavfi source, in a file."""
    argv = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, "-frames:v", "1", *how, name]
    _ = subprocess.run(argv, check=True)
    return name


def pixels(name: str, width: int, height: int, *how: str) -> np.ndarray:
    """A file's first frame, red, green, blue and alpha."""
    argv = [FFMPEG, "-v", "error", "-i", name, *how, "-frames:v", "1", "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", "rgba", "-"], capture_output=True, check=True)
    return np.frombuffer(out.stdout, np.uint8).reshape(height, width, 4).astype(int)


def halated(source: str, out: str) -> str:
    """ffman's ``--vfx halation`` of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, "--vfx", "halation", "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def box(name: str, colour: str) -> str:
    """A light of 400 px on black, 1920x1080, its right edge at x = 1160."""
    light = f"drawbox=760:340:400:400:{colour}:fill"
    return drawn(name, f"color=black:s=1920x1080,format=rgb24,{light}")


def glow() -> None:
    """Beside a light, ffman's and the skill's graph's; on an even area, none."""
    source = box("w.png", "white")
    red, green, blue, _ = pixels(halated(source, "o.png"), 1920, 1080)[540, 1161]
    check("just outside a white light: red's code", red, 53, 1)
    check("green's", green, 24, 1)
    check("blue's", blue, 0)
    clip = drawn("in.mp4", "testsrc=s=1920x1080:d=0.08", "-pix_fmt", "yuv420p")
    command = re.search(r"```sh\n(.*?)```", SKILL.read_text(), re.S)
    assert command is not None
    argv = shlex.split(command[1].replace("\\\n", ""), comments=True)
    ran = subprocess.run([FFMPEG, "-v", "error", "-nostdin", *argv[1:]], check=False)
    check(f"the command as written, of an untagged {clip}: its exit", ran.returncode, 0)
    text = SKILL.read_text()
    graph = re.search(r'-filter_complex "(.*?),format=yuv420p\[v\]"', text, re.S)
    assert graph is not None
    whole = graph[1].replace("\\\n", "").replace("bt709", "iec61966-2-1")
    argv = [FFMPEG, "-v", "error", "-y", "-i", source, "-filter_complex", f"{whole},format=rgb24[v]"]
    _ = subprocess.run([*argv, "-map", "[v]", "-frames:v", "1", "h.png"], check=True)
    off = np.abs(pixels("h.png", 1920, 1080) - pixels("o.png", 1920, 1080)).max()
    check("the skill's graph from ffman's, codes", float(off), 0, 1)
    for colour, at, said in (("red", 0, 53), ("blue", 2, 0), ("lime", 1, 24)):
        beside = pixels(halated(box("c.png", colour), "o.png"), 1920, 1080)[540, 1161]
        check(f"outside a {colour} light: its own glow", beside[at], said, 1)
        check(f"outside a {colour} light: the others'", sum(beside[:3]) - beside[at], 0)
    for grey in (128, 216):
        flat = drawn("f.png", f"color=0x{grey:02x}{grey:02x}{grey:02x}:s=64x64,format=rgb24")
        off = np.abs(pixels(flat, 64, 64) - pixels(halated(flat, "o.png"), 64, 64)).max()
        check(f"a flat grey of {grey}, off", float(off), 0)


def mistakes() -> None:
    """A threshold and a tint, screened; and a screen in 16 bits."""
    flat = drawn("f.png", "color=0xd8d8d8:s=64x64,format=rgb24")
    recipe = (
        "format=gbrp,split[a][b];[b]format=gray,lut=c0=clip((val-179)*255/76\\,0\\,255),"
        "gblur=sigma=2:steps=3,format=gbrp,colorchannelmixer=gg=0.35:bb=0.12[c];"
        "[a][c]blend=all_mode=screen:all_opacity=0.6"
    )
    for name, code, said in zip("rgb", pixels(flat, 64, 64, "-vf", recipe)[32, 32], (227, 220, 217)):
        check(f"a threshold and a tint, a grey of 216: {name}", code, said)
    dark = drawn("d.png", "color=black:s=64x64,format=rgb24")
    deep = "format=gbrp16le,split[a][b];[a][b]blend=all_mode=screen:all_opacity=0.6"
    grey = pixels(dark, 64, 64, "-vf", deep)[32, 32, 0]
    check("black screened in 16 bits, a code of 255", float(grey), 153, 1)  # 39322 of 65535, rounded up


def clear() -> None:
    """A transparent shape's glow, and a light hidden beside a black one."""
    half = "a='255*lt(X,320)'"
    white = drawn("w.png", f"color=black:s=640x360,format=rgba,geq=r=255:g=255:b=255:{half}")
    row = pixels(halated(white, "o.png"), 640, 360)[180]
    check("the shape is as opaque as it was", row[:320, 3].min(), 255)
    check("its glow's alpha, just outside", row[320, 3], 9, 1)
    hidden = ":".join(f"{c}='255*gte(X,320)'" for c in "rgb")
    black = drawn("b.png", f"color=black:s=640x360,format=rgba,geq={hidden}:{half}")
    solid = drawn("s.png", f"color=black:s=640x360,format=rgba,geq=r=0:g=0:b=0:{half}")
    check("a black shape's rim", pixels(halated(solid, "o.png"), 640, 360)[180, 320:, 3].max(), 0)
    check("a hidden light's glow", pixels(halated(black, "o.png"), 640, 360)[180, :320, :3].max(), 0)


def main() -> int:
    """Each figure; 1 if one differs."""
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        for measure in (spread, glow, mistakes, clear):
            measure()
        os.chdir("/")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
