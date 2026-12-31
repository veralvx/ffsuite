r"""What is written reads back: every source, at random, into every target, by chunk and by word.

What must be read back is worked here from what each format holds (``_HELD``), not from the
writers: each cue's times (an LRC's starts alone), characters, looks, place and speaker; its words'
starts; and the count in the note of each thing of a cue lost (``_NOTES``), none for what is not.
Both sides are read by subverter's own ``styler``, whose tests are its own.
"""

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import groupby, pairwise, product
from typing import Final, NamedTuple

import pytest
import subverter
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from subverter import WRITTEN, By, Cue, Markup, Reading, Timing, Written
from subverter.styled import Look, Run, Styled, styler
from subverter.styled.form import PLAIN, tidy
from subverter_support.files import SOURCES, files

_WJ: Final = "\u2060"
_BOTTOM: Final = 2


class _Held(NamedTuple):
    """What a target holds of a cue."""

    breaks: bool = False
    looks: bool = False
    places: bool = False
    speakers: int = 0  # a cue's: any, one or none
    step: int = 1  # ms, its times' finest
    reader: str = "json"
    markup: Markup | None = None


_JSON: Final = _Held(breaks=True, speakers=1, markup=Markup.PLAIN)
_HELD: Final = {
    "srt": _Held(breaks=True, looks=True, places=True, reader="srt", markup=Markup.SUBRIP),
    "vtt": _Held(True, True, True, 99, reader="vtt", markup=Markup.WEBVTT),  # noqa: FBT003 -- a row
    "ass": _Held(True, True, True, 1, 10, "ass", Markup.ASS),  # noqa: FBT003 -- a row
    "lrc": _Held(step=10, reader="lrc", markup=Markup.LRC),
    "csv": _JSON._replace(reader="csv"),
    "tsv": _Held(reader="tsv"),
    "txt": _Held(),
    "json": _JSON,
    "json-full": _JSON,
    "whisperx": _JSON,
}
_NOTES: Final = {
    "untimed": "cues left out: no time read",
    "reversed": "cues left out: ending before they begin",
    "early": "cues begun before 0",
    "empty": "cues left out: of no text",
    "breaks": "line breaks written as spaces",
    "looks": "texts' bold, colours",
    "places": "cues' places left out",
}


class _Told(NamedTuple):
    """A cue as a target tells it."""

    start: int
    end: int
    runs: tuple[Run, ...]
    place: int
    speaker: str


