r"""whisper-cli's, OpenAI whisper's, OpenAI API's and WhisperX's JSON: chunks and word timings.

A time is a number (fields.number: a JSON number, or a decimal string); any other value
is no time. A text is the JSON string, or a non-string written as JSON (jq's tostring).

whisper-cli writes each token's bytes as they are and escapes only ``"`` and ``\``
(``cli.cpp``): the file is read as bytes where it is not UTF-8, each character joined across
the texts it spans (``utf8``) -- what still is not, refused by the text's jq path; a tab or
newline, written raw, is text, as its escaped form reads.

OpenAI whisper's ``.segments`` are shaped as WhisperX's, read alike; its result's top-level
``text`` names it (``transcribe.py``: ``dict(text, segments, language)``, ``WriteJSON`` dumping it
whole, ``""`` when nothing is decoded) -- no WhisperX JSON holds one (``asr.py``, ``alignment.py``,
``diarize.py``, ``transcribe.py`` at the tags docs/decisions.md's "Whisper names" row names).

The OpenAI Audio Transcriptions API's ``verbose_json`` (``TranscriptionVerbose``) places word
timings in top-level ``.words`` (``word, start, end``), either beside ``.segments`` (without
per-segment ``words``) or alone (``timestamp_granularities=["word"]``). Beside ``.segments``,
each word is assigned to its timed segment by midpoint (nearest in a gap), grouped by segment
order; alone, each word is its own cue and timing.
"""

import json
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from typing import Final, cast

from subverter._errors import refuse
from subverter.markup import Markup
from subverter.readers.fields import json_int, json_number, ms, number, time_ms
from subverter.readers.utf8 import Errors, Nuls, Source, apart, joined, label, nul_notes
from subverter.transcript import Cue, Reading, Timing

__all__ = ["UNSPACED", "read"]

# Valid JSON whose arrays and objects nest deeper is refused alike on every machine: Python
# 3.14 bounds json's recursion by the thread's C stack, not a fixed count (CPython's
# InternalDocs/stack_protection.md), so what parses varies with the machine -- 100000 levels
# do with a 64 MiB stack, not with 8 MiB. A whisper-cli transcript nests 6 deep.
_DEEPEST: Final = 1000


def read(data: bytes, name: str) -> Reading:
    """A whisper JSON's source name, word timings or not, its cues, its words, its notes."""
    too_deep = f"JSON nested too deeply to be a transcript: {name}"
    try:
        root, errors = _loads(data)
    except ValueError:
        refuse(f"not valid JSON: {name}")
    except RecursionError:  # deeper than this machine's parser holds: deeper than _DEEPEST
        refuse(too_deep)
    if _deeper_than(root, _DEEPEST):
        refuse(too_deep)
    doc, source = _obj(root), Source(name, errors)
    if isinstance(doc.get("transcription"), list):
        return _whisper_cli(doc, source)
    segments = doc.get("segments")
    top_words = doc.get("words")
    if isinstance(segments, list) and (segments or not isinstance(top_words, list)):
        return _segments(doc, source)
    if not isinstance(top_words, list):
        kinds = (
            "a whisper-cli (.transcription), OpenAI API (.words), "
            + "OpenAI whisper or WhisperX (.segments) JSON"
        )
        refuse(f"not {kinds} transcript: {name}")
    return _words_only(cast("list[object]", top_words), source, label(_text(doc.get("language"))))


def _loads(data: bytes) -> tuple[object, Errors]:
    """The JSON's value, and how its strings give back their bytes.

    Its numbers exact; a control character in a string, text. ``strict`` for UTF-8;
    ``surrogateescape`` if the file is not -- each byte no character takes kept as a surrogate,
    U+DC80-DCFF.
    """
    try:
        return _parsed(data), "strict"
    except UnicodeDecodeError:  # -ojf's tokens, a character split across them
        text = data.decode("utf-8", "surrogateescape").removeprefix("\ufeff")
        return _parsed(text), "surrogateescape"


def _parsed(data: bytes | str) -> object:
    return cast(
        "object", json.loads(data, parse_float=json_number, parse_int=json_int, strict=False)
    )


def _deeper_than(root: object, limit: int) -> bool:
    """Whether ``root``'s arrays and objects nest past ``limit`` (walked, not recursed)."""
    pending: list[tuple[object, int]] = [(root, 1)] if _is_container(root) else []
    while pending:
        container, depth = pending.pop()
        if depth > limit:
            return True
        pending.extend((c, depth + 1) for c in _children(container) if _is_container(c))
    return False


def _is_container(value: object) -> bool:
    return isinstance(value, (dict, list))


def _children(container: object) -> list[object]:
    """An array's items, or an object's values."""
    if isinstance(container, dict):
        return list(cast("dict[str, object]", container).values())
    return cast("list[object]", container)


