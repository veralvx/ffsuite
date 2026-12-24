"""vfx-blur's SKILL.md, its figures of gblur and of ffman's blur measured again.

    python3 measure.py [FFMPEG [PYTHON]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). Needs numpy.
Prints each figure beside what the skill says of it; exit 1 if one differs.
"""

import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
PYTHON = sys.argv[2] if len(sys.argv) > 2 else sys.executable
FAILED: list[str] = []


def check(name: str, measured: float, said: float, within: float) -> None:
    """A figure beside the skill's."""
    good = abs(measured - said) <= within
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured:.4g} (said {said:g})")
    if not good:
        FAILED.append(name)


def through(graph: str, planes: np.ndarray, pix_fmt: str) -> np.ndarray:
    """Raw samples (height, width last) through a filtergraph, the format kept."""
    height, width = planes.shape[-2:]
    raw = ("-f", "rawvideo", "-pix_fmt", pix_fmt)
    size = ("-s", f"{width}x{height}")
    argv = [FFMPEG, "-v", "error", *raw, *size, "-i", "-", "-vf", graph, *raw, "-"]
    out = subprocess.run(argv, input=planes.tobytes(), capture_output=True, check=True).stdout
    return np.frombuffer(out, planes.dtype).reshape(planes.shape)


def drawn(name: str, source: str, *how: str) -> str:
    """One frame of a lavfi source, in a file."""
    argv = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, "-frames:v", "1", *how, name]
    _ = subprocess.run(argv, check=True)
    return name