def _whole_step(ms: int, held: _Held) -> int:
    return (ms + held.step // 2) // held.step * held.step


def _read(fmt: str, text: str) -> Reading:
    return subverter.read(fmt, text.encode(), f"a.{fmt}")


def _unjoined(runs: Iterable[Run]) -> tuple[Run, ...]:
    return tidy(Run(run.text.replace(_WJ, ""), run.look) for run in runs)


def _flat(runs: Iterable[Run]) -> str:
    return "".join(run.text for run in runs)


def _unvoiced(runs: Iterable[Run]) -> tuple[Run, ...]:
    return tidy(Run(run.text, replace(run.look, voice="")) for run in runs)


def _named(cue: Cue, runs: Sequence[Run]) -> tuple[Run, ...]:
    """The runs, each speaker before their words: whisper-cli's and WhisperX's own forms."""
    found: list[Run] = []
    for voice, said in groupby(runs, lambda run: run.look.voice):
        if voice:
            lead = "[{}]: "
            if cue.lead.startswith("("):
                gap = " " if cue.text[len(cue.lead) :].startswith(tuple(" \t\f\r\n")) else ""
                lead = "(speaker {})" + gap
            found.append(Run(lead.format(voice).replace(_WJ, "")))
        found += said
    return _unvoiced(found)


def _told(cue: Cue, form: Styled, target: str, held: _Held, *, own: bool = False) -> _Told:
    """A cue, of a time, as ``target`` holds it: its ``own``, a lead in its text as written there."""

    runs = _unjoined(form.runs)
    voices = {run.look.voice for run in runs}
    speaker = ""
    if len(voices) > held.speakers or (own and cue.lead and held.markup is not Markup.PLAIN):
        runs = _named(cue, runs)
    elif len(voices) == 1:
        speaker = voices.pop().replace(_WJ, "")
        runs = _unvoiced(runs)
    elif target == "ass":  # its field, whatever its text
        speaker = " ".join(cue.speaker.split())
    if target == "ass":
        speaker = speaker.replace(",", ";")
    elif target != "vtt" and not _flat(runs).strip():  # a cue of no text: its reader's none
        speaker = ""
    # as WhisperX strips one beside its speaker
    if target == "whisperx" and (speaker or cue.speaker) and _flat(runs).strip():
        runs = _unjoined((Run(_flat(runs).strip()),))
    if not held.breaks:
        runs = tidy(Run(run.text.replace("\n", " "), run.look) for run in runs)
    if not held.looks:
        runs = tidy(Run(run.text, Look(voice=run.look.voice)) for run in runs)
    place = form.place if held.places else _BOTTOM
    start, end = (_whole_step(max(ms or 0, 0), held) for ms in (cue.start, cue.end))
    return _Told(start, end, runs, place, speaker)


def _lost(cue: Cue, form: Styled, target: str, held: _Held, *, own: bool) -> list[str]:
    """What of a cue ``target`` loses, by ``_NOTES``; a cue left out, that alone."""
    if target != "txt":
        if cue.start is None or cue.end is None:
            return ["untimed"]
        if cue.end < cue.start or cue.end <= 0 > cue.start:
            return ["reversed"]
    if target == "srt" and not (cue.text.strip(" \n") if own else form.runs):
        return ["empty"]
    here = {
        "early": target != "txt" and (cue.start or 0) < 0,
        "breaks": not held.breaks and "\n" in _flat(form.runs) and not own,
        "looks": not held.looks and any(replace(r.look, voice="") != PLAIN for r in form.runs),
        "places": not held.places and form.place != _BOTTOM,
    }
    return [kind for kind, lost in here.items() if lost]


_LEFT_OUT: Final = frozenset(("untimed", "reversed", "empty"))


def _expected(read: Reading, target: str, by: By | None) -> tuple[list[_Told], Counter[str]]:
    """Each cue ``target`` tells, and the counts of what it does not."""
    held = _HELD[target]
    by_word = by == "word" and target in {"srt", "vtt", "ass", "lrc"}
    own = held.markup is read.markup and (not by_word or read.is_marked)
    if target == "srt" and by_word:
        held = held._replace(looks=False)
    styled = styler(read)
    told: list[tuple[int, _Told]] = []
    lost: Counter[str] = Counter()
    for cue in read.cues:
        form = styled(cue)
        kinds = _lost(cue, form, target, held, own=own)
        lost.update(kinds)
        if not _LEFT_OUT & set(kinds):
            told.append((cue.start or 0, _told(cue, form, target, held, own=own)))
    if target == "lrc":  # in time order, to the source's milliseconds
        told.sort(key=lambda one: one[0])
    return [one for _, one in told], lost


def _heard(again: Reading, target: str) -> list[_Told]:
    styled = styler(again)
    held = _HELD[target]._replace(step=1)
    return [_told(cue, styled(cue), target, held) for cue in again.cues]


def _lines(told: list[_Told]) -> list[tuple[int, str]]:
    """An LRC's lines: the cues of a start, one."""
    return [
        (start, " ".join(_flat(one.runs) for one in run))
        for start, run in groupby((one for one in told if one.runs), lambda one: one.start)
    ]


def _sentences(told: list[_Told]) -> list[tuple[str, int]]:
    """The cues' texts and places, one that repeats once; a speaker's ``[ `` its reader's ``[``."""
    texts = (" ".join(_flat(_labelled(one)).split()) for one in told)
    bare = (re.sub(r"\A\[ ", "[", text) for text in texts)
    return [one for one, _ in groupby(zip(bare, (one.place for one in told), strict=True))]


def _bare(text: str) -> str:
    return text.replace(" ", "")


def _merged(sentences: list[tuple[str, int]]) -> list[str]:
    return [text for text, _ in groupby(_bare(text) for text, _ in sentences)]


def _unspaced(told: Iterable[_Told]) -> str:
    return "".join("".join(_flat(one.runs).split()) for one in told)


def _speakers(told: Iterable[_Told]) -> list[str]:
    return [name for name, _ in groupby(one.speaker for one in told if _unspaced([one]))]


def _labelled(one: _Told) -> tuple[Run, ...]:
    return (Run(f"[{one.speaker}]: " if one.speaker else ""), *one.runs)


def _check(read: Reading, target: str, by: By | None, written: Written) -> None:
    told, lost = _expected(read, target, by)
    counts = {
        kind: sum(int(note.split()[0]) for note in written.notes if what in note)
        for kind, what in _NOTES.items()
    }
    assert counts == {kind: lost[kind] for kind in _NOTES}
    if target == "txt":
        assert written.text.replace(_WJ, "").split("\n") == [*(_flat(t.runs) for t in told), ""]
        return
    held = _HELD[target]
    again = _read(held.reader, written.text)
    if by != "word" and target in {"srt", "vtt"} and again.has_words and not again.is_marked:
        return  # a word underlined in every cue: whisper's highlighting to a reader
    heard = _heard(again, target)
    match target, by:
        case "lrc", _:
            assert _lines(heard) == _lines(told)
        case (("csv" | "tsv"), "word"):  # a row a word
            assert _unspaced(heard) == _unspaced(told)
            assert _speakers(heard) == _speakers(told)
        case "srt", "word":  # a cue a word, or its sentence read as one
            said, meant = _sentences(heard), _sentences(told)
            if any(_bare(a) == _bare(b) for (a, _), (b, _) in pairwise(meant)):
                said, meant = _merged(said), _merged(meant)  # to a reader, one sentence's cues
            assert said == meant
        case _:
            assert heard == told
    if held.markup is not read.markup:  # nothing odd to its reader
        assert again.notes == ()


def _cued(read: Reading) -> Iterator[tuple[Cue, list[Timing]]]:
    """Each cue, and the words of its sentence."""
    for cue in read.cues:
        yield cue, [word for word in read.words if word.segment == cue.segment]


def _is_sung(cue: Cue, words: list[Timing], lines: set[int]) -> bool:
    """Whether a cue's text is its words, each begun after the last by a hundredth, in the cue.

    ``lines``: an LRC's, whose next ends the one before.
    """
    starts = [word.start for word in words if word.start is not None]
    ends = [word.end for word in words if word.end is not None]
    after = [line for line in lines if line > _whole_step(max(cue.start or 0, 0), _HELD["lrc"])]
    times = [cue.start or 0, *starts, min([cue.end or 0, *after])]
    return (
        " ".join(cue.text.split()) == " ".join(word.text.strip() for word in words)
        and len(starts) == len(ends) == len(words)
        and all(start <= end for start, end in zip(starts, ends, strict=True))
        and times[0] >= 0
        and times[1] >= times[0]
        and all(b - a >= 10 for a, b in pairwise(times[1:]))
    )


def _check_words(read: Reading, target: str, written: Written) -> None:
    """Each word begun in its cue is read back at its start, but those a note counts; no other is."""
    held = _HELD[target]
    again = _read(held.reader, written.text)
    if target == "srt" and not again.has_words:
        return  # of too few words to be whisper's to a reader
    is_json = held.reader == "json"
    styled = styler(read)
    cues = {cue.segment: cue for cue in read.cues if is_json or styled(cue).runs}
    begun: Counter[int] = Counter()
    for word in read.words:
        cue = cues.get(word.segment)
        if cue is None or word.start is None or not styled(Cue(None, None, word.text)).runs:
            continue
        # one of its cue's start or before: its text says no more than the cue does
        if (cue.start or 0) <= (cue.end or 0) and (is_json or word.start > (cue.start or 0)):
            begun[_whole_step(max(word.start, 0), held)] += 1
    if target in {"csv", "tsv"}:
        heard = Counter(cue.start or 0 for cue in again.cues)
    else:
        heard = Counter(word.start for word in again.words if word.start is not None)
    left_out = sum(int(n.split()[0]) for n in written.notes if "words' times left out" in n)
    assert (begun - heard).total() <= left_out
    lines = {_whole_step(max(cue.start or 0, 0), held) for cue in read.cues}
    is_joined = target == "lrc" and len(lines) < len(read.cues)
    nexts = lines if target == "lrc" else set[int]()
    if not is_joined and all(_is_sung(cue, words, nexts) for cue, words in _cued(read)):
        assert left_out == 0
    known = [cue.start for cue in read.cues]  # a line's before its first word, or untimed
    if target == "lrc":  # what another cue joined to a line says follows its last word's end
        known += [word.end for word in read.words]
    assert heard.keys() <= begun.keys() | {_whole_step(max(ms or 0, 0), held) for ms in known}


def test_a_line_ended_by_the_next_loses_the_words_past_it() -> None:
    """Two cues at once, by word: the first's last word begins where LRC ends its line."""
    cues = (Cue(0, 500, "a a", "0"), Cue(5, 505, "a", "1"))
    words = (Timing("0", 0, 0, "a"), Timing("0", 10, 10, "a"), Timing("1", 5, 5, "a"))
    read = Reading(
        "OpenAI whisper JSON", has_words=True, cues=cues, markup=Markup.PLAIN, words=words
    )
    written = subverter.write("lrc", read, "word")
    assert "1 words' times left out" in "".join(written.notes)
    _check_words(read, "lrc", written)


@pytest.mark.parametrize("source", SOURCES)
@settings(max_examples=150, deadline=None)  # an example, every target thrice
@given(data=st.data())
def test_a_file_is_read_back_from_every_target(source: str, data: st.DataObject) -> None:
    read = _read(SOURCES[source], data.draw(files(source)))
    timed = any(word.start is not None or word.end is not None for word in read.words)
    for target, by in product(WRITTEN, (None, "chunk", "word")):
        if (by == "word" and (target == "txt" or not timed)) or (
            target == "json-full" and by is None and not timed
        ):
            with pytest.raises(subverter.Error, match="no word timings to write as"):
                _ = subverter.write(target, read, by)
            continue
        written = subverter.write(target, read, by)
        try:
            _check(read, target, by, written)
            if by == "word":
                _check_words(read, target, written)
        except AssertionError as error:
            error.add_note(f"{target}, by {by}:\n{written.text}\n{written.notes}")
            raise


def _whole(read: Reading) -> Reading:
    """``read`` but its notes, its times from 0; a word without its token's space."""

    def from_0(ms: int | None) -> int | None:
        return ms and max(ms, 0)

    return replace(
        read,
        notes=(),
        cues=tuple(replace(cue, start=from_0(cue.start)) for cue in read.cues),
        words=tuple(replace(w, start=from_0(w.start), text=w.text.strip()) for w in read.words),
    )


@settings(max_examples=150, deadline=None)
@pytest.mark.parametrize(
    ("source", "target"),
    [
        *((fmt, fmt) for fmt in ("srt", "vtt", "ass", "lrc", "csv", "tsv")),
        ("whisper-cli", "json"),
        ("whisper-cli-full", "json-full"),
        ("whisperx", "whisperx"),
    ],
)
@given(data=st.data())
def test_a_file_written_in_its_own_format_reads_the_same(
    source: str, target: str, data: st.DataObject
) -> None:
    fmt = SOURCES[source]
    read = _read(fmt, data.draw(files(source)))
    _ = assume(target != "lrc" or all((cue.start or 0) >= 0 for cue in read.cues))  # joined at 0
    _ = assume(target != "json-full" or any(word.end is not None for word in read.words))
    # one a writer leaves out, noted: ended before it begins, or a SubRip's of no text
    cues = [c for c in read.cues if (c.start or 0) <= (c.end or 0)]
    cues = [c for c in cues if source != "srt" or c.text.strip()]
    _ = assume(fmt != "json" or len(cues) == len(read.cues))  # its place names its words
    read = replace(read, cues=tuple(cues))
    again = _read(fmt, subverter.write(target, read).text)
    # a cue left out may leave each one with a word underlined: whisper's highlighting to a reader
    _ = assume(again.has_words == read.has_words)
    assert _whole(again) == _whole(read)


@pytest.mark.parametrize("target", ["srt", "vtt", "ass"])
def test_every_short_text_of_a_readers_characters_is_read_as_written(target: str) -> None:
    pieces = ("{", "}", "\\", "<", ">", "b", "N", "Y:", "&lt;")
    texts = ["".join(parts) for n in range(1, 5) for parts in product(pieces, repeat=n)]
    cues = tuple(Cue(0, 1000, text) for text in texts)
    for look, tag in ((PLAIN, ""), (Look(bold=True), "<b>")):  # alone, and tags after it
        source = (
            Reading("", has_words=False, cues=cues, markup=Markup.PLAIN)
            if look == PLAIN
            else replace(
                _read("vtt", "WEBVTT\n"),
                cues=tuple(
                    Cue(0, 1000, tag + text.replace("&", "&amp;").replace("<", "&lt;"))
                    for text in texts
                ),
            )
        )
        read = _read(target, subverter.write(target, source).text)
        styled = styler(read)
        said = [
            tidy(Run(r.text.replace(_WJ, ""), r.look) for r in styled(c).runs) for c in read.cues
        ]
        assert said == [(Run(text, look),) for text in texts]
