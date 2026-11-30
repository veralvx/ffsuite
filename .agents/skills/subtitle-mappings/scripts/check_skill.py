"""Self-check for `.agents/skills/subtitle-mappings/SKILL.md`.

Validates:
1. Frontmatter: allowed keys (`name`, `description`), kebab-case `name` <= 64 chars,
   `description` <= 1024 chars with no angle brackets, and all relative markdown links exist.
2. Code snippet (`to_cs`): exact half-up rounding to centiseconds, non-negative, monotonic.
3. Example 1: runs the exact `srt` block from `SKILL.md` through `ffmpeg` into WebVTT (unescaped
   `<` and `&`, dropped `< C >` on round-trip) and ASS (separate start/duration rounding creating
   the 10 ms overlap `1.01 -> 2.01` / `2.00 -> 3.00`).
4. Example 2: runs the exact `json` block (`OpenAI API verbose_json`) and the equivalent
   `--highlight_words` SubRip through `ffman.subs.ingest.ingest`, asserting identical chunks and
   word timings.

Usage: python3 scripts/check_skill.py FFMPEG PYTHON
"""

import json
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from readers import converted

FFMPEG, PYTHON = sys.argv[1], sys.argv[2]
SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_MD = SKILL_DIR / "SKILL.md"


def _check_frontmatter(text: str) -> None:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md missing YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, sep, val = line.partition(":")
        assert sep == ":", f"Malformed frontmatter line: {line!r}"
        fields[key.strip()] = val.strip()
    assert set(fields) == {"name", "description"}, f"Unexpected frontmatter keys: {set(fields)}"
    name, desc = fields["name"], fields["description"]
    assert name == "subtitle-mappings", f"Unexpected name: {name!r}"
    assert re.fullmatch(r"[a-z0-9-]+", name) and len(name) <= 64
    assert 0 < len(desc) <= 1024, f"Description length {len(desc)} out of bounds"
    assert "<" not in desc and ">" not in desc, "Angle brackets forbidden in description"
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
        if not target.startswith(("http://", "https://")):
            assert (SKILL_DIR / target).exists(), f"Broken relative link in SKILL.md: {target}"


def _extract_block(text: str, lang: str) -> str:
    match = re.search(rf"```{re.escape(lang)}\n(.*?)```", text, re.DOTALL)
    assert match, f"Missing ```{lang} block in SKILL.md"
    return textwrap.dedent(match.group(1))


def _check_to_cs(text: str) -> None:
    ns: dict[str, object] = {}
    exec(_extract_block(text, "python"), ns)  # noqa: S102 -- checking SKILL.md's own snippet
    to_cs = ns["to_cs"]
    assert callable(to_cs)
    assert to_cs(1006) == 101
    assert to_cs(2004) == 200
    assert to_cs(2005) == 201
    assert to_cs(3000) == 300
    assert to_cs(-5) == 0
    prev = 0
    for ms in range(0, 5000):
        cur = to_cs(ms)
        assert isinstance(cur, int) and cur >= prev
        prev = cur


def _check_example1(text: str) -> None:
    srt_text = _extract_block(text, "srt")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        src = work / "in.srt"
        _ = src.write_text(srt_text, encoding="utf-8")
        vtt_text, _ = converted(FFMPEG, src, work / "out.vtt")
        assert "A & B < C > D" in vtt_text, f"Expected unescaped VTT text, got: {vtt_text!r}"
        back_srt, _ = converted(FFMPEG, work / "out.vtt", work / "back.srt")
        assert "A & B  D" in back_srt, f"Expected dropped < C > on round-trip, got: {back_srt!r}"
        ass_text, _ = converted(FFMPEG, src, work / "out.ass")
        assert "0:00:01.01,0:00:02.01," in ass_text, f"Unexpected ASS cue 1: {ass_text!r}"
        assert "0:00:02.00,0:00:03.00," in ass_text, f"Unexpected ASS cue 2: {ass_text!r}"


def _ingest(fmt: str, data: str) -> dict[str, object]:
    code = (
        "import json, sys; from ffman.subs.ingest import ingest; "
        "t = ingest('a.' + sys.argv[1], sys.stdin.buffer.read()); "
        "print(json.dumps({'source': t.source, 'chunks': [(c.start, c.end, c.text) for c in t.chunks], "
        "'words': [(w.start, w.end, w.text) for w in t.words]}))"
    )
    proc = subprocess.run(
        [PYTHON, "-c", code, fmt],
        input=data.encode(),
        capture_output=True,
        check=True,
    )
    return json.loads(proc.stdout.decode())


def _check_example2(text: str) -> None:
    verbose_json = _extract_block(text, "json")
    hl_srt = (
        "1\n00:00:01,000 --> 00:00:01,500\n<u>one</u> two three\n\n"
        "2\n00:00:01,500 --> 00:00:01,800\none <u>two</u> three\n\n"
        "3\n00:00:01,800 --> 00:00:02,000\none two <u>three</u>\n"
    )
    got_json = _ingest("json", verbose_json)
    got_srt = _ingest("srt", hl_srt)
    expected_chunks = [[1000, 2000, "one two three"]]
    expected_words = [[1000, 1500, "one"], [1500, 1800, "two"], [1800, 2000, "three"]]
    assert got_json["source"] == "OpenAI API verbose_json"
    assert got_json["chunks"] == expected_chunks == got_srt["chunks"]
    assert got_json["words"] == expected_words == got_srt["words"]


def main() -> None:
    text = SKILL_MD.read_text(encoding="utf-8")
    _check_frontmatter(text)
    _check_to_cs(text)
    _check_example1(text)
    _check_example2(text)
    print("OK")


if __name__ == "__main__":
    main()
