"""The mutation gate's judgement (``tests/mutation/judge.py``): what a surviving mutant may be."""

import os
import runpy
import subprocess
import sys
from collections import Counter
from pathlib import Path
from pkgutil import resolve_name
from types import ModuleType
from typing import Final

import pytest

from tests.mutation import apart, timed
from tests.mutation.judge import LISTS, Mutant, by_rule, judged, listed, read

_MUTATED: Final = """\
from subverter import thing


def f(a, b=1):
    return trampoline(a, b)

def x_f__mutmut_orig(a, b=1):
    x = a + b
    return x

def x_f__mutmut_1(a, b=1):
    x = a - b
    return x

def x_f__mutmut_2(a, b=1):
    x = a + b
    return None

class C:
    def xǁCǁg__mutmut_orig(self):
        return h(1, 2)

    def xǁCǁg__mutmut_1(self):
        return h(1, )
"""
_RESULTS: Final = """\
To apply a mutant on disk:
    mutmut apply <id>

    pkg.mod.x_f__mutmut_1: killed
    pkg.mod.x_f__mutmut_2: survived
    pkg.mod.xǁCǁg__mutmut_1: no tests
    pkg.x_f__mutmut_1: survived
    pkg.x_f__mutmut_2: timeout
"""


def test_read_takes_each_mutant_not_killed_with_its_change(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    for name in ("mod", "__init__"):
        _ = (tmp_path / "pkg" / f"{name}.py").write_text(_MUTATED, encoding="utf-8")
    assert read(_RESULTS, tmp_path) == [
        Mutant("pkg.mod.x_f__mutmut_2", "survived", "pkg.mod.f", "return x", "return None"),
        Mutant(
            "pkg.mod.xǁCǁg__mutmut_1", "no tests", "pkg.mod.C.g", "return h(1, 2)", "return h(1, )"
        ),
        Mutant("pkg.x_f__mutmut_1", "survived", "pkg.f", "x = a + b", "x = a - b"),
    ]


@pytest.mark.parametrize(
    ("old", "new", "equivalent"),
    [
        ('x = cast("str", y)', "x = cast(None, y)", True),
        ('x = cast("dict[str, object]", y)', 'x = cast("XXdict[str, object]XX", y)', True),
        ('x = cast("str", y)', 'x = cast("str", None)', False),
        ('x = cast("str", y) + "a"', 'x = cast("str", y) + "A"', False),
        ("zip(a, b, strict=True)", "zip(a, b, strict=None)", True),
        ("zip(a, b, strict=True)", "zip(a, b, strict=False)", True),
        ("zip(a, b, strict=True)", "zip(a, b, )", True),
        ("zip(a, b, strict=True)", "zip(a, None, strict=True)", False),
        ("zip(a, b, strict=True)", "zip(a, strict=True)", False),
        ("path.resolve(strict=True)", "path.resolve(strict=False)", False),
        ('a.encode("utf-8")', 'a.encode("UTF-8")', True),
        ('a.encode("utf-8")', 'a.encode("XXutf-8XX")', False),
        ("zip(f(a), g(b, (1, 2)), strict=True)", "zip(f(a), g(b, (1, 2)), strict=None)", True),
        ("zip(a, b, strict=True), f(x, strict=True)", "zip(a, b, strict=True), f(x, )", False),
        ('self.cast("a", y)', 'self.cast("b", y)', False),
        ('if name == "utf-8":', 'if name == "UTF-8":', False),
        ('["-sub_charenc", "utf-8"]', '["-sub_charenc", "UTF-8"]', False),
        ('a.encode("utf-8", "strict")', 'a.encode("utf-8", "STRICT")', False),
    ],
)
def test_by_rule_lets_through_only_what_no_test_can_see(
    old: str, new: str, *, equivalent: bool
) -> None:
    assert by_rule(old, new) is equivalent


def _mutant(new: str, status: str = "survived") -> Mutant:
    return Mutant("m.x_f__mutmut_1", status, "m.f", "old", new)


def test_judged_accounts_for_each_mutant_once_and_names_a_stale_entry() -> None:
    accepted = Counter({("m.f", "old", "a"): 1, ("m.f", "old", "gone"): 1})
    twice, untested = [_mutant("a"), _mutant("a")], _mutant("gone", "no tests")
    assert judged([*twice, untested, _mutant("b")], accepted) == (
        [twice[1], untested, _mutant("b")],  # listed once; never run; not listed
        1,
        [("m.f", "old", "gone")],
    )


def test_an_entry_for_a_change_killed_elsewhere_in_its_function_is_stale() -> None:
    """It cannot say which of two equal lines it is for: the verdicts swapped would pass."""
    accepted = Counter({("m.f", "old", "a"): 1})
    assert judged([_mutant("a"), _mutant("a", "killed")], accepted) == (
        [],
        1,
        [("m.f", "old", "a")],
    )


def test_an_entry_is_read_as_a_mutants_change_and_states_its_why(tmp_path: Path) -> None:
    entry = '[[equivalent]]\nin = "m.f"\nfrom = "old"\nto = "new"\ntimes = 2\nwhy = "{}"\n'
    path = tmp_path / "p.toml"
    _ = path.write_text(entry.format("same"), encoding="utf-8")
    assert listed(path) == {("m.f", "old", "new"): 2}
    _ = path.write_text(entry.format(" "), encoding="utf-8")
    with pytest.raises(ValueError, match=r"p\.toml: m\.f: no why"):
        _ = listed(path)
    assert listed(tmp_path / "none.toml") == Counter()


@pytest.mark.parametrize("path", sorted(LISTS.glob("*.toml")), ids=str)
def test_each_list_is_a_packages_and_reads(path: Path) -> None:
    assert (path.parents[4] / path.stem / "pyproject.toml").is_file()
    assert listed(path)


@pytest.mark.parametrize("given", [False, True])
def test_each_run_s_temporary_folders_are_apart(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, given: bool
) -> None:
    root = "PYTEST_DEBUG_TEMPROOT"
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", None)  # read from TMPDIR anew
    monkeypatch.delenv(root, raising=False)
    if given:
        monkeypatch.setenv(root, str(tmp_path))
    before = os.environ.get(root)
    apart.pytest_configure()
    made = Path(os.environ[root])
    assert (made.parent, made.is_dir()) == (tmp_path, True)
    apart.pytest_unconfigure()
    assert (os.environ.get(root), made.exists()) == (before, False)


@pytest.mark.parametrize("plugin", [(), ("-p", "registered")])
def test_a_property_passes_in_a_worker(plugin: tuple[str, ...]) -> None:
    """By ``registered``: without it, a run after mutmut's ``gc.freeze`` fails at its first one."""
    prop = "tests/test_values.py::test_round_half_up_is_the_nearest_halves_up"
    args = ["-q", "--hypothesis-profile=ci", "-p", "no:cacheprovider", *plugin, prop]
    code = "import gc, pytest, sys; "
    code += f"_ = pytest.main(['--collect-only', *{args}]); gc.freeze(); "
    code += f"sys.exit(pytest.main({args}))"
    package = Path(__file__).parents[1]
    # Nix's Python holds none of its packages: this run's path given on
    path = os.pathsep.join((str(package / "tests" / "mutation"), *filter(None, sys.path)))
    ran = subprocess.run(  # noqa: S603 -- this Python
        [sys.executable, "-c", code],
        cwd=package,
        env=os.environ | {"PYTHONPATH": path},
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    assert (ran.returncode, "`register_random`" in ran.stdout) == (
        (0, False) if plugin else (1, True)
    )


def test_mutmut_s_timer_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """It signals a process number, whosever it is by then."""
    seen: list[object] = []

    def mutmut(name: str, **_how: object) -> dict[str, object]:
        seen.extend((name, resolve_name(timed.TIMER)))
        return {}

    timer = object()  # mutmut stood in for: Nix's checks run without it
    for name in ("mutmut", "mutmut.workers", "mutmut.workers.isolation"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setattr(
        sys.modules["mutmut.workers.isolation"], "register_timeout", timer, raising=False
    )
    monkeypatch.setattr(runpy, "run_module", mutmut)
    timed.main()
    assert seen == ["mutmut", timed.untimed]
    assert resolve_name(timed.TIMER) is timer
