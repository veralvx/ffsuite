"""vfx-datamosh's SKILL.md: its commands run as written, its mistakes and ffman's mosh measured.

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
WIDTH, HEIGHT = 160, 96
NTSC = "30000/1001"
LOSSLESS = ("-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p")
MPEG4 = ("-an", "-c:v", "mpeg4", "-q:v", "2", "-bf", "0", "-sc_threshold", "1000000000")
ENDLESS = ("-g", "2147483647", "-strict", "experimental")
FAILED: list[str] = []


def check(name: str, measured: object, said: object) -> None:
    """A figure beside the skill's."""
    good = measured == said
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured} (said {said})")
    if not good:
        FAILED.append(name)


def run(*argv: str) -> subprocess.CompletedProcess[bytes]:
    """A tool, its output captured."""
    return subprocess.run(argv, capture_output=True, check=False)


def ffmpeg(*args: str) -> bytes:
    """ffmpeg's stdout; it must succeed."""
    done = run(FFMPEG, "-v", "error", "-y", *args)
    if done.returncode:
        sys.exit(f"ffmpeg {shlex.join(args)}\n{done.stderr.decode()}")
    return done.stdout


def scenes(name: str, lengths: tuple[int, ...], rate: str, last: str = "null") -> None:
    """A clip with sound, of scenes by turns a chart and a fractal, always moving."""
    size = f"s={WIDTH}x{HEIGHT}:r={rate}"
    kinds = (f"testsrc2={size}", f"mandelbrot={size}")
    parts = [
        f"{kinds[i % 2]},trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[s{i}]"
        for i, n in enumerate(lengths)
    ]
    joined = "".join(f"[s{i}]" for i in range(len(lengths)))
    graph = ";".join([*parts, f"{joined}concat=n={len(lengths)},{last}[v];sine=d=1[a]"])
    streams = ("-map", "[v]", "-map", "[a]", "-fps_mode", "passthrough", *LOSSLESS)
    ffmpeg("-filter_complex", graph, *streams, "-c:a", "aac", name)


