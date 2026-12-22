"""``python -m tests.mutation PACKAGE...``: mutmut over each package, then the verdict.

mutmut exits 0 whatever survives, so the verdict is here: exit 1 on a mutant neither killed nor
equivalent (``judge.py``). It keeps its results in ``packages/<package>/mutants``: a second run
tests again only what a changed function or test file may alter; ``--judge`` runs none.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Final, cast

from tests.mutation.judge import LISTS, judged, left, listed

PACKAGES: Final = Path(__file__).resolve().parents[3]
# no worker prunes pytest's old temporary folders, which all share: two at once warn, an error
# (filterwarnings) after the tests, and the mutant has no verdict (1 to 5 of ffman's 11,318 a run)
_UNPRUNED: Final = "-o tmp_path_retention_count=1000000 -o tmp_path_retention_policy=none"


def _mutmut(folder: Path, *args: str) -> str:
    """``mutmut``'s stdout, run where its configuration is: the package's folder."""
    command = [sys.executable, "-m", "mutmut", *args]
    return subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, text=True, check=True).stdout  # noqa: S603 -- mutmut


def _run(folder: Path) -> None:
    """``mutmut run``, its tests' temporary folders in one of their own, gone after it."""
    options = f"{os.environ.get('PYTEST_ADDOPTS', '')} {_UNPRUNED}"
    with tempfile.TemporaryDirectory() as root:
        env = os.environ | {"PYTEST_DEBUG_TEMPROOT": root, "PYTEST_ADDOPTS": options}
        _ = subprocess.run([sys.executable, "-m", "mutmut", "run"], cwd=folder, env=env, check=True)


def verdict(package: str) -> bool:
    """Whether every mutant of ``package`` is killed or equivalent, each other one printed."""
    folder = PACKAGES / package
    results = _mutmut(folder, "results", "--all", "true")
    total = sum("__mutmut_" in line for line in results.splitlines())
    mutants = left(results, folder / "mutants" / "src")
    unkilled, equivalent, stale = judged(mutants, listed(LISTS / f"{package}.toml"))
    lines = [f"{m.name}: {m.status}\n- {m.old}\n+ {m.new}" for m in unkilled]
    lines += [
        f"stale: {function}'s, listed as equivalent, is killed or gone\n- {old}\n+ {new}"
        for function, old, new in stale
    ]
    killed, count = total - len(mutants), len(unkilled)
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
    args = parser.parse_args(argv)
    passed = True
    for package in cast("list[str]", args.packages):
        folder = PACKAGES / package
        if not cast("bool", args.judge):
            _run(folder)
        passed &= verdict(package)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
