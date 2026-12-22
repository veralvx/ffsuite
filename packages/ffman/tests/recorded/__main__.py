"""Record the texts anew (``__init__``): each case's file written, one of no case removed."""

from tests.recorded import KINDS, TEXTS

for kind, cases in KINDS.items():
    folder = TEXTS / kind
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in cases.items():
        _ = (folder / f"{name}.txt").write_text(text(), encoding="utf-8")
    for path in folder.iterdir():
        if path.stem not in cases:
            path.unlink()
