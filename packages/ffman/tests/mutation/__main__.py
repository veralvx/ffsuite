"""``python -m tests.mutation PACKAGE...``: mutmut over each package, then the verdict.

mutmut exits 0 whatever survives, so the verdict is here: exit 1 on a mutant neither killed nor
equivalent (``judge.py``). Each run is from nothing. ``--again`` keeps the last one's results, in
``packages/<package>/mutants``, and tests what a changed function or test file asks: quick, but no
verdict to trust, for mutmut keeps a kill whose constant, callee, helper or fixture changed.
``--judge`` runs none.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Final, cast

from tests.mutation.judge import LISTS, judged, listed, read

PACKAGES: Final = Path(__file__).resolve().parents[3]


def _mutmut(folder: Path, *args: str) -> str:
    """``mutmut``'s stdout, run where its configuration is: the package's folder."""
    command = [sys.executable, "-m", "mutmut", *args]
    return subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, text=True, check=True).stdout  # noqa: S603 -- mutmut


def _run(folder: Path) -> None:
    """``mutmut run``: its pytests' temporary folders apart, Hypothesis ready (``registered.py``), no timer."""
    path = os.pathsep.join(filter(None, (str(Path(__file__).parent), os.environ.get("PYTHONPATH"))))
    options = f"{os.environ.get('PYTEST_ADDOPTS', '')} -p apart -p registered --timeout=600"
    with tempfile.TemporaryDirectory() as root:  # what a mutant killed outright leaves goes too
        added = {"PYTHONPATH": path, "PYTEST_ADDOPTS": options, "PYTEST_DEBUG_TEMPROOT": root}
        command = [sys.executable, "-m", "timed", "run"]
        _ = subprocess.run(command, cwd=folder, env=os.environ | added, check=True)  # noqa: S603 -- mutmut


def verdict(package: str) -> bool:
    """Whether every mutant of ``package`` is killed or equivalent, each other one printed."""
    folder = PACKAGES / package
    results = _mutmut(folder, "results", "--all", "true")
    total = sum("__mutmut_" in line for line in results.splitlines())
    accepted = listed(LISTS / f"{package}.toml")
    mutants = read(results, folder / "mutants" / "src", {function for function, _, _ in accepted})
    unkilled, equivalent, stale = judged(mutants, accepted)
    lines = [f"{m.name}: {m.status}\n- {m.old}\n+ {m.new}" for m in unkilled]
    lines += [
        f"stale: {function}'s, listed as equivalent, is killed or gone\n- {old}\n+ {new}"
        for function, old, new in stale
    ]
    count = len(unkilled)
    killed = total - equivalent - count
    lines.append(
        f"{package}: {total} mutants, {killed} killed, {equivalent} equivalent, {count} left"
    )
    _ = sys.stdout.write("\n".join(lines) + "\n")
    return total > 0 and not unkilled and not stale


def main(argv: list[str] | None = None) -> int:
    """Each package mutated and judged; 1 when one is left with a mutant."""
    parser = argparse.ArgumentParser(prog="python -m tests.mutation", description=__doc__)
    _ = parser.add_argument("packages", nargs="+", metavar="PACKAGE")
    _ = parser.add_argument("--judge", action="store_true", help="run none: judge the last run's")
    _ = parser.add_argument("--again", action="store_true", help="the last run's results kept")
    args = parser.parse_args(argv)
    passed = True
    for package in cast("list[str]", args.packages):
        folder = PACKAGES / package
        if not cast("bool", args.judge):
            if not cast("bool", args.again):
                shutil.rmtree(folder / "mutants", ignore_errors=True)
            _run(folder)
        passed &= verdict(package)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
