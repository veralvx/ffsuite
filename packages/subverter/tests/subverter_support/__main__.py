"""Record the conversions anew (``conversions``): each source's file written, one of none removed."""

from subverter_support.conversions import FILES, TEXTS, converted

TEXTS.mkdir(exist_ok=True)
for source in FILES:
    _ = (TEXTS / f"{source}.txt").write_text(converted(source), encoding="utf-8")
for path in TEXTS.iterdir():
    if path.stem not in FILES:
        path.unlink()
