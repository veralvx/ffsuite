"""vfx-dither's SKILL.md, its figures of palettegen, paletteuse and ffman's dither measured again.

    python3 measure.py [FFMPEG [PYTHON [PHOTOS]]]

FFMPEG: the binary (``ffmpeg``). PYTHON: an interpreter that imports ffman (this one). PHOTOS: a
directory of pictures, for the table of errors and the fit (else left out): the skill's are eleven of
scikit-image 0.25.2's, ``skimage/data``: astronaut, camera, chelsea, coffee, coins, hubble_deep_field,
ihc, moon, motorcycle_left, retina, rocket. Needs numpy. Prints each figure beside
what the skill says of it; exit 1 if one differs.
"""

import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"
PYTHON = sys.argv[2] if len(sys.argv) > 2 else sys.executable
PHOTOS = sorted(Path(sys.argv[3]).resolve().iterdir()) if len(sys.argv) > 3 else []
SKILL = (Path(__file__).resolve().parent.parent / "SKILL.md").read_text(encoding="utf-8")
SIZES = (2, 4, 8, 16, 32, 64, 256)
FITS = (0.16, 0.23, 0.32, 0.45, 0.64)  # reaches tried, over the palette's size to the power 2/3
REACHES = (0.01, 0.02, 0.04, 0.08, 0.16)  # of a threshold even in light
EVEN = 1.12  # the best of them
DARK = ((0.44, 0.93), (0.15, 0.17))  # bayer_scale=2's and ffman's, of 4 colours and of 16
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
    _ = run("-f", "lavfi", "-i", source, *(how or ("-frames:v", "1")), name)
    return name


