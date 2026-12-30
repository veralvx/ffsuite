"""vfx-crt's SKILL.md, its figures of ffmpeg and ffman's crt measured again.

    python3 measure.py [FFMPEG [PYTHON]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). Needs numpy.
Prints each figure beside what the skill says of it; exit 1 if one differs.
"""

import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
PYTHON = sys.argv[2] if len(sys.argv) > 2 else sys.executable
SKILL = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
FAILED: list[str] = []


def check(name: str, measured: float, said: float, within: float = 0) -> None:
    """A figure beside the skill's."""
    good = abs(measured - said) <= within
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured:.4g} (said {said:g})")
    if not good:
        FAILED.append(name)


def run(*args: str) -> bytes:
    """What ffmpeg writes."""
    argv = [FFMPEG, "-v", "error", "-nostdin", "-y", *args]
    return subprocess.run(argv, check=True, capture_output=True).stdout


def drawn(name: str, source: str, *how: str) -> str:
    """One frame of a lavfi source, in a file."""
    _ = run("-f", "lavfi", "-i", source, "-frames:v", "1", *how, name)
    return name


def read(name: str, height: int, width: int) -> np.ndarray:
    """A file's red, green and blue, of 1."""
    held = np.frombuffer(run("-i", name, "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"), "<u2")
    return held.reshape(height, width, 3) / 65535


def floats(source: str, graph: str) -> np.ndarray:
    """A lavfi source's first frame, in floats, green first."""
    more = ("-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gbrpf32le", "-")
    return np.frombuffer(run("-f", "lavfi", "-i", source, "-vf", graph, *more), "<f4")


def shown(source: str, out: str, *more: str) -> str:
    """ffman's convert of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, "--vfx", "crt", *more, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def spot(light: float, away: np.ndarray) -> np.ndarray:
    """The skill's own line."""
    size, power = 0.13 + 0.42 * light, 2 + 2 * light
    return light * np.exp(-((np.abs(away) / size) ** power)) / (2 * size * math.gamma(1 + 1 / power))


def figures() -> None:
    """What the skill works out: the spot's size, a tube's, the softness across."""
    check("a full line's middle", float(spot(1, np.array(0.0))), 1.003, 0.001)
    for light, said in ((0, 0.09), (1, 0.32)):
        size, power = 0.13 + 0.42 * light, 2 + 2 * light
        sigma = size * math.sqrt(math.gamma(3 / power) / math.gamma(1 / power))
        check(f"sigma at {light}", sigma, said, 0.005)
    # Morrell's: a width at half the height is 2 a ln(2)^(1/p); at a full 3.5 mA, a straight line's
    half = ((0.5, 1.15, 1.7), (1, 1.62, 2.6), (2, 2.5, 3.4))
    sizes = [width / 2 / math.log(2) ** (1 / power) for _, width, power in half]
    slope, none = np.polyfit([current for current, _, _ in half], sizes, 1)
    check("Morrell's spot with no current, of a full one's", none / (none + 3.5 * slope), 0.13 / 0.55, 0.02)
    check("3 MHz's sigma, of a pitch", 0.1325 * 240 / (3 * 52.856 * 3 / 4), 0.27, 0.005)
    check("a typical gun's finest spot, of a pitch", 0.5 / 2 / math.sqrt(2 * math.log(20)) / 1.754, 0.06, 0.005)
    # a white shaped by its light under an alpha, which divided out is clipped past white
    for alpha, said in ((0.5, 0.77), (0.1, 0.53)):
        at = (np.arange(1080 * 40) + 0.5) * 240 / (1080 * 40)
        lit = sum(spot(alpha, at - line - 0.5) for line in range(-2, 243)).reshape(1080, 40).mean(1)
        check(f"a white's light left at an alpha of {alpha}", float(np.minimum(lit / alpha, 1).mean()), said, 0.005)


def gaps() -> None:
    """Each row of the skill's table, by the model and by ffman's, a video's."""
    for light, code, said in re.findall(r"^\| ([\d.]+) \((\d+)\)\s+\| ([\d.]+)\s+\|$", SKILL, re.MULTILINE):
        at = np.arange(-1.5, 1.501, 0.005)
        lit = sum(spot(float(light), at - line) for line in range(-3, 4))
        check(f"gap at {light}: the model's", float(min(1, lit[200] / lit[300])), float(said), 0.006)
        check(f"{light}'s code", 255 * float(light) ** (1 / 2.4), float(code), 0.7)
        flat = drawn("g.mkv", f"color=black:s=64x2160:d=0.1,format=gbrp16le,geq=r={int(code) * 257}:g={int(code) * 257}:b={int(code) * 257}", "-c:v", "ffv1")
        out = read(shown(flat, "go.mkv", "--video-codec", "ffv1"), 2160, 64)[:, 32, 1] ** 2.4
        kept = float(out.mean()) / (int(code) / 255) ** 2.4
        # a row is a ninth of a line: its mean, about the gap and about the middle
        near, middle = (float(lit[part].mean()) for part in (slice(200, 223), slice(289, 312)))
        rowed = min(1, near) / min(1, middle)
        check(f"gap at {light}: ffman's", float(out[900:1260].min() / out[900:1260].max()), rowed, 0.01)
        check(f"light kept at {light}", kept, 1, 0.01)


