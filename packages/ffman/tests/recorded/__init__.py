"""What ffman writes, whole: ``fixtures/recorded/KIND/CASE.txt``, held by test_recorded.

The jobs' commands, the graphs, the scripts, the help, every number, option and label: what a test
of a fragment leaves out. Each text is the bash ffman's, as the port proved it
(docs/ffman-python.md, G1) and docs/decisions.md has since decided; the suite measures what the
tools draw of it. A deliberate change re-records them -- ``python -m tests.recorded``, from
packages/ffman -- its diff read as the change, against the row that states it.
"""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Final

from tests.recorded import commands, graphs, helps, scripts

TEXTS: Final = Path(__file__).parent.parent / "fixtures" / "recorded"
KINDS: Final[dict[str, Mapping[str, Callable[[], str]]]] = {
    "commands": commands.CASES,
    "graphs": graphs.CASES,
    "helps": helps.CASES,
    "scripts": scripts.CASES,
}