def _obj(value: object) -> dict[str, object]:
    """``value`` if an object, else an empty one: a missing key and a wrong type alike."""
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def _text(value: object) -> str:
    """``.text // "" | tostring``: a string as is, null or false nothing, else its JSON."""
    if value is None or value is False:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, default=float)


def _leads(
    items: list[dict[str, object]],
    texts: list[str],
    form: str,
    source: Source,
    at: Callable[[int], str],
) -> tuple[list[str], list[str], Nuls]:
    """Each diarized text's speaker, and its lead: that in its writer's SubRip ``form``.

    Each as UTF-8 alone (``apart``, refused ``at`` its path); none for an empty or null speaker, or
    a text of none (a cue dropped).
    """
    names = apart(
        [_text(i.get("speaker")) if t.strip() else "" for i, t in zip(items, texts, strict=True)],
        source,
        at,
        lambda k: (k, 2),  # after its text and words or tokens, as its writer writes them
    )
    return names.texts, [form.format(n) if n else "" for n in names.texts], names.nuls


# whisper-cli: .transcription[] -- offsets in ms; with -ojf, its tokens (and their DTW times)

# the languages written without spaces between words: every token a word
UNSPACED: Final = frozenset({"zh", "yue", "ja", "th", "lo", "km", "my"})


def _whisper_cli(doc: dict[str, object], source: Source) -> Reading:
    entries = [_obj(e) for e in _list(doc["transcription"])]
    texts = joined(
        [_text(e.get("text")) for e in entries],
        source,
        lambda k: f".transcription[{k}].text",
    )
    # -di: its SubRip's, `.txt`'s and `.lrc`'s `(speaker 0)` and the text (cli.cpp)
    names, leads, said = _leads(
        entries, texts.texts, "(speaker {})", source, lambda k: f".transcription[{k}].speaker"
    )
    cues = tuple(
        Cue(*_window(e), lead + text, str(key), lead, name)
        for key, (e, text, lead, name) in enumerate(
            zip(entries, texts.texts, leads, names, strict=True)
        )
    )
    language = label(_text(_obj(doc.get("result")).get("language")))
    model = label(_text(_obj(doc.get("model")).get("type")))
    if not any("tokens" in e for e in entries):
        return Reading(
            "whisper-cli JSON",
            has_words=False,
            cues=cues,
            markup=Markup.PLAIN,
            notes=nul_notes(texts.nuls, said),
            language=language,
            model=model,
        )
    sentences, nuls = _sentences(entries, source)
    words, fallback, timed = _tokens(entries, sentences, no_spaces=language in UNSPACED)
    notes: tuple[str, ...] = ()
    if fallback:
        where = f"outside their sentence or not in order in {fallback} of {timed} sentences"
        notes = (f"DTW word times were {where}: used token offsets there",)
    notes += nul_notes(texts.nuls, said, nuls)
    return Reading(
        "whisper-cli -ojf JSON",
        has_words=True,
        cues=cues,
        markup=Markup.PLAIN,
        words=words,
        notes=notes,
        language=language,
        model=model,
    )


def _window(value: dict[str, object]) -> tuple[int | None, int | None]:
    """A sentence's or a token's offsets, in ms."""
    offsets = _obj(value.get("offsets"))
    return time_ms(offsets.get("from"), 1), time_ms(offsets.get("to"), 1)


def _tokens(
    entries: list[dict[str, object]], sentences: list[list["_Token"]], *, no_spaces: bool
) -> tuple[tuple[Timing, ...], int, int]:
    """Words from tokens, timed by DTW where its times sit in order inside their sentence.

    ``t_dtw`` is a token's end, the next one's start (whisper.cpp's
    ``whisper_exp_compute_token_level_timestamps_dtw``, after OpenAI whisper's ``timing.py``): a
    word is from the last one's end -- a sentence's first, from its sentence's start, if that is
    later -- to its own last token's, or its sentence's end: the last word's may be past it, its
    middle not.

    The sentences counted, and those fallen back on token offsets: of a window a player shows
    alone, read, its end past its start and past 0 -- one of none has no time to check DTW's
    against, and a cue its consumer drops (no time, ending before it begins, no length, before 0).
    """
    words: list[Timing] = []
    fallback: set[int] = set()
    timed: set[int] = set()
    before: int | None = None  # the last token's DTW end, in the sentences before
    for key, (e, tokens) in enumerate(zip(entries, sentences, strict=True)):
        a, z = _window(e)
        ws = _token_words(tokens, no_spaces=no_spaces)
        # t_dtw: in 10 ms units
        dtws = [ms(w.dtw, 10) if w.dtw is not None and w.dtw >= 0 else None for w in ws]
        ends = [t for t in dtws if t is not None]
        has = bool(ends) and len(ends) == len(ws)
        bounds: list[int] = []  # each word's start, and the last one's end
        if has and a is not None and z is not None:
            first = before if before is not None and a < before < ends[0] else a
            found = [first, *ends]
            is_inside = found[-2] + found[-1] <= 2 * z  # the last word, by its middle
            if is_inside and all(one < after for one, after in pairwise(found)):
                bounds = [*found[:-1], min(found[-1], z)]
        times = list(pairwise(bounds)) or [(w.start, w.end) for w in ws]
        words += [Timing(str(key), *t, w.text) for w, t in zip(ws, times, strict=True)]
        before = ends[-1] if has else before
        if has and a is not None and z is not None and max(a, 0) < z:
            timed.add(key)
            if not bounds:
                fallback.add(key)
    return tuple(words), len(fallback), len(timed)