def recipe() -> None:
    """The skill's command, run as written, against ffman's."""
    script = next(b for b in re.findall(r"```sh\n(.*?)```", SKILL, re.DOTALL) if "geq" in b)
    _ = drawn("in.png", "testsrc2=s=320x1080,format=rgb24")
    script = script.replace("ffmpeg -i", f"{FFMPEG} -v error -y -i")
    _ = subprocess.run(["bash", "-euc", script], check=True)
    apart = np.abs(read("out.png", 1080, 320) - read(shown("in.png", "o.png"), 1080, 320)) * 255
    check("by hand, against ffman's: mean codes apart", float(apart.mean()), 0, 0.5)
    check("by hand, against ffman's: 99.9% within, codes", float(np.quantile(apart, 0.999)), 0, 3)


def filters() -> None:
    """What the skill says of ffmpeg's."""
    white = "color=white:s=16x16:d=0.1,format=gbrp16le"
    wide = run("-f", "lavfi", "-i", f"{white},lutrgb=r=val:g=val:b=val", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gbrp16le", "-")
    check("lutrgb: white", float(np.frombuffer(wide, "<u2").max()), 65280)
    line = "zscale=transferin=smpte2084:transfer=linear,format=gbrpf32le"
    coded = "color=black:s=16x16:d=0.1,format=gbrp16le,geq=r={0}:g={0}:b={0}"
    check("PQ's white in light", float(floats(coded.format("65535*0.58069"), line).max()), 2.03, 0.01)
    check("PQ's peak in light", float(floats(coded.format("65535"), line).max()), 100, 0.01)
    summed = f"{line},split[a][b];[a][b]blend=all_mode=addition,format=gbrpf32le"
    check("addition of two whites", float(floats(coded.format("65535*0.58069"), summed).max()), 1)
    dim = "color=black:s=16x16:d=0.1,format=gbrpf32le,geq=r=0.001:g=0.001:b=0.001,format=gbrpf32le"
    raised = ",zscale=h=32:filter=point,geq=" + ":".join(f"{plane}={plane}(X\\,Y)*200" for plane in "rgb")
    said, unsaid = (float(floats(f"{dim}{raised}{more},format=gbrp", "null").max()) for more in (",format=gbrpf32le", ""))
    check("geq with its format stated, then 8 bits", said, 0.2, 0.004)
    check("geq with none stated", unsaid, 0)


def rounded() -> None:
    """A code as a float, made 8 bits."""
    for said, given in (("n/255", 1), ("n*256/65535", 0)):
        value = "X/255" if given else "X*256/65535"
        source = f"color=black:s=256x4:d=0.1,format=gbrpf32le,geq=r={value}:g={value}:b={value},format=gbrpf32le"
        out = run("-f", "lavfi", "-i", source, "-vf", "format=gbrp", "-frames:v", "1", "-f", "rawvideo", "-")
        off = np.frombuffer(out, np.uint8)[:256].astype(int) - np.arange(256)
        check(f"{said}: codes off below 126", int(np.abs(off[:126]).max()), 0)
        check(f"{said}: from 126 to 254", float(off[126:255].mean()), given)


def hidden() -> None:
    """White hidden about a red shape."""
    inside = "between(X,60,195)*between(Y,121,358)"
    source = f"color=black:s=256x480,format=rgba,geq=r=255:g='255*(1-{inside})':b='255*(1-{inside})':a='255*{inside}'"
    out = shown(drawn("c.png", source), "co.png")
    seen = np.frombuffer(run("-i", out, "-f", "rawvideo", "-pix_fmt", "rgba", "-"), np.uint8).reshape(-1, 4)
    check("hidden white seen in a red shape", int(seen[seen[:, 3] > 0][:, 1:3].max()), 0)


def main() -> None:
    """Every measurement, in a directory of its own."""
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        for part in (figures, gaps, recipe, filters, rounded, hidden):
            print(f"{part.__name__}:")
            part()
        os.chdir("/")
    if FAILED:
        sys.exit(f"{len(FAILED)} differ: {', '.join(FAILED)}")


if __name__ == "__main__":
    main()