def blurred(source: str, out: str, *asked: str) -> str:
    """ffman's convert of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, *asked, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def read(name: str, pix_fmt: str, shape: tuple[int, ...]) -> np.ndarray:
    """A file's first frame."""
    kind = np.dtype("<u2") if pix_fmt.endswith("16le") else np.dtype(np.uint8)
    argv = [FFMPEG, "-v", "error", "-i", name, "-frames:v", "1", "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", pix_fmt, "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, kind).reshape(shape).astype(float)


def kernel(sigma: float, steps: int) -> tuple[np.ndarray, np.ndarray]:
    """gblur's response to a point, along a line, and the Gaussian's."""
    x = np.arange(1025) - 512
    point = np.zeros((8, 1025), "<f4")
    point[:, 512] = 1
    row = through(f"gblur=sigma={sigma}:sigmaV=0:steps={steps}", point, "grayf32le")[4]
    ideal = np.exp(-(x**2) / (2 * sigma**2))
    return row.astype(float), ideal / ideal.sum()


def the_kernel() -> None:
    """Its standard deviation, and an edge's worst error against a Gaussian's."""
    x = np.arange(1025) - 512
    for steps, error in ((1, 0.062), (3, 0.023), (6, 0.012)):
        row, ideal = kernel(10, steps)
        check(f"steps {steps}: standard deviation of sigma 10", math.sqrt((row * x**2).sum()), 10, 0.01)
        worst = float(np.abs(np.cumsum(row) - np.cumsum(ideal)).max())
        check(f"steps {steps}: an edge's worst error", worst, error, 0.0006)
    row, ideal = kernel(10 * (1 + (0.3165 * 6 + 0.5695) / (6 + 0.7818) ** 2), 6)
    ideal = kernel(10, 6)[1]
    worst = float(np.abs(np.cumsum(row) - np.cumsum(ideal)).max())
    check("steps 6, Getreuer's wider sigma: an edge's worst error", worst, 0.008, 0.0006)


def the_overflow() -> None:
    """The sigmas a plain grey stays grey at: one gblur of 6 steps, or two of 3."""
    grey16 = np.full((3, 256, 256), 32768, "<u2")
    grey = np.full((3, 256, 256), 0.5, "<f4")
    for sigma, seen in ((80, 32768), (90, 65535), (400, 0)):
        out = through(f"gblur=sigma={sigma}:steps=6", grey16, "gbrp16le")
        check(f"16 bits, one gblur of sigma {sigma}: 32768 comes out", float(out.max()), seen, 1)
    grey8 = np.full((384, 256), 128, np.uint8)
    for sigma, seen in ((110, 128), (113, 255), (400, 0)):
        argv = [FFMPEG, "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "256x256", "-i", "-"]
        graph = ("-vf", f"gblur=sigma={sigma}:steps=6", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-")
        out = subprocess.run([*argv, *graph], input=grey8.tobytes(), capture_output=True, check=True).stdout
        check(f"8 bits of YUV, one gblur of sigma {sigma}: 128 comes out", out[0], seen, 0)
    for sigma, held in ((100, 1), (140, 1), (145, 0)):
        out = through(f"gblur=sigma={sigma}:steps=6", grey, "gbrpf32le")
        good = float(np.allclose(out, grey, atol=1e-4))
        check(f"floats, one gblur of sigma {sigma}: held", good, held, 0)
    half = f"gblur=sigma={1024 / math.sqrt(2)}:steps=3"
    out = through(f"{half},{half}", grey, "gbrpf32le")
    check("floats, two of 3 steps making sigma 1024: held", float(np.allclose(out, grey, atol=1e-4)), 1, 0)
    noise = np.random.default_rng(1).random((3, 256, 256)).astype("<f4")
    one = through("gblur=sigma=30:steps=6", noise, "gbrpf32le")
    half = f"gblur=sigma={30 / math.sqrt(2)}:steps=3"
    two = through(f"{half},{half}", noise, "gbrpf32le")
    check("two of 3 against one of 6, noise at sigma 30: worst difference", float(np.abs(one - two).max()), 0, 1e-5)


def the_edges() -> None:
    """Noise blurred, against itself mirrored all round: an edge's worst difference."""
    noise = np.random.default_rng(1).random((60, 200)).astype("<f4")
    alone = through("gblur=sigma=5:steps=6", noise, "grayf32le")
    around = np.pad(noise, 60, "symmetric")
    whole = through("gblur=sigma=5:steps=6", around, "grayf32le")[60:120, 60:260]
    error = np.abs(alone - whole)
    check("mirrored at the right and bottom", float(max(error[20:40, -1].max(), error[-1, 60:140].max())), 0, 1e-4)
    half = np.zeros((8, 320), "<f4")
    half[:, :160] = 1
    for sigma, seen in ((80, 0.5), (160, 0.53), (320, 0.6)):
        one = f"gblur=sigma={sigma / math.sqrt(2)}:sigmaV=0:steps=3"
        leaned = through(f"{one},{one}", half, "grayf32le")[4].mean()
        check(f"a line of 320, half white, at sigma {sigma}: its mean", float(leaned), seen, 0.005)
    check("nearly at the left and top", float(max(error[20:40, 0].max(), error[0, 60:140].max())), 0.02, 0.02)


def the_small() -> None:
    """Small pictures: ffmpeg's C and its vector code (x86 alone differs), against each other."""
    for width, height in ((8, 300), (100, 1)):
        noise = np.random.default_rng(1).random((height, width)).astype("<f4")
        raw = ("-f", "rawvideo", "-pix_fmt", "grayf32le")
        for how in ((), ("-cpuflags", "0")):
            argv = [FFMPEG, "-v", "error", *how, *raw, "-s", f"{width}x{height}", "-i", "-"]
            done = subprocess.run([*argv, "-vf", "gblur=sigma=3:steps=6", *raw, "-"], input=noise.tobytes(), capture_output=True)
            out = np.frombuffer(done.stdout, "<f4")
            good = done.returncode == 0 and out.size and noise.min() - 1e-3 <= out.min() and out.max() <= noise.max() + 1e-3 and abs(out.mean() - 0.5) < 0.1
            name = f"{width}x{height} {'in C' if how else 'as it comes'}"
            if how:
                check(f"{name}: within the noise it averages", float(bool(good)), 1, 0)
            else:
                print(f"     {name}: {'right here' if good else 'garbage'}")


def the_light() -> None:
    """16 bits of light, and floats: the first 10-bit codes each holds apart."""
    codes = np.arange(1024) / 1023
    for name, light in (("16 bits", np.trunc(codes**2.4 * 65535)), ("floats", (codes**2.4).astype("<f4"))):
        lost = int((light == 0).sum()) - 1
        check(f"10-bit codes that are black in {name} of light, but 0", lost, 10 if name == "16 bits" else 0, 0)


def the_blur() -> None:
    """ffman's blur on output: light kept, the darkest codes, a plain picture, a round spot."""
    blur = ("--vfx",)
    chequer = drawn("chequer.png", "color=black:s=320x180,format=gray,geq=lum='255*mod(X+Y\\,2)'")
    out = read(blurred(chequer, "o.png", *blur, "blur:4"), "gray", (180, 320))[90, 160] / 255
    check("the same averaged in codes: the light kept, of 0.5", 0.5**2.4 / 0.5, 0.38, 0.005)
    check("a chequerboard's light, of 0.5", ((out + 0.055) / 1.055) ** 2.4, 0.5, 0.005)
    ffv1 = ("--video-codec", "ffv1")
    steps = "color=black:s=1280x16,format=gray10le,geq=lum='trunc(X/32)'"
    dark = drawn("dark.mkv", steps, "-c:v", "ffv1")
    before, after = (read(p, "gray16le", (16, 1280))[8, 16::32] for p in (dark, blurred(dark, "o.mkv", *blur, "blur:1", *ffv1)))
    check("the first forty 10-bit codes: any changed", float(np.abs(before - after).max()), 0, 0)
    grey = drawn("grey.png", "color=gray:s=64x48")
    for sigma in (90, 1024):
        out = read(blurred(grey, "o.png", *blur, f"blur:{sigma}"), "gray", (48, 64))
        check(f"a plain grey at sigma {sigma}", float(out.mean()), read(grey, "gray", (48, 64)).mean(), 0)
    dot = drawn("dot.mkv", "color=black:s=320x240,drawbox=158:118:4:4:white:fill,setsar=2/1", "-c:v", "ffv1", "-pix_fmt", "yuv444p")
    spot = (read(blurred(dot, "o.mkv", *blur, "blur:10", *ffv1), "gray16le", (240, 320)) / 65535) ** 2.4
    y, x = np.indices(spot.shape)
    across, down = (math.sqrt((spot * (v - (spot * v).sum() / spot.sum()) ** 2).sum()) for v in (x, y))
    check("a spot at a pixel shape of 2:1, width over height on screen", 2 * across / down, 1, 0.05)


def the_clear() -> None:
    """A white square on clear black: what of the black shows, and whether the edge is soft."""
    square = "color=black@0:s=96x96,format=rgba,drawbox=32:32:32:32:white@1:t=fill:replace=1"
    out = read(blurred(drawn("clear.png", square), "o.png", "--vfx", "blur:4"), "rgba", (96, 96, 4))
    colours, alpha = out[..., :3], out[..., 3]
    check("the darkest colour seen, of a white square", float(colours[alpha > 8].min()), 255, 3)
    grey = square.replace("white@1", "0x808080@1")
    seen = read(blurred(drawn("grey.png", grey), "o.png", "--vfx", "blur:4"), "rgba", (96, 96, 4))
    shown = seen[seen[..., 3] > 8, :3]
    check("the brightest colour seen, of a grey square of 128", float(shown.max()), 128, 1)
    check("its darkest", float(shown.min()), 128, 1)
    check("its edge's alpha, half of 255", float(alpha[48, 31:33].mean()), 127.5, 3)
    out = read(blurred("clear.png", "o.jpg", "--vfx", "blur:4"), "gray", (96, 96)) / 255
    check("in a JPEG, which holds no alpha: its edge, half the light", ((out[48, 31:33].mean() + 0.055) / 1.055) ** 2.4, 0.5, 0.03)


def main() -> None:
    """Every measure, in a directory of its own."""
    with tempfile.TemporaryDirectory() as folder:
        here = Path.cwd()
        os.chdir(folder)
        for measure in (the_kernel, the_overflow, the_edges, the_small, the_light, the_blur, the_clear):
            print(f"-- {measure.__name__.replace('_', ' ')}")
            measure()
        os.chdir(here)
    print(f"{len(FAILED)} differ" if FAILED else "all as said")
    sys.exit(bool(FAILED))


if __name__ == "__main__":
    main()
