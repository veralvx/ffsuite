"""What survived, and whether it may: mutmut's surviving mutants against the equivalent ones.

A mutant no test can fail is equivalent: it reads the same. mutmut's own answer, a pragma, blinds
the whole line; here each runs, and one that survives is let through only by a rule of the three
below, or by an entry of the package's list (``equivalent/<package>.toml``): its function, its
line before and after, how many of them, and why no input tells them apart. A listed one that is
killed, or gone, is stale, and fails too: an entry cannot say which of a function's equal lines.
"""

import ast
import re
import tomllib
from collections import Counter
from collections.abc import Container, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Final, cast

LISTS: Final = Path(__file__).resolve().parent / "equivalent"
KILLED: Final = frozenset({"killed", "timeout"})  # an endless loop is caught by its timeout

_CAST: Final = re.compile(
    r"""(?<![\w.])cast\(\s*(?:None|"[^"]*"|'[^']*'|[\w.]+(?:\[[^()]*?\])?),"""
)
_ARGS: Final = r"(?:[^()]|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))*?"  # calls in them, three deep
_STRICT: Final = re.compile(rf"(?<![\w.])zip\(({_ARGS}),\s*(?:strict=(?:True|False|None))?\s*\)")
_CODEC: Final = re.compile(
    r'\b(?:encode|decode|getincrementaldecoder)\("(?:utf-8|utf-16|utf-16-le|utf-16-be|ascii|latin-1)"',
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Mutant:
    """One mutant: its function, and its lines before and after."""

    name: str  # mutmut's, for `mutmut show`
    status: str
    function: str  # its module and function, as the source names them
    old: str
    new: str

    @property
    def change(self) -> tuple[str, str, str]:
        """What an equivalent is listed by: a mutant's number moves with each edit."""
        return self.function, self.old, self.new


def by_rule(old: str, new: str) -> bool:
    """Whether the change is one of a kind no test can see.

    ``cast``'s type, which it never reads (``typing``); ``zip``'s ``strict=True``, on sequences of
    one length by construction -- it states so, and a test cannot unmake it; a codec's name in
    another case, which ``codecs`` folds.
    """
    if "cast(" in old and _CAST.sub("cast(_,", old) == _CAST.sub("cast(_,", new):
        return True
    if "strict=True" in old and _STRICT.sub(r"zip(\1)", old) == _STRICT.sub(r"zip(\1)", new):
        return True
    return _CODEC.sub(_folded, old) == _CODEC.sub(_folded, new)


def _folded(codec: re.Match[str]) -> str:
    return codec[0].lower()


def _source_name(name: str) -> tuple[str, str, str]:
    """mutmut's name as its module, its function's stem in the mutated file, and its own name."""
    module, _, mangled = name.rpartition(".")
    stem = mangled.partition("__mutmut_")[0]
    plain = stem.removeprefix("x_") if stem.startswith("x_") else stem.removeprefix("xǁ")
    return module, stem, plain.replace("ǁ", ".")


def _function(name: str) -> str:
    module, _, plain = _source_name(name)
    return f"{module}.{plain}"


def _bodies(path: Path, wanted: set[str]) -> dict[str, list[str]]:
    """The lines of each function wanted, by its name in the mutated file, its ``def`` line cut."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    return {
        node.name: [line.strip() for line in lines[node.lineno - 1 : node.end_lineno]]
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in wanted
    }


def _changed(before: list[str], after: list[str], names: tuple[str, str]) -> tuple[str, str]:
    """The lines that differ, joined, the ``def``'s own name read as one."""
    after = [line.replace(names[1], names[0]) for line in after]
    codes = SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes()
    spans = [code for code in codes if code[0] != "equal"]
    return (
        "\n".join(line for _, a, b, _, _ in spans for line in before[a:b]),
        "\n".join(line for _, _, _, c, d in spans for line in after[c:d]),
    )


def read(results: str, mutated: Path, functions: Container[str] = ()) -> list[Mutant]:
    """The mutants ``mutmut results`` lists as not killed, and all of ``functions``, with changes.

    ``mutated`` is the tree mutmut wrote: each function there beside its mutants.
    """
    found = [
        (name, status)
        for name, _, status in (line.strip().partition(": ") for line in results.splitlines())
        if "__mutmut_" in name and (status not in KILLED or _function(name) in functions)
    ]
    by_module: dict[str, set[str]] = {}
    for name, _ in found:
        module, stem, _ = _source_name(name)
        by_module.setdefault(module, set()).update(
            (f"{stem}__mutmut_orig", name.rpartition(".")[2])
        )
    bodies = {m: _bodies(_file(mutated, m), wanted) for m, wanted in by_module.items()}
    mutants: list[Mutant] = []
    for name, status in found:
        module, stem, _ = _source_name(name)
        names = f"{stem}__mutmut_orig", name.rpartition(".")[2]
        old, new = _changed(bodies[module][names[0]], bodies[module][names[1]], names)
        mutants.append(Mutant(name, status, _function(name), old, new))
    return mutants


def _file(mutated: Path, module: str) -> Path:
    path = mutated.joinpath(*module.split("."))
    package = path / "__init__.py"
    return package if package.is_file() else path.with_suffix(".py")


def listed(path: Path) -> Counter[tuple[str, str, str]]:
    """The package's equivalent mutants, and how many of each: an entry without a why is refused."""
    if not path.is_file():
        return Counter()
    table = tomllib.loads(path.read_text(encoding="utf-8"))
    entries = Counter[tuple[str, str, str]]()
    for entry in cast("list[dict[str, object]]", table.get("equivalent", [])):
        function, old, new = (cast("str", entry[key]).strip() for key in ("in", "from", "to"))
        if not cast("str", entry["why"]).strip():
            message = f"{path.name}: {function}: no why"
            raise ValueError(message)
        entries[function, old, new] += cast("int", entry.get("times", 1))
    return entries


def judged(
    mutants: Iterable[Mutant], accepted: Counter[tuple[str, str, str]]
) -> tuple[list[Mutant], int, list[tuple[str, str, str]]]:
    """The mutants nothing accounts for, how many are equivalent, and the entries gone stale."""
    mutants = list(mutants)
    killed = {mutant.change for mutant in mutants if mutant.status in KILLED}
    owed = Counter(accepted)
    unkilled: list[Mutant] = []
    equivalent = 0
    for mutant in mutants:
        if mutant.status in KILLED:
            continue
        if mutant.status == "survived" and by_rule(mutant.old, mutant.new):
            equivalent += 1
        elif mutant.status == "survived" and owed[mutant.change] > 0:
            owed[mutant.change] -= 1
            equivalent += 1
        else:
            unkilled.append(mutant)
    stale = sorted(change for change in accepted if owed[change] > 0 or change in killed)
    return unkilled, equivalent, stale
