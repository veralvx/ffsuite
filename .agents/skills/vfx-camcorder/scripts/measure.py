"""vfx-camcorder's SKILL.md: its commands run as written, ffprobe's rates and ffman's stamp measured.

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
AT = "camcorder:date=1999-07-04,time=17:30:00"
FAILED: list[str] = []


def check(name: str, measured: object, said: object) -> None:
    """A figure beside the skill's."""
    good = measured == said
    print(f"{'ok  ' if good else 'DIFF'} {name}: {measured} (said {said})")
    if not good:
        FAILED.append(name)


def ffmpeg(*args: str) -> bytes:
    """ffmpeg's stdout; it must succeed."""
    done = subprocess.run([FFMPEG, "-v", "error", "-y", *args], capture_output=True, check=False)
    if done.returncode:
        sys.exit(f"ffmpeg {shlex.join(args)}\n{done.stderr.decode()}")
    return done.stdout


def black(name: str, size: str, rate: int, seconds: float, *more: str) -> None:
    """A black clip."""
    ffmpeg("-f", "lavfi", "-i", f"color=black:s={size}:r={rate}:d={seconds}", *more, name)


def frames(name: str, width: int, height: int, *filters: str) -> np.ndarray:
    """Each frame's grey, through ``filters``."""
    chain = ",".join((*filters, "format=gray"))
    whole = ffmpeg("-i", name, "-vf", chain, "-fps_mode", "passthrough", "-f", "rawvideo", "-")
    return np.frombuffer(whole, np.uint8).reshape(-1, height, width).astype(int)


def stamped(source: str, spec: str = AT, zone: str = "UTC") -> None:
    """ffman's, to o.mkv."""
    argv = [PYTHON, "-m", "ffman", "convert", "-i", source, "--vfx", spec, "-o", "o.mkv", "-y"]
    done = subprocess.run(argv, capture_output=True, check=False, env=os.environ | {"TZ": zone})
    if done.returncode:
        sys.exit(done.stderr.decode())