def frames(name: str) -> np.ndarray:
    """Each frame's grey, as many as are held."""
    grey = ("-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
    whole = np.frombuffer(ffmpeg("-i", name, "-map", "0:v:0", *grey), np.uint8)
    return whole.reshape(-1, HEIGHT, WIDTH).astype(float)


def times(name: str) -> list[float]:
    """When each frame is shown."""
    shown = ("-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0")
    told = run("ffprobe", "-v", "error", *shown, name).stdout.decode()
    return sorted(float(line.strip(",")) for line in told.split())


def melts(name: str, source: str, frame: int) -> bool:
    """Whether ``frame`` is far from the source's own."""
    return float(np.abs(frames(name)[frame] - frames(source)[frame]).mean()) > 20


def repeats(name: str) -> list[int]:
    """The frames the same as the one before."""
    shown = frames(name)
    return [n for n in range(1, len(shown)) if np.abs(shown[n] - shown[n - 1]).mean() < 0.5]


def as_written() -> None:
    """The skill's two commands."""
    scenes("in.mp4", (37, 12, 20), NTSC)
    blocks = re.findall(r"```sh\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.DOTALL)
    for block in blocks:
        ffmpeg(*shlex.split(block.replace("\\\n", " "), comments=True)[1:])
    check("as written, its commands", len(blocks), 2)
    check("as written, frames", len(frames("out.mp4")), 69)
    check("as written, the frame before each cut held", repeats("out.mp4"), [37, 49])
    check("as written, melted", [melts("out.mp4", "in.mp4", n) for n in (38, 50)], [True, True])


def changed(source: str, more: str) -> list[float]:
    """The skill's commands on ``source``, ``more`` in place of the second's rate: its times."""
    melt, back = (
        block.replace("\\\n", " ").replace("in.mp4", source)
        for block in re.findall(r"```sh\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.DOTALL)
    )
    ffmpeg(*shlex.split(melt)[1:])
    kept = f"{more} -fps_mode passthrough -enc_time_base:v 1/90000"
    ffmpeg(*shlex.split(back.replace("-vf fps=30000/1001", kept), comments=True)[1:])
    return times("out.mp4")


def in_time() -> None:
    """Frames in bursts, and a picture that began after its sound: each at its time."""
    scenes("bursts.mp4", (37, 35), "60", "settb=1/1000,setpts='floor(N/8)*400+mod(N,8)*17'")
    was, now = times("bursts.mp4"), changed("bursts.mp4", "")
    check("at a varying rate, frames of 72", len(now), 71)
    del was[37]
    near = [abs(a - b) < 0.001 for a, b in zip(was, now, strict=True)]
    check("each within a millisecond of its time", all(near), True)
    late = ("-i", "one.mp4", "-itsoffset", "0.52", "-i", "one.mp4", "-map", "1:v", "-map", "0:a")
    scenes("one.mp4", (37, 30), NTSC)
    ffmpeg(*late, "-c", "copy", "late.mkv")
    was = times("late.mkv")
    now = changed("late.mkv", f"-vf fps={NTSC},settb=AVTB,setpts=PTS+0.52/TB")
    near = [abs(a - b) < 0.0011 for a, b in zip(was, now, strict=True)]
    check("begun late, each within Matroska's millisecond", all(near), True)


def by_numbers() -> None:
    """The cut at 37 melted, healed 15 frames on."""
    scenes("one.mp4", (37, 30), NTSC)
    keys = ("-force_key_frames", "expr:not((n-37)*(n-52))", "-bsf:v", "noise=drop='not(n-37)'")
    ffmpeg("-i", "one.mp4", *MPEG4, *ENDLESS, "-fps_mode", "passthrough", *keys, "one.mkv")
    ffmpeg("-i", "one.mkv", "-vf", f"fps={NTSC}", *LOSSLESS, "healed.mp4")
    melted = [n for n in range(67) if np.abs(frames("healed.mp4")[n] - frames("one.mp4")[n]).mean() > 5]
    check("by numbers, melted from and to", (melted[0], melted[-1]), (37, 51))


def mistakes() -> None:
    """What each does."""
    late = 0
    drop = ("-bsf:v", "noise=drop='key*gt(n\\,0)'")
    for rate in ("24000/1001", NTSC, "60"):
        top, _, under = rate.partition("/")
        for cut in (37, 38, 40, 41):
            scenes("t.mp4", (cut, 4), rate)
            at = f"{cut * int(under or 1) / int(top):.6f}"
            ffmpeg("-i", "t.mp4", *MPEG4, "-force_key_frames", at, *drop, "t.mkv")
            shown = frames("t.mkv")  # one short
            late += float(np.abs(shown[-1] - frames("t.mp4")[-1]).mean()) < 10
    check("cuts by time that do not melt, of 12", late, 6)
    long = ("-f", "lavfi", "-i", f"testsrc2=s={WIDTH}x{HEIGHT}:d=26", *MPEG4)
    for name, more, said in (
        ("-g 9999", ("-g", "9999"), [0, 600]),
        ("-g and -strict", ENDLESS, [0]),
    ):
        ffmpeg(*long, *more, "long.mkv")
        told = run("ffprobe", "-v", "error", "-show_entries", "packet=flags", "-of", "csv=p=0", "long.mkv")
        lines = told.stdout.decode().split()
        check(f"{name}, keyframes", [n for n, line in enumerate(lines) if "K" in line], said)
    for terms, said in ((100, True), (101, False)):
        total = "*".join(f"(n-{n})" for n in range(1, terms + 1))
        done = run(FFMPEG, "-v", "error", "-y", *long[:4], *MPEG4, "-t", "0.2", "-bsf:v", f"noise=drop='{total}'", "x.mkv")
        check(f"a product of {terms} terms is taken", done.returncode == 0, said)
    white = f"color=white:s={WIDTH}x{HEIGHT}:r=25:d=2,format=yuv420p"
    for name, change, said in (
        ("a fade of 25 frames", "fade=t=out:s=12:n=25", 0),
        ("a fade of 3", "fade=t=out:s=12:n=3", 1),
        ("a flash of 3", "drawbox=c=black:t=fill:enable='between(n,12,14)'", 2),
    ):
        graph = f"{white},{change},scdet[v]"
        logged = run(FFMPEG, "-filter_complex", graph, "-map", "[v]", "-f", "null", "-").stderr
        check(f"{name}: cuts marked", min(logged.count(b"lavfi.scd.time"), 2), said)


def another_codec() -> None:
    """H.264's keyframe dropped alike."""
    scenes("cut.mp4", (20, 20), "25")
    x264 = ("-an", "-c:v", "libx264", "-bf", "0", "-g", "999", "-sc_threshold", "0")
    keys = ("-force_key_frames", "expr:eq(n,20)", "-bsf:v", "noise=drop='eq(n\\,20)'")
    ffmpeg("-i", "cut.mp4", *x264, *keys, "h264.mkv")
    check("H.264: some of the 39 frames left are lost", len(frames("h264.mkv")) < 39, True)


def ffmans() -> None:
    """``--vfx datamosh``, at a constant rate and at a varying one, its heals, and with no cut."""

    def mosh(source: str, spec: str) -> str:
        args = ("convert", "-i", source, "--vfx", spec, "-o", "o.mkv", "-y")
        done = run(PYTHON, "-m", "ffman", *args)
        if done.returncode:
            sys.exit(done.stderr.decode())
        return done.stderr.decode()

    mosh("in.mp4", "datamosh")
    check("ffman's, frames", len(frames("o.mkv")), 69)
    check("ffman's, the frame before each cut held", repeats("o.mkv"), [37, 49])
    check("ffman's, melted", [melts("o.mkv", "in.mp4", n) for n in (38, 50)], [True, True])
    slow = "settb=1/1000,setpts='if(lt(N,60),N*1000/60,1000+(N-60)*100)'"
    scenes("varying.mp4", (30, 90), "60", slow)
    mosh("varying.mp4", "datamosh")
    check("ffman's at a varying rate, frames of 120", len(frames("o.mkv")), 119)
    ffmpeg("-i", "varying.mp4", "-fps_mode", "cfr", "-r", "1440/83", *LOSSLESS, "average.mp4")
    apart = {frame.tobytes() for frame in frames("average.mp4")}
    check("at its average rate, some are lost", len(apart) < 100, True)
    scenes("whole.mp4", (20,), "25")
    told = mosh("whole.mp4", "datamosh")
    check("ffman's with no cut, said", "no scene cut found" in told, True)
    check("and left as it is", bool((frames("o.mkv") == frames("whole.mp4")).all()), True)


def main() -> None:
    """Each, in a folder of its own."""
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        as_written()
        in_time()
        by_numbers()
        mistakes()
        another_codec()
        ffmans()
        os.chdir("/")
    if FAILED:
        sys.exit(f"differ: {', '.join(FAILED)}")


if __name__ == "__main__":
    main()