def read(name: str, shape: tuple[int, ...], graph: str = "null", pix_fmt: str = "rgb24", more: tuple[str, ...] = ()) -> np.ndarray:
    """A file's frames, through a filtergraph."""
    out = run("-i", name, *more, "-filter_complex", f"[0:v]{graph}", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", pix_fmt, "-")
    return np.frombuffer(out, "<u2" if "16" in pix_fmt or "48" in pix_fmt else np.uint8).reshape(shape).astype(int)


def dithered(source: str, out: str, *asked: str) -> str:
    """ffman's convert of ``source``."""
    code = "import sys; from ffman.cli import main; sys.exit(main(sys.argv[1:]))"
    argv = [PYTHON, "-c", code, "convert", "-i", source, *asked, "-o", out, "-y"]
    _ = subprocess.run(argv, check=True, capture_output=True)
    return out


def colours(pixels: np.ndarray) -> int:
    """How many different."""
    return len(np.unique(pixels.reshape(-1, pixels.shape[-1]), axis=0))


def offsets() -> None:
    """What ``dither=bayer`` adds: a grey's nearest of all 256 greys, less the grey."""
    ramp = drawn("greys.png", "nullsrc=s=16x16,format=gbrp,geq=r='X+16*Y':g='X+16*Y':b='X+16*Y'")
    _ = run("-i", ramp, "-vf", "palettegen=reserve_transparent=0", "-frames:v", "1", "-update", "1", "p.png")
    flat = drawn("flat.png", "color=0x808080:s=8x8,format=gbrp")
    for scale, low, high in ((0, -32, 31), (2, -8, 7), (5, -1, 0)):
        seen = read(flat, (8, 8, 3), f"format=gbrp[a];[a][1:v]paletteuse=dither=bayer:bayer_scale={scale}", more=("-i", "p.png"))
        check(f"bayer_scale={scale}: least", int(seen.min()) - 128, low)
        check(f"bayer_scale={scale}: most", int(seen.max()) - 128, high)


def still() -> None:
    """The pixels that change below a box that moves, over a picture that does not."""
    move = "gradients=s=160x120:c0=0x203040:c1=0xd0a060:x0=0:y0=0:x1=159:y1=119:n=2:seed=1:d=1:r=5:speed=0.00001,format=gbrp,select=1"
    _ = run("-f", "lavfi", "-i", move, "-frames:v", "1", "back.png")
    graph = "[0:v]format=gbrp[b];[1:v]format=gbrp[c];[b][c]overlay=x='n*20':y=10:format=gbrp"
    _ = run("-loop", "1", "-r", "5", "-t", "1", "-i", "back.png", "-f", "lavfi", "-i", "color=white:s=20x20:r=5:d=1", "-filter_complex", graph, "-c:v", "ffv1", "move.mkv")
    _ = run("-i", "move.mkv", "-vf", "palettegen=max_colors=16:reserve_transparent=0", "-frames:v", "1", "-update", "1", "p.png")
    for name, moved in (("bayer", 0), ("none", 0), ("sierra2_4a", 1), ("floyd_steinberg", 1)):
        seen = read("move.mkv", (5, 120, 160, 3), f"format=gbrp[a];[a][1:v]paletteuse=dither={name}", more=("-i", "p.png"))
        share = float((seen[1:, 40:] != seen[:-1, 40:]).any(-1).mean())
        print(f"     {name}: {share:.1%} of the still pixels below change a frame")
        check(f"{name}: some do", float(share > 0), moved)
    seen = read(dithered("move.mkv", "o.mkv", "--vfx", "dither", "--video-codec", "ffv1"), (5, 120, 160, 3))
    check("ffman's: some do", float((seen[1:, 48:] != seen[:-1, 48:]).any()), 0)


def hidden() -> None:
    """A clear part's colours: in palettegen, in ffman's, in a GIF's."""
    box = "between(X,32,95)*between(Y,32,63)"
    white = f"255*{box}*gt(X,63)"
    logo = drawn("logo.png", f"color=black:s=128x96,format=gbrap,geq=r='255*{box}':g='{white}':b='{white}':a='255*{box}'")
    palette = read(logo, (256, 3), "palettegen=max_colors=2:reserve_transparent=0")
    check("palettegen of a red and white logo, 2 colours: red among them", float([255, 0, 0] in palette.tolist()), 0)
    seen = read(dithered(logo, "o.png", "--vfx", "dither:2"), (96, 128, 4), pix_fmt="rgba")
    check("ffman's: the colours seen", colours(seen[seen[..., 3] > 0]), 2)
    check("ffman's: red and white", float(np.isin(seen[seen[..., 3] > 0][:, :3], (0, 255)).all()), 1)
    # a gradient seen, another hidden
    planes = [f"{c}='if({box},{a},{b})'" for c, a, b in (("r", "X*4-128", "X*2"), ("g", "Y*8-256", "Y*2"), ("b", "255-X*2", "255-Y"))]
    cut = drawn("cut.png", f"color=black:s=128x96,format=gbrap,geq={':'.join(planes)}:a='255*{box}'")
    plain = "split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1"
    _ = run("-i", cut, "-filter_complex", f"[0:v]{plain}", "p.gif")
    for name, held, most in (("palettegen's", "p.gif", 0), ("ffman's", dithered(cut, "o.gif", "-w", "128"), 1)):
        seen = read(held, (96, 128, 4), pix_fmt="rgba")
        taken = colours(seen[seen[..., 3] > 0])
        print(f"     a GIF, {name}: {taken} of 255 colours seen")
        check(f"a GIF, {name}: more than half", float(taken > 127), most)
    whole = "geq=r='alphasum(X,Y)':g=0:b=0:a=255"
    crashed = subprocess.run([FFMPEG, "-v", "quiet", "-i", logo, "-vf", f"format=gbrap,{whole}", "-f", "null", "-"]).returncode
    check("geq's alphasum from a colour's plane fails", float(crashed != 0), 1)


def widened() -> None:
    """8-bit white, in 16."""
    held = drawn("white.png", "color=white:s=16x16,format=gbrp")
    for name, by, said in (("swscale", "", 65280), ("zscale", "zscale,", 65535)):
        check(f"{name}: white", float(read(held, (16, 16, 3), f"format=gbrp,{by}format=gbrp16le", "rgb48le").mean()), said, 4)


def recipe() -> None:
    """The skill's own commands, run as written, against ffman's."""
    script = next(b for b in re.findall(r"```sh\n(.*?)```", SKILL, re.DOTALL) if "geq" in b)
    _ = drawn("in.mp4", "testsrc2=s=320x180:r=5:d=1", "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p")
    script = script.replace("ffmpeg -i", f"{FFMPEG} -v error -y -i").replace(",format=yuv420p\" -c:a copy out.mp4", '" -c:v ffv1 out.mkv')
    _ = subprocess.run(["bash", "-euc", script], check=True)
    by_hand = read("out.mkv", (5, 180, 320, 3))
    check("by hand: colours", colours(by_hand), 16)
    ours = read(dithered("in.mp4", "o.gif", "--vfx", "dither"), (5, 180, 320, 3))
    check("by hand, against ffman's: share that differ", float((by_hand != ours).any(-1).mean()), 0, 0.001)


def light(codes: np.ndarray) -> np.ndarray:
    """sRGB's, of codes to 255."""
    part = codes / 255
    return np.where(part <= 0.04045, part / 12.92, ((part + 0.055) / 1.055) ** 2.4)


def blurred(picture: np.ndarray, sigma: float = 2) -> np.ndarray:
    """A Gaussian blur."""
    reach = int(4 * sigma)
    weights = np.exp(-(np.arange(-reach, reach + 1) ** 2) / 2 / sigma**2)
    for axis in (0, 1):
        sides = [(reach, reach) if a == axis else (0, 0) for a in range(3)]
        padded = np.pad(picture, sides, mode="reflect")
        picture = sum(w * np.take(padded, range(i, i + picture.shape[axis]), axis) for i, w in enumerate(weights / weights.sum()))
    return picture


def oklab(lit: np.ndarray) -> np.ndarray:
    """Oklab (Ottosson, 2020), by 100."""
    cones = [[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]]
    axes = [[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]]
    return 100 * np.cbrt(np.clip(lit @ np.transpose(cones), 0, None)) @ np.transpose(axes)


def cielab(lit: np.ndarray) -> np.ndarray:
    """CIELAB, of D65."""
    xyz = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    part = np.clip(lit @ xyz.T, 0, None) / xyz.sum(1)
    x, y, z = np.moveaxis(np.where(part > 216 / 24389, np.cbrt(part), (24389 / 27 * part + 16) / 116), -1, 0)
    return np.stack([116 * y - 16, 500 * (x - y), 200 * (y - z)], -1)


def errors(photo: Path, size: int) -> list[float]:
    """One photograph's: undithered, by ``bayer_scale=2``, ffman's, in CIELAB and in Oklab."""
    small, palette, out = (f"{photo.stem}-{size}-{end}.png" for end in "spo")
    _ = run("-i", str(photo), "-vf", "scale=256:-2:flags=area,format=rgb24", "-frames:v", "1", "-update", "1", small)
    _ = run("-i", small, "-vf", f"format=gbrp,palettegen=max_colors={size}:reserve_transparent=0", "-frames:v", "1", "-update", "1", palette)
    use = "format=gbrp[a];[a][1:v]paletteuse=dither="
    made = [read(small, (-1, 256, 3), use + how, more=("-i", palette)) for how in ("none", "bayer:bayer_scale=2")]
    made.append(read(dithered(small, out, "--vfx", f"dither:{size}"), (-1, 256, 3)))
    source = read(small, (-1, 256, 3))
    return [each[space] for space in (0, 1) for each in [off(one, source) for one in made]]


def off(made: np.ndarray, source: np.ndarray) -> list[float]:
    """How far, both blurred in light: the mean in CIELAB, in Oklab."""
    lit = [blurred(light(each)) for each in (made, source)]
    return [float(np.sqrt(((space(lit[0]) - space(lit[1])) ** 2).sum(-1)).mean()) for space in (cielab, oklab)]


def dark() -> None:
    """A ramp of greys from 0 to 60 alone, where ``bayer_scale=2``'s 16 codes are about right."""
    ramp = drawn("ramp.png", "color=black:s=256x64,format=gbrp,geq=r='X*60/255':g='X*60/255':b='X*60/255'")
    source = read(ramp, (64, 256, 3))
    for size, said in ((4, DARK[0]), (16, DARK[1])):
        _ = run("-i", ramp, "-vf", f"format=gbrp,palettegen=max_colors={size}:reserve_transparent=0", "-frames:v", "1", "-update", "1", "p.png")
        fixed = read(ramp, (64, 256, 3), "format=gbrp[a];[a][1:v]paletteuse=dither=bayer:bayer_scale=2", more=("-i", "p.png"))
        ours = read(dithered(ramp, "o.png", "--vfx", f"dither:{size}"), (64, 256, 3))
        for name, made, value in (("bayer_scale=2", fixed, said[0]), ("ffman's", ours, said[1])):
            check(f"a dark ramp, {size} colours, {name}: CIELAB", off(made, source)[0], value, 0.02)


def pattern(shape: tuple[int, ...]) -> np.ndarray:
    """Bayer's 8x8 over a picture, as ffman's."""
    down, over = np.indices(shape[:2]) % 8
    bits = [((over ^ down) >> i & 1, down >> i & 1) for i in range(3)]
    return sum((a * 2 + b) * 4 ** (2 - i) for i, (a, b) in enumerate(bits))


def fitted(photo: Path, size: int) -> list[float]:
    """One photograph's errors in Oklab, by reach."""
    small, palette = f"{photo.stem}-{size}-s.png", f"{photo.stem}-{size}-p.png"
    source, known = read(small, (-1, 256, 3)), np.unique(read(palette, (256, 3)), axis=0)
    part = (pattern(source.shape)[..., None] + 0.5) / 64 - 0.5
    root = np.cbrt(light(source))
    moved = [np.clip(root + fit * size ** (-2 / 3) * part, 0, 1) ** 3 for fit in FITS]
    return [off(known[nearest(each, known)], source)[1] for each in moved]


def fit() -> None:
    """The reach, tried either way, after ``table``."""
    for size in (4, 16, 64):
        with ThreadPoolExecutor(4) as pool:
            means = np.mean(list(pool.map(fitted, PHOTOS, [size] * len(PHOTOS))), 0)
        print(f"     {size} colours, by reach:", ", ".join(f"{r}: {v:.3f}" for r, v in zip(FITS, means, strict=True)))
        check(f"{size} colours: 0.32 within 3% of the best", float(means[FITS.index(0.32)] <= 1.03 * means.min()), 1)


def nearest(lit: np.ndarray, palette: np.ndarray) -> np.ndarray:
    """The palette's nearest in Oklab, its places."""
    every, known = oklab(np.clip(lit, 0, 1)), oklab(light(palette))
    return ((known**2).sum(-1) - 2 * every @ known.T).argmin(-1)  # the square of every, alike for all, left out


def other(photo: Path) -> list[float]:
    """One photograph's errors in Oklab at 16 colours, by what is not done: Knoll's, a light's."""
    small, palette = f"{photo.stem}-16-s.png", f"{photo.stem}-16-p.png"
    source, known = read(small, (-1, 256, 3)), np.unique(read(palette, (256, 3)), axis=0)
    lit, held = light(source), light(known)
    bayer = pattern(lit.shape)
    owed, taken = np.zeros_like(lit), []
    for _ in range(16):  # each the nearest to the source and all that the ones before it owe
        taken.append(nearest(lit + owed, known))
        owed += lit - held[taken[-1]]
    ranks = np.argsort(oklab(held)[:, 0])
    ordered = np.sort(np.argsort(ranks)[np.stack(taken)], 0)
    knoll = known[ranks[np.take_along_axis(ordered, bayer[None] // 4, 0)[0]]]
    plain = [known[nearest(lit + reach * ((bayer[..., None] + 0.5) / 64 - 0.5), known)] for reach in REACHES]
    return [off(made, source)[1] for made in (knoll, *plain)]


def others() -> None:
    """The alternatives, over the photographs, after ``table``."""
    with ThreadPoolExecutor(4) as pool:
        knoll, *plain = np.mean(list(pool.map(other, PHOTOS)), 0)
    check("Knoll's 4x4, 16 colours: Oklab", float(knoll), 0.81, 0.02)
    print("     even in light, by reach:", ", ".join(f"{r}: {v:.2f}" for r, v in zip(REACHES, plain, strict=True)))
    check("even in light, 16 colours, at its best: Oklab", float(min(plain)), EVEN, 0.02)


def table() -> None:
    """The errors of the photographs given, their mean."""
    rows = [line.strip("| ").split("|") for line in SKILL.splitlines() if re.match(r"\| \d+ +\| 0\.", line)]
    said = {int(row[0]): [float(v) for v in row[2:]] for row in rows}
    with ThreadPoolExecutor(4) as pool:
        every = list(pool.map(lambda asked: errors(*asked), [(photo, size) for size in SIZES for photo in PHOTOS]))
    for at, size in enumerate(SIZES):
        means = np.mean(every[at * len(PHOTOS) : (at + 1) * len(PHOTOS)], 0)
        won = [sum(e[n + 2] < e[n + 1] for e in every[at * len(PHOTOS) : (at + 1) * len(PHOTOS)]) for n in (0, 3)]
        print(f"     {size} colours: closer than bayer_scale=2 in {won[0]} of {len(PHOTOS)} by CIELAB, {won[1]} by Oklab")
        print(f"| {size} | {0.32 * size ** (-2 / 3):.3f} | " + " | ".join(f"{v:.2f}" for v in means) + " |")
        for column, (seen, was) in enumerate(zip(means, said.get(size, [0.0] * 6), strict=True)):
            check(f"{size} colours, column {column + 1}", float(seen), was, 0.02)


def main() -> None:
    """Every measure, in a directory of its own."""
    with tempfile.TemporaryDirectory() as folder:
        here = Path.cwd()
        os.chdir(folder)
        for measure in (offsets, still, hidden, widened, recipe, dark, *((table, fit, others) if PHOTOS else ())):
            print(f"-- {measure.__name__}")
            measure()
        os.chdir(here)
    print(f"{len(FAILED)} differ" if FAILED else "all as said")
    sys.exit(bool(FAILED))


if __name__ == "__main__":
    main()