@dataclass(frozen=True, slots=True)
class _Token:
    """A token, as it reads once its characters are joined (``utf8.joined``).

    Its whole characters; whether its bytes only continue a character an earlier token began;
    its offsets; its DTW time.
    """

    text: str
    continues: bool
    start: int | None
    end: int | None
    dtw: Fraction | None


def _sentences(entries: list[dict[str, object]], source: Source) -> tuple[list[list[_Token]], Nuls]:
    """Each sentence's tokens ([_...] tokens dropped), their texts joined; their NULs."""
    found: list[tuple[int, int, str, dict[str, object]]] = []
    for key, e in enumerate(entries):
        for j, token in enumerate(_list(e.get("tokens"))):
            if not isinstance(token, dict):
                continue
            t = cast("dict[str, object]", token)
            text = t.get("text")
            if _text(text).startswith("[_"):
                continue
            if not isinstance(text, str):  # malformed: bash's jq stopped here, "unreadable"
                refuse(f"unreadable whisper-cli -ojf JSON: {source.name}")
            found.append((key, j, text, t))
    texts = joined(
        [text for _, _, text, _ in found],
        source,
        lambda n: f".transcription[{found[n][0]}].tokens[{found[n][1]}].text",
        lambda n: (found[n][0], 1),
    )
    sentences: list[list[_Token]] = [[] for _ in entries]
    for (key, _, raw, t), text in zip(found, texts.texts, strict=True):
        sentences[key].append(
            _Token(text, bool(raw) and not text, *_window(t), number(t.get("t_dtw")))
        )
    return sentences, texts.nuls


@dataclass(slots=True)
class _Word:
    """A word gathered from its tokens: its text, its token offsets, its last token's DTW time."""

    text: str
    start: int | None
    end: int | None
    dtw: Fraction | None


def _token_words(tokens: list[_Token], *, no_spaces: bool) -> list[_Word]:
    """A sentence's words from its tokens: a leading space starts one.

    A token that only continues a character begun before it extends that character's word, or
    is dropped if that word is in the sentence before.
    """
    ws: list[_Word] = []
    for t in tokens:
        if t.continues:
            if ws:
                ws[-1].end, ws[-1].dtw = t.end, t.dtw
        elif not ws or t.text.startswith(" ") or no_spaces:
            ws.append(_Word(t.text, t.start, t.end, t.dtw))
        else:
            ws[-1].text += t.text
            ws[-1].end, ws[-1].dtw = t.end, t.dtw
    return ws


# OpenAI whisper's, OpenAI API's and WhisperX's: .segments[] and/or top-level .words[] -- seconds


