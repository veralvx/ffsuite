"""vfx-pixelate's SKILL.md, its figures of pixelize, geq and ffman's mosaic measured again.

    python3 measure.py [FFMPEG [PYTHON]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). Needs numpy.
Prints each figure beside what the skill says of it; exit 1 if one differs.
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
PYTHON = sys.argv[2] if len(sys.argv) > 2 else sys.executable
SKILL = Path(__file__).resolve().parent.parent / "SKILL.md"
FFV1 = ("--video-codec", "ffv1")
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


def read(name: str, pix_fmt: str, shape: tuple[int, ...], graph: str = "null") -> np.ndarray:
    """A file's first frame, through a filtergraph."""
    kind = np.dtype("<f4") if "f32" in pix_fmt else np.dtype("<u2") if pix_fmt.endswith("16le") else np.dtype(np.uint8)
    argv = [FFMPEG, "-v", "error", "-i", name, "-vf", graph, "-frames:v", "1", "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", pix_fmt, "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, kind)[: int(np.prod(shape))].reshape(shape).astype(float)


def mosaic(source: str, out: str, *asked: str) -> str:
    """ffman's ``--vfx pixelate`` of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, "--vfx", *asked, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def width(row: np.ndarray) -> int:
    """The second block's columns, in a row that rises."""
    edges = np.flatnonzero(np.diff(row))
    return int(edges[1] - edges[0])


def lit(codes: np.ndarray | float) -> np.ndarray:
    """sRGB's light, of codes from 0 to 1."""
    codes = np.asarray(codes, float)
    return np.where(codes <= 0.04045, codes / 12.92, ((codes + 0.055) / 1.055) ** 2.4)


def pixelize() -> None:
    """The filter: its odd blocks, its truncation, its mean of codes, its formats."""
    ramp = drawn("ramp.mkv", "color=black:s=256x64,format=yuv444p,geq=lum=X:cb=128:cr=128", "-c:v", "ffv1")
    for pix_fmt, asked, seen in (("yuv420p", 3, 2), ("yuv420p", 9, 8), ("yuv422p", 9, 8), ("yuv444p", 9, 9), ("gbrp", 9, 9)):
        graph = f"format={pix_fmt},pixelize=w={asked}:h={asked}"
        check(f"{pix_fmt}, a block of {asked}: its columns", width(read(ramp, "gray", (64, 256), graph)[0]), seen)
    two = drawn("two.png", "color=black:s=16x16,format=gray,geq=lum='if(X+Y\\,128\\,127)'")
    check("a mean of 127.996, truncated", read(two, "gray", (16, 16), "pixelize=w=16:h=16")[0, 0], 127)
    chequer = drawn("chequer.png", "color=black:s=64x64,format=gray,geq=lum='255*mod(X+Y\\,2)'")
    code = read(chequer, "gray", (64, 64), "pixelize=w=16:h=16")[0, 0] / 255
    check("a chequerboard's light kept, sRGB, truncated", float(lit(code)) / 0.5, 0.42, 0.005)
    check("and exact", float(lit(0.5)) / 0.5, 0.43, 0.005)
    check("and at a display's 2.4", code**2.4 / 0.5, 0.38, 0.006)
    lone = drawn("lone.png", "color=black:s=16x16,format=gray,geq=lum='if(X+Y\\,0\\,200)'")
    spread = read(lone, "gray", (16, 16), "pixelize=w=16:h=16:mode=max")
    check("mode=max: one pixel's sample over its block, at least", float(spread.min()), 200)
    for size, taken in ((1024, 1), (1025, 0)):
        argv = [FFMPEG, "-v", "quiet", "-i", chequer, "-vf", f"pixelize=w={size}", "-f", "null", "-"]
        check(f"a block of {size} taken", float(subprocess.run(argv).returncode == 0), taken)
    log = subprocess.run([FFMPEG, "-hide_banner", "-v", "debug", "-i", chequer, "-vf", "format=gbrpf32le,pixelize", "-f", "null", "-"], capture_output=True, text=True).stderr
    check("floats converted before it", float("gbrpf32le -> " in log or bool(re.search(r"fmt:gbrpf32le.*-> .*fmt:gbrp16le", log))), 1)


def geq() -> None:
    """``psum``: a sum from the corner, mirrored past the edge; floats not clamped."""
    row = "format=grayf32le,geq=lum="
    held = drawn("four.png", "color=black:s=4x1,format=gray,geq=lum='255*eq(X\\,3)'")
    for x, seen in ((2, 0), (3, 1), (4, 2)):  # past the edge its last pixel is met again
        check(f"psum at {x} of a line of 4, its last lit", read(held, "grayf32le", (1, 4), f"{row}'psum({x}\\,0)'")[0, 0], seen, 1e-6)
    check("a float past 1 kept", read(held, "grayf32le", (1, 4), f"{row}'100*p(X\\,Y)'")[0, 3], 100, 1e-4)


def light() -> None:
    """ffman's: light kept, the darkest codes apart, HDR's light."""
    out = read(mosaic("chequer.png", "o.png", "pixelate:16"), "gray", (64, 64)) / 255
    check("ffman: a chequerboard's light, of 0.5", float(lit(out[0, 0])), 0.5, 0.005)
    steps = drawn("steps.mkv", "color=black:s=640x16,format=gray10le,geq=lum='trunc(X/16)'", "-c:v", "ffv1")
    before, after = (read(name, "gray16le", (16, 640)) for name in (steps, mosaic(steps, "o.mkv", "pixelate:16", *FFV1)))
    check("ffman: the first forty 10-bit codes, any changed", float(np.abs(before - after).max()), 0)
    dark = drawn("dark.mkv", "color=black:s=64x16,format=gbrp10le,geq=r=X:g=X:b=X", "-c:v", "ffv1")
    line = read(dark, "gbrp16le", (3, 16, 64), "zscale=transferin=bt709:transfer=linear,format=gbrp16le")[0, 0]
    check("10-bit codes black in 16 bits of light, but 0", int((line == 0).sum()) - 1, 7)
    stripes = "color=black:s=64x64,format=gbrp10le,geq=r='{0}':g='{0}':b='{0}',setparams=color_trc=smpte2084".format("924*mod(X\\,2)")
    hdr = mosaic(drawn("hdr.mkv", stripes, "-c:v", "ffv1"), "o.mkv", "pixelate:16", *FFV1)
    check("ffman: black and 4,000 nits, PQ's code of 2,000", read(hdr, "gbrp16le", (3, 64, 64))[0, 0, 0] / 65535 * 1023, 847, 1.5)


def shape() -> None:
    """ffman's blocks: one code each, as large as asked, square on screen."""
    odd = drawn("odd.mkv", "color=black:s=256x64,format=yuv420p,geq=lum=X:cb=128:cr=128", "-c:v", "ffv1")
    for size in (3, 9):
        out = read(mosaic(odd, "o.mkv", f"pixelate:{size}", *FFV1), "gray", (64, 256))
        check(f"ffman, 4:2:0: a block of {size}: its columns", width(out[0]), size)
    held = drawn("sub.mkv", "testsrc2=s=128x96", "-c:v", "ffv1", "-pix_fmt", "yuv420p")
    out = read(mosaic(held, "o.mkv", "pixelate:16", *FFV1), "gray", (96, 128))
    check("ffman, 4:2:0: a block's spread", float(np.ptp(out.reshape(6, 16, 8, 16), axis=(1, 3)).max()), 0)
    deep = drawn("deep.mkv", "testsrc2=s=128x96", "-c:v", "ffv1", "-pix_fmt", "yuv420p10le")
    fill = "format=gbrp16le,pixelize=w=16:h=16"
    for name, graph, seen in (("blended", f"{fill},format=yuv420p10le", 102), ("one block's", f"{fill},scale=flags=neighbor,format=yuv420p10le", 0)):
        u = read(deep, "gray16le", (48, 64), f"{graph},extractplanes=u,format=gray16le") / 65535 * 1023
        v = read(deep, "gray16le", (48, 64), f"{graph},extractplanes=v,format=gray16le") / 65535 * 1023
        worst = max(float(np.ptp(plane.reshape(6, 8, 8, 8), axis=(1, 3)).max()) for plane in (u, v))
        check(f"to 4:2:0 of 10 bits, the edge colours {name}: a block's spread", worst, seen, 5)
    wide = drawn("wide.mkv", "color=black:s=256x64,format=gray,geq=lum=X,setsar=2/1", "-c:v", "ffv1")
    check("ffman, SAR 2:1: a block of 16, its columns", width(read(mosaic(wide, "o.mkv", "pixelate:16", *FFV1), "gray", (64, 256))[0]), 8)


def clear() -> None:
    """A grey square on a clear green: its colour, and its edge blocks' alpha."""
    square = "color=green@0:s=96x96,format=rgba,drawbox=30:30:36:36:0x808080@1:t=fill:replace=1"
    out = read(mosaic(drawn("clear.png", square), "o.png", "pixelate:8"), "rgba", (96, 96, 4))
    shown = out[out[..., 3] > 0][:, :3]
    check("ffman: the colour seen farthest from 128", float(np.abs(shown - 128).max()), 0, 1)
    check("ffman: a quarter covered, its alpha", out[24, 40, 3], 64)
    check("ffman: a 16th covered, its alpha", out[24, 24, 3], 16)


def recipe() -> None:
    """The skill's own command, run as it is written, against ffman's."""
    text = SKILL.read_text(encoding="utf-8")
    script = next(b for b in re.findall(r"```sh\n(.*?)```", text, re.DOTALL) if "geq" in b)
    held = drawn("in.mp4", "testsrc2=s=130x70:r=5:d=1", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p")
    script = script.replace("ffmpeg -i", f"{FFMPEG} -v error -y -i").replace(" out.mp4", " -c:v ffv1 out.mkv")
    _ = subprocess.run(["bash", "-c", script], check=True)
    ours = read(mosaic(held, "o.mkv", "pixelate:16", *FFV1), "gray", (70, 130))
    check("the command by hand, against ffman's: worst difference", float(np.abs(read("out.mkv", "gray", (70, 130)) - ours).max()), 0, 2)


def main() -> None:
    """Every measure, in a directory of its own."""
    with tempfile.TemporaryDirectory() as folder:
        here = Path.cwd()
        os.chdir(folder)
        for measure in (pixelize, geq, light, shape, clear, recipe):
            print(f"-- {measure.__name__}")
            measure()
        os.chdir(here)
    print(f"{len(FAILED)} differ" if FAILED else "all as said")
    sys.exit(bool(FAILED))


if __name__ == "__main__":
    main()
