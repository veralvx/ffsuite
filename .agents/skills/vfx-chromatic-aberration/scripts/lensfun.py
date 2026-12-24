"""vfx-chromatic-aberration's SKILL.md, its figures of lensfun's database counted again.

    python3 lensfun.py FOLDER

FOLDER: a checkout's ``data/db``, its XML files (https://github.com/lensfun/lensfun; the skill's are
of its revision 4305b30). Each entry is a lens at a focal length: how much farther from the centre
than green it puts red and blue, at the corner (``include/lensfun/lensfun.h.in``: the radius is 1 at
half the shorter side; ``linear``: r k; ``poly3``: r (b r^2 + c r + v)).
"""

import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median, quantiles


def ratio(text: str) -> float:
    """An aspect ratio, ``3:2`` or a number, by the longer side."""
    across, _, down = text.partition(":")
    value = float(across) / float(down or 1)
    return max(value, 1 / value)


def main() -> None:
    """The counts, a line each."""
    apart: list[float] = []  # red's magnification less blue's, %
    bent = aside = 0
    for path in sorted(Path(sys.argv[1]).glob("*.xml")):
        for lens in ET.parse(path).getroot().iter("lens"):
            own = lens.findtext("aspect-ratio") or "3:2"
            for shot in lens.iter("calibration"):
                corner = math.hypot(1, ratio(shot.get("aspect-ratio") or own))
                for tca in shot.iter("tca"):
                    held = {k: float(v) for k, v in tca.attrib.items() if k != "model"}
                    if tca.get("model") == "linear":
                        red, blue = held.get("kr", 1), held.get("kb", 1)
                    else:
                        red, blue = (
                            held.get(f"b{c}", 0) * corner**2
                            + held.get(f"c{c}", 0) * corner
                            + held.get(f"v{c}", 1)
                            for c in "rb"
                        )
                    apart.append(100 * (red - blue))
                    bent += any(held.get(k) for k in ("br", "cr", "bb", "cb"))
                    aside += (red - 1) * (blue - 1) > 0
    count, sizes = len(apart), [abs(a) for a in apart]
    print(f"entries: {count}")
    print(f"red to blue, %: median {median(sizes):.3f}, 95 in 100 under {quantiles(sizes, n=20)[-1]:.3f},"
          f" most {max(sizes):.3f}")
    print(f"red the larger: {sum(a > 0 for a in apart) / count:.1%}")
    print(f"both on one side of green: {aside / count:.1%}; with higher terms: {bent / count:.1%}")
    for share in (1, 2):
        print(f"{share} px at 1920x1080 or more: {sum(s >= share / 9.6 for s in sizes) / count:.2%}")


if __name__ == "__main__":
    main()
