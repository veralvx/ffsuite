"""vfx-invert's SKILL.md, its figures of negate, lut and ffman's inversion measured again.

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


def read(name: str, pix_fmt: str, graph: str = "null") -> np.ndarray:
    """A file's first frame's samples, plane by plane, through a filtergraph."""
    argv = [FFMPEG, "-v", "error", "-i", name, "-vf", graph, "-frames:v", "1", "-f", "rawvideo"]
    out = subprocess.run([*argv, "-pix_fmt", pix_fmt, "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, "<u2" if pix_fmt.endswith("le") else np.uint8).astype(int)


def inverted(source: str, out: str) -> str:
    """ffman's ``--vfx invert`` of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, "--vfx", "invert", *FFV1, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def ramp(name: str, pix_fmt: str, said: str, transfer: str = "bt709") -> str:
    """Every code of 8 bits, a column each, the chroma's too."""
    form = f"color=black:s=256x16,format={pix_fmt},geq=lum=X:cb=X:cr=X,setparams=range={said}"
    how = ("-c:v", "ffv1", "-pix_fmt", pix_fmt, "-color_range", said, "-color_trc", transfer)
    return drawn(name, form, *how)


def nits(signal: np.ndarray | float) -> np.ndarray:
    """PQ's light (BT.2100, table 4)."""
    m1, m2 = 2610 / 16384, 2523 / 4096 * 128
    c1, c2, c3 = 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    root = np.asarray(signal, float) ** (1 / m2)
    return 10_000 * (np.maximum(root - c1, 0) / (c2 - c3 * root)) ** (1 / m1)


def filters() -> None:
    """``negate`` and ``negval``, by range."""
    light = ((128 / 255 + 0.055) / 1.055) ** 2.4
    check("128 inverted in light, sRGB", round((1.055 * (1 - light) ** (1 / 2.4) - 0.055) * 255), 229)
    grey = drawn("grey.png", "color=black:s=256x16,format=gray,geq=lum=X")
    check("negate: a full grey's 128", read(grey, "gray", "negate")[128], 127)
    limited, full = ramp("limited.mkv", "yuv444p", "tv"), ramp("full.mkv", "yuv444p", "pc")
    out = read(limited, "yuv444p", "negate")
    check("negate: limited black", out[16], 239)
    check("negate: limited white", out[235], 20)
    check("negate: a full neutral chroma", read(full, "yuv444p", "negate")[256 * 16 + 128], 127)
    negval = "lutyuv=y=negval:u=negval:v=negval"
    out = read(limited, "yuv444p", negval)
    check("negval: limited black", out[16], 235)
    check("negval: limited white", out[235], 16)
    check("negval: a full black", read(full, "yuv444p", negval)[0], 235)
    for name, graph, taken in (("lut", "lut=c0=255-val", 1), ("lutyuv", "lutyuv=y=255-val", 0)):
        argv = [FFMPEG, "-v", "quiet", "-noauto_conversion_filters", "-f", "lavfi", "-i"]
        argv += ["color=s=16x16", "-frames:v", "1", "-vf", f"scale,format=gray,{graph}", "-f", "null", "-"]
        check(f"{name}: a grey taken", float(subprocess.run(argv).returncode == 0), taken)