def as_written() -> None:
    """The skill's command: each second as the same text written out."""
    black("in.mp4", "1280x720", 5, 12, "-c:v", "libx264", "-qp", "0")
    block = re.findall(r"```sh\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.DOTALL)[0]
    command = block.replace("ffmpeg -i", f"{shlex.quote(FFMPEG)} -v error -y -i")
    command = command.replace("-c:a copy", "-c:v libx264 -qp 0")
    subprocess.run(["sh", "-ec", command], check=True)
    shown = frames("out.mp4", 1280, 720)
    look = "font=monospace:fontsize=h/18:fontcolor=white:borderw=3:x=w-tw-h/18"
    for second, hour, day in ((0, r"11\:59\:50 PM", "DEC 31 1999"), (10, r"12\:00\:00 AM", "JAN  1 2000")):
        written = (
            f"drawtext=text='{hour}':{look}:y=h*17/18-h/15-lh,drawtext=text='{day}':{look}:y=h*17/18-lh"
        )
        same = np.abs(shown[5 * second] - frames("in.mp4", 1280, 720, written)[0]).max() <= 2
        check(f"as written, {second} s on: {day}", bool(same), True)


def beside() -> None:
    """What the skill says to change: the counter, and an upright picture's sizes."""
    text = SKILL.read_text(encoding="utf-8")
    counter = re.findall(r"`'(%\{pts:gmtime:0:[^']*)'`", text)[0]
    Path("counter.txt").write_text(counter, encoding="utf-8")
    look = "font=monospace:fontsize=h/18:fontcolor=white"
    told = frames("in.mp4", 1280, 720, f"drawtext=textfile=counter.txt:{look}")[55]
    same = np.abs(told - frames("in.mp4", 1280, 720, rf"drawtext=text='0\:00\:11':{look}")[0]).max()
    check("the counter, 11 s on: 0:00:11", bool(same <= 2), True)
    size, day = re.findall(r"`(fontsize=w/18:[^`]*)`, the date's `(y=[^`]*)`", text)[0]
    black("up.mkv", "540x960", 5, 0.4, "-c:v", "ffv1")
    line = "drawtext=font=monospace:fontcolor=white"
    hour = rf"{line}:text='11\:59\:50 PM':{size}"
    date = f"{line}:text='DEC 31 1999':{size.partition(':y=')[0]}:{day}"
    lit = frames("up.mkv", 540, 960, hour, date)[0] > 200
    across, down = np.flatnonzero(lit.any(0)), np.flatnonzero(lit.any(1))
    check("upright, 30 px from the right", round(539 - int(across[-1]), -1), 30)
    check("two lines of 36 px a step", bool(36 < down[-1] - down[0] < 72), True)


def rates() -> None:
    """What ffprobe tells of a raw H.264's rate."""
    entries = ("-show_entries", "stream=r_frame_rate,avg_frame_rate", "-of", "csv=p=0")
    for rate in (15, 24, 50):
        black("raw.h264", "160x90", rate, 1, "-c:v", "libx264")
        argv = ["ffprobe", "-v", "error", *entries, "raw.h264"]
        told = subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()
        check(f"a raw H.264 of {rate}: its shortest frame's rate, its average", told, f"{2 * rate}/1,25/1")


def edges(width: int, height: int, *filters: str) -> tuple[np.ndarray, np.ndarray]:
    """The lit columns of the stamp's top line, and of its last."""
    lit = frames("o.mkv", width, height, *filters)[0] > 200
    return np.flatnonzero(lit[: height // 6].any(0)), np.flatnonzero(lit[-height // 10 :].any(0))


def ffmans() -> None:
    """``--vfx camcorder``: its margins and shape, on tall and unsquare pictures, and its end."""
    lossless = ("-c:v", "ffv1")
    black("in.mkv", "1280x720", 5, 0.4, *lossless)
    stamped("in.mkv")
    top, last = edges(1280, 720)
    check("its margins, of 40 px", (round(int(top[0]), -1), round(1279 - int(last[-1]), -1)), (40, 40))
    black("in.mkv", "640x720", 5, 0.4, "-vf", "setsar=2", *lossless)
    stamped("in.mkv")
    wide, _ = edges(1280, 720, "scale=1280:720")
    check("on pixels twice as wide, within 4 px", int(np.abs(wide[[0, -1]] - top[[0, -1]]).max()) <= 4, True)
    black("in.mkv", "540x1200", 5, 0.4, *lossless)
    stamped("in.mkv")
    lit = frames("o.mkv", 540, 1200)[0] > 200
    gaps = [int(np.diff(np.flatnonzero(part.any(0))).max()) for part in (lit[:200], lit[-40:])]
    check("at 9:20, its marks a fifth of the width apart", min(gaps) > 540 // 5, True)
    black("in.h264", "160x90", 15, 20, "-c:v", "libx264")
    stamped("in.h264")
    check("a raw H.264 of 15 a second, stamped to its end", int(frames("o.mkv", 160, 90)[-1].max()) > 200, True)


def zones() -> None:
    """An iPhone's own time is no zone's to move; a creation time is UTC's."""
    made = ("-c:v", "libx264", "-movflags", "use_metadata_tags", "-metadata")
    for name, tag, moved in (
        ("an iPhone's", "com.apple.quicktime.creationdate=2023-07-14T09:05:00+0800", False),
        ("a creation time's", "creation_time=2023-07-14T09:05:00Z", True),
    ):
        still = made if "apple" in tag else ("-c:v", "libx264", "-metadata")
        black("in.mov", "320x180", 5, 0.4, *still, tag)
        shown = []
        for zone in ("UTC", "JST-9"):
            stamped("in.mov", "camcorder", zone)
            shown.append(frames("o.mkv", 320, 180)[0])
        check(f"{name}, moved by the machine's zone", bool((shown[0] != shown[1]).any()), moved)


def cost() -> None:
    """36,000 seconds of script, beside one: what each adds to a frame."""
    code = (
        "from fractions import Fraction; from pathlib import Path; import ffman\n"
        "from ffman.effects.camcorder import script; from ffman.effects.frame import Frame\n"
        "from ffman.media.probe import Video\n"
        "f = Frame.resized(320, 180, Video('h264', 320, 180, *(None,) * 12))\n"
        "for n in (1, 36000): Path(f'{n}.ass').write_text(script(0, Fraction(n), f))\n"
        "print(Path(ffman.__file__).parent / 'fonts')"
    )
    fonts = subprocess.run([PYTHON, "-c", code], capture_output=True, text=True, check=True)
    took = []
    for n in (1, 36000):
        drawn = f"ass={n}.ass:fontsdir={fonts.stdout.strip()}"
        clip = ("-f", "lavfi", "-i", "color=gray:s=320x180:r=5000:d=1")
        told = subprocess.run(
            [FFMPEG, "-hide_banner", "-benchmark", *clip, "-vf", drawn, "-f", "null", "-"],
            capture_output=True, text=True, check=True,
        ).stderr
        took.append(float(re.findall(r"rtime=([0-9.]+)s", told)[0]))
    added = (took[1] - took[0]) / 5000 * 1000
    print(f"     36,000 seconds of script add {added:.2f} ms a frame")
    check("under two milliseconds a frame, on a busy machine too", added < 2, True)


def main() -> None:
    """Each, in a folder of its own."""
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        as_written()
        beside()
        rates()
        ffmans()
        zones()
        cost()
        os.chdir("/")
    if FAILED:
        sys.exit(f"differ: {', '.join(FAILED)}")


if __name__ == "__main__":
    main()