def _segments(doc: dict[str, object], source: Source) -> Reading:
    segments = [_obj(s) for s in _list(doc["segments"])]
    texts = joined(
        [_text(s.get("text")) for s in segments],
        source,
        lambda k: f".segments[{k}].text",
    )
    # --diarize: WhisperX's SubRip's, WebVTT's and `.txt`'s `[SPEAKER_00]: ` before the text
    # (utils.py); a segment no speaker turn meets has none (diarize.py)
    names, leads, said = _leads(
        segments, texts.texts, "[{}]: ", source, lambda k: f".segments[{k}].speaker"
    )
    cues = tuple(
        Cue(
            time_ms(s.get("start"), 1000),
            time_ms(s.get("end"), 1000),
            f"{lead}{text.strip()}" if lead else text,
            str(key),
            lead,
            name,
        )
        for key, (s, text, lead, name) in enumerate(
            zip(segments, texts.texts, leads, names, strict=True)
        )
    )
    language = label(_text(doc.get("language")))
    found = [
        (key, j, cast("dict[str, object]", word))
        for key, s in enumerate(segments)
        for j, word in enumerate(_list(s.get("words")))
        if isinstance(word, dict)
    ]
    if found or not isinstance(doc.get("words"), list):
        spoken = joined(
            [_text(w.get("word")) for _, _, w in found],
            source,
            lambda n: f".segments[{found[n][0]}].words[{found[n][1]}].word",
            lambda n: (found[n][0], 1),
        )
        words = tuple(
            Timing(str(key), time_ms(w.get("start"), 1000), time_ms(w.get("end"), 1000), text)
            for (key, _, w), text in zip(found, spoken.texts, strict=True)
        )
        writer = "OpenAI whisper" if isinstance(doc.get("text"), str) else "WhisperX"
        notes = nul_notes(texts.nuls, said, spoken.nuls)
        return Reading(
            f"{writer} JSON",
            has_words=bool(words),
            cues=cues,
            markup=Markup.PLAIN,
            words=words,
            notes=notes,
            language=language,
        )
    words, left, word_nuls = _top_words(cues, _list(doc["words"]), source)
    what = f"{left} words left out: no segment has a time to place them by"
    notes = ((what,) if left else ()) + nul_notes(texts.nuls, said, word_nuls)
    return Reading(
        "OpenAI API verbose_json",
        has_words=bool(words),
        cues=cues,
        markup=Markup.PLAIN,
        words=words,
        notes=notes,
        language=language,
    )


def _read_top_words(
    raw: list[object], source: Source, after: int = 0
) -> tuple[list[tuple[int | None, int | None, str]], Nuls]:
    """Top-level ``.words[]`` entries: ``(start, end, text)`` in ms, UTF-8 joined; their NULs.

    ``after``: the segments they stand after in the file, for the first NUL's place.
    """
    found = [(j, cast("dict[str, object]", w)) for j, w in enumerate(raw) if isinstance(w, dict)]
    spoken = joined(
        [_text(w.get("word")) for _, w in found],
        source,
        lambda n: f".words[{found[n][0]}].word",
        lambda _: (after,),
    )
    items = [
        (time_ms(w.get("start"), 1000), time_ms(w.get("end"), 1000), text)
        for (_, w), text in zip(found, spoken.texts, strict=True)
    ]
    return items, spoken.nuls


def _words_only(raw: list[object], source: Source, language: str) -> Reading:
    """OpenAI API ``verbose_json`` with top-level ``words`` alone (no ``segments``)."""
    items, nuls = _read_top_words(raw, source)
    cues = tuple(Cue(a, z, text, str(k)) for k, (a, z, text) in enumerate(items))
    words = tuple(Timing(str(k), a, z, text) for k, (a, z, text) in enumerate(items))
    return Reading(
        "OpenAI API verbose_json",
        has_words=bool(words),
        cues=cues,
        markup=Markup.PLAIN,
        words=words,
        notes=nul_notes(nuls),
        language=language,
    )


def _top_words(
    cues: tuple[Cue, ...], raw: list[object], source: Source
) -> tuple[tuple[Timing, ...], int, Nuls]:
    """Top-level ``.words[]`` in the timed ``cues``, by midpoint, grouped by segment.

    Those no cue, none timed, takes: their count.
    """
    items, nuls = _read_top_words(raw, source, len(cues))
    by_start: dict[int, tuple[int, int, int]] = {}
    for k, c in enumerate(cues):
        if c.start is None or c.end is None or not c.text.strip():
            continue
        start = max(c.start, 0)
        if start < c.end:
            by_start[start] = (start, c.end, k)
    timed = [by_start[start] for start in sorted(by_start)]
    if not timed:
        return (), len(items), nuls
    starts2 = [2 * a for a, _, _ in timed]
    ends2 = [2 * z for _, z, _ in timed]
    buckets: list[list[Timing]] = [[] for _ in cues]
    last = timed[0][2]
    for a, z, text in items:
        mid2 = (
            a + z
            if a is not None and z is not None
            else 2 * a
            if a is not None
            else 2 * z
            if z is not None
            else None
        )
        key = last if mid2 is None else _segment_for(mid2, starts2, ends2, timed)
        last = key
        buckets[key].append(Timing(str(key), a, z, text))
    return tuple(w for bucket in buckets for w in bucket), 0, nuls


def _segment_for(
    mid2: int,
    starts2: list[int],
    ends2: list[int],
    timed: list[tuple[int, int, int]],
) -> int:
    """The timed segment key owning ``mid2`` (2 * midpoint ms): inside, or nearest in a gap."""
    i = bisect_right(starts2, mid2) - 1
    if i < 0:
        return timed[0][2]
    if mid2 < ends2[i] or i + 1 == len(timed):
        return timed[i][2]
    return timed[i][2] if mid2 - ends2[i] <= starts2[i + 1] - mid2 else timed[i + 1][2]