def traps() -> None:
    """The alpha by format, the depths ``lut`` has not, and a part of the time."""
    alone = ("-f", "lavfi", "-i", "color=red@0.25:s=2x2")
    for pix_fmt, option, alpha in (("rgba", "negate_alpha=1", 63), ("rgba", "components=r+g+b+a", 192), ("gbrap", "negate_alpha=1", 192)):
        held = drawn("alpha.png", "color=red@0.25:s=2x2,format=rgba")
        check(f"negate={option} on {pix_fmt}: 63 of alpha", read(held, "rgba", f"format={pix_fmt},negate={option}")[3], alpha)
    grey = drawn("clear.mkv", "color=gray:s=2x2,format=yuva444p10le", "-c:v", "ffv1", "-pix_fmt", "yuva444p10le")
    was = read(grey, "yuva444p10le")
    out = read(grey, "yuva444p10le", "lut=c0=1004-val:c1=1024-val:c2=1024-val")
    check("lut: 10-bit codes on a yuva of 10, the most", int(out[:12].max()), 0)
    out = read(grey, "yuva444p10le", "format=yuva444p16le,lut=c0=64256-val:c1=65536-val:c2=65536-val")
    exact = np.concatenate([1004 - was[:4], 1024 - was[4:12], was[12:]])
    check("and 16-bit ones: the farthest", int(np.abs(out - exact).max()), 0, 1)
    _ = drawn("icc.png", "testsrc2=s=64x64,format=rgb24,iccgen")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", "icc.png", "-pix_fmt", "yuvj420p", "icc.jpg"], check=True)
    for graph, kept in (("negate", 1), ("lut=c0=255-val:c1=256-val:c2=256-val", 0)):
        argv = [FFMPEG, "-v", "error", "-y", "-i", "icc.jpg", "-vf", f"format=yuvj420p,{graph}", "out.jpg"]
        _ = subprocess.run(argv, check=True)
        check(f"{graph}: a JPEG's profile kept", float(b"ICC_PROFILE" in Path("out.jpg").read_bytes()), kept)
    deep = drawn("deep.png", "color=black:s=2x2,format=gray10le", "-c:v", "ffv1", "-f", "matroska", "-pix_fmt", "gray10le")
    check("lut: a deep grey's top", read(deep, "gray10le", "lut=c0=1023-val")[0], 1020)
    for graph, taken in (("negate=enable='between(t,2,4)'", 1), ("lut=c0=251-val:enable='between(t,2,4)'", 1), ("negate:enable='between(t,2,4)'", 0)):
        argv = [FFMPEG, "-v", "quiet", *alone, "-frames:v", "1", "-vf", graph, "-f", "null", "-"]
        check(f"{graph}: taken", float(subprocess.run(argv).returncode == 0), taken)


def rgb() -> None:
    """The trip through RGB, and none."""
    luma = 1280 * 720
    for pix_fmt, planar, unit, worst in (("yuv420p", "gbrp", 1, 22), ("yuv420p10le", "gbrp16le", 4, 208)):
        form = f"testsrc2=s=1280x720,scale=out_range=tv,format={pix_fmt}"
        held = drawn(f"{pix_fmt}.mkv", form, "-c:v", "ffv1", "-color_range", "tv")
        was = read(held, pix_fmt)
        exact = np.concatenate([251 * unit - was[:luma], 256 * unit - was[luma:]])
        through = read(held, pix_fmt, f"format={planar},negate,format={pix_fmt}")
        check(f"{pix_fmt} through RGB: farthest from the exact code", int(np.abs(through - exact).max()), worst)
        once = inverted(held, "once.mkv")
        check("ffman: farthest", int(np.abs(read(once, pix_fmt) - exact).max()), 0)
        twice = read(inverted(once, "twice.mkv"), pix_fmt)
        check("ffman, twice: farthest from the source", int(np.abs(twice - was).max()), 0)


def ranges() -> None:
    """ffman's, by range."""
    for said, luma in (("tv", 251), ("pc", 255)):
        held = ramp(f"{said}.mkv", "yuv444p", said)
        check(f"{said}: every code held", int(np.abs(read(held, "yuv444p")[:256] - np.arange(256)).max()), 0)
        out = read(inverted(held, "o.mkv"), "yuv444p")
        shown = [str(Path(FFMPEG).with_name("ffprobe")) if "/" in FFMPEG else "ffprobe", "-v", "error"]
        shown += ["-show_entries", "stream=color_range", "-of", "csv=p=0", "o.mkv"]
        told = subprocess.run(shown, capture_output=True, text=True, check=True).stdout.strip()
        check(f"ffman, {said}: said so", float(told == said), 1)
        codes = np.arange(256)
        check(f"ffman, {said}: the luma", int(np.abs(out[:256] - np.clip(luma - codes, 0, 255)).max()), 0)
        check(f"ffman, {said}: the chroma", int(np.abs(out[256 * 16 :][:256] - np.minimum(256 - codes, 255)).max()), 0)


def hdr() -> None:
    """PQ: ``negate``'s black, and ffman's."""
    form = "color=black:s=1024x16,format=gbrp16le,geq=r=X*64:g=X*64:b=X*64,setparams=color_trc=smpte2084"
    held = drawn("pq.mkv", form, "-c:v", "ffv1", "-color_trc", "smpte2084")
    light = nits(read(held, "gbrp16le")[:1024] / 65535)
    check("negate: PQ's black, in nits", float(nits(read(held, "gbrp16le", "negate")[0] / 65535)), 10_000, 1)
    signal = read(inverted(held, "o.mkv"), "gbrp16le")[:1024] / 65535
    check("ffman: PQ's black, its signal", float(signal[0]), 0.58, 0.005)
    check("ffman: in nits", float(nits(signal[0])), 203, 0.2)
    check("ffman: brighter than white, in nits at most", float(nits(signal[light > 203]).max()), 0, 0.001)
    wanted = 203 * np.maximum(1 - (light / 203) ** (1 / 2.4), 0) ** 2.4
    check("ffman: by the formula, in nits, the worst", float(np.abs(nits(signal) - wanted).max()), 0, 0.1)


def hlg() -> None:
    """HLG: black at white's signal."""
    form = "color=black:s=16x16,format=gbrp16le,setparams=color_trc=arib-std-b67"
    held = drawn("hlg.mkv", form, "-c:v", "ffv1", "-color_trc", "arib-std-b67")
    check("ffman: HLG's black, its signal", read(inverted(held, "o.mkv"), "gbrp16le")[0] / 65535, 0.75, 0.0001)


def recipe() -> None:
    """The skill's own commands, run as they are written, against the exact codes."""
    lines = [line for line in SKILL.read_text(encoding="utf-8").splitlines() if line.startswith("ffmpeg -i")]
    made = (("in.mp4", "yuv420p", "libx264", 251, 256), ("in.mkv", "yuv420p10le", "ffv1", 1004, 1024))
    for name, pix_fmt, codec, luma, chroma in made:
        lossless = ("-qp", "0") if codec == "libx264" else ()
        held = drawn(name, "testsrc2=s=128x96,scale=out_range=tv", "-c:v", codec, *lossless, "-pix_fmt", pix_fmt)
        line = next(line for line in lines if name in line)
        graph = re.findall(r'-vf "([^"]*)"', line)[0]
        was, now, first = read(held, pix_fmt), read(held, pix_fmt, graph), 128 * 96
        exact = np.concatenate([luma - was[:first], chroma - was[first:]])
        check(f"the command for {pix_fmt}: farthest", int(np.abs(now - exact).max()), 0)
        argv = line.replace("ffmpeg -i", f"{FFMPEG} -v error -y -i")
        _ = subprocess.run(argv, shell=True, check=True)
    held = drawn("in.png", "testsrc2=s=64x64,format=rgba,colorchannelmixer=aa=0.5")
    line = next(line for line in lines if "in.png" in line)
    _ = subprocess.run(line.replace("ffmpeg -i", f"{FFMPEG} -v error -y -i"), shell=True, check=True)
    was, now = (read(name, "rgba").reshape(-1, 4) for name in (held, "out.png"))
    check("the command for an image: farthest", int(np.abs(now[:, :3] - (255 - was[:, :3])).max()), 0)
    check("its alpha", int(np.abs(now[:, 3] - was[:, 3]).max()), 0)


def main() -> int:
    """Every figure; 1 if one differs."""
    with tempfile.TemporaryDirectory() as work:
        os.chdir(work)
        for part in (filters, traps, rgb, ranges, hdr, hlg, recipe):
            part()
        os.chdir("/")
    print(f"{len(FAILED)} differ" + "".join(f"\n  {name}" for name in FAILED))
    return bool(FAILED)


if __name__ == "__main__":
    sys.exit(main())
