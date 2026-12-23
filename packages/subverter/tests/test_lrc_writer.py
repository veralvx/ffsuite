r"""The LRC writer: a line a start, no text a reader's syntax, each loss noted.

What each reader does with a text is by its source: ffmpeg n9.0.2 (``lrcdec.c``), Navidrome 0.65.0
(``model/lyrics_lrc.go``), LrcParser 2025.623.0 (Jellyfin's) -- the ``lrc`` skill's records.
"""

import time

import pytest
import subverter
from hypothesis import given, settings
from hypothesis import strategies as st
from subverter import Comment, Cue, Markup, Reading, Timing, Written
from subverter.styled import styler

_WJ = "\u2060"
_NAMES = ("amp;", "lt", "notit;", "#65;", "#x41")
_NEVER = 1 << 40
_ENDS = "cues' ends left out, LRC ending a line where the next begins: the first, "


def _plain(*cues: tuple[int, int, str], title: str = "") -> Reading:
    said = tuple(Cue(*cue) for cue in cues)
    return Reading("t", has_words=False, cues=said, markup=Markup.PLAIN, title=title)


def _read(text: str) -> Reading:
    return subverter.read("lrc", text.encode(), "a.lrc")


@pytest.mark.parametrize(
    ("cues", "text"),
    [
        ([], ""),
        # an end where the next begins is its line's; the last's, and one before a gap, a line
        (
            [(1000, 2500, "a"), (2500, 3000, "b"), (4000, 5000, "c")],
            "[00:01.00]a\n[00:02.50]b\n[00:03.00]\n[00:04.00]c\n[00:05.00]\n",
        ),
        # to the hundredth, half up, each time alone: 4 ms apart, one
        ([(1994, 2005, "a"), (2009, 3995, "b")], "[00:01.99]a\n[00:02.01]b\n[00:04.00]\n"),
        # minutes past 59 not wrapped
        ([(3661500, 5999990, "a")], "[61:01.50]a\n[99:59.99]\n"),
        # by start, whatever the file's order: Navidrome sorts none
        ([(3000, 4000, "b"), (1000, 3000, "a")], "[00:01.00]a\n[00:03.00]b\n[00:04.00]\n"),
        # a break a space, one a line
        ([(0, 1000, "a\nb")], "[00:00.00]a b\n[00:01.00]\n"),
        # one of no text would end the line before it
        ([(0, 3000, "a"), (1000, 2000, "")], "[00:00.00]a\n[00:03.00]\n"),
    ],
)
def test_a_line_a_start_and_an_empty_one_at_an_end(
    cues: list[tuple[int, int, str]], text: str
) -> None:
    assert subverter.write("lrc", _plain(*cues)).text == text


@pytest.mark.parametrize(
    ("cues", "text", "notes"),
    [
        # an overlap: the end past the next's start; of no length: none
        ([(0, 2000, "a"), (1000, 3000, "b")], "[00:00.00]a\n[00:01.00]b\n[00:03.00]\n", (1, 0)),
        ([(0, 0, "a"), (1000, 1004, "b")], "[00:00.00]a\n[00:01.00]b\n", (2, 0)),
        # of one start, on one line, to the last's end
        (
            [(0, 1000, "a"), (0, 2000, "b"), (3, 2000, "a")],
            "[00:00.00]a b a\n[00:02.00]\n",
            (1, 2),
        ),
        # the later's start before the earlier's end, and before both's
        (
            [(0, 1000, "a"), (0, 2000, "b"), (1000, 3000, "c")],
            "[00:00.00]a b\n[00:01.00]c\n[00:03.00]\n",
            (1, 1),
        ),
    ],
)
def test_what_no_line_says_is_noted(
    cues: list[tuple[int, int, str]], text: str, notes: tuple[int, int]
) -> None:
    written = subverter.write("lrc", _plain(*cues))
    ends, joined = notes
    said = [note for note in written.notes if "ends left out" in note]
    assert (written.text, len(written.notes)) == (text, (ends > 0) + (joined > 0))
    assert [note.partition(" ")[0] for note in said] == [str(ends)] * (ends > 0)
    if joined:
        assert written.notes[0].startswith(f"{joined} cues joined to another of their start: ")


def test_each_loss_is_noted_the_first_named() -> None:
    cues = ((0, 1000, "a\nb"), (2, 900, "c"), (6000000, 6001000, "late"), (6000500, 6000900, ""))
    reading = Reading(
        "t",
        has_words=True,
        cues=tuple(Cue(*cue) for cue in cues),
        markup=Markup.PLAIN,
        words=(Timing("", 0, 1, "a"),),
        title="T [live]",
        language="en",
        comments=(Comment(0, Cue(None, None, "n")),),
    )
    assert subverter.write("lrc", reading) == Written(
        "[ti:T (live)]\n[00:00.00]a b c\n[00:01.00]\n[100:00.00]late\n[100:01.00]\n",
        (
            "1 line breaks written as spaces, LRC holding none: the first, a\\nb",
            "1 comments left out, LRC holding none: the first, n",
            "language left out, LRC holding none: en",
            "1 word timings left out: written by chunk",
            "1 titles' square brackets written round, one ending its tag: the first, T [live]",
            "1 cues of no text left out, an empty line ending the one before",
            "1 cues joined to another of their start: the first, c",
            f"1 {_ENDS}c",
            (
                "1 lines begun or ended past 99 minutes, a stamp Navidrome reads as text: "
                "the first, late"
            ),
        ),
    )


@pytest.mark.parametrize(
    ("cue", "text", "late"),
    [
        ((5990000, 5999994, "a"), "[99:50.00]a\n[99:59.99]\n", False),
        ((5990000, 5999995, "a"), "[99:50.00]a\n[100:00.00]\n", True),
        ((5999995, 5999995, "a"), "[100:00.00]a\n", True),
    ],
)
def test_a_line_is_late_by_its_stamps(cue: tuple[int, int, str], text: str, *, late: bool) -> None:
    written = subverter.write("lrc", _plain(cue))
    note = "1 lines begun or ended past 99 minutes, a stamp Navidrome reads as text: the first, a"
    assert written.text == text
    assert [n for n in written.notes if "99" in n] == [note] * late


def test_a_line_over_by_0_is_none() -> None:
    # written at 0, it were shown to the next
    text = "[-00:01.00]a\n[00:00.00]\n[00:05.00]b\n"
    note = "1 cues left out: ending before they begin, or by 0: the first, a"
    assert subverter.write("lrc", _read(text)) == Written("[00:05.00]b\n", (note,))
    # one over after it is held, and the 3 s of the last are no line's
    note = "1 cues begun before 0 written from 0: the first, a"
    assert subverter.write("lrc", _read("[-00:01.00]a\n")) == Written("[00:00.00]a\n", (note,))


def test_a_line_of_no_text_ends_the_one_before_and_is_no_cue() -> None:
    read = _read("[00:00.00]\n[00:01.00]a\n[00:02.50]\n[00:04.00]b\n[00:05.00] <00:05.00>\n")
    assert [(c.start, c.end, c.text) for c in read.cues] == [(1000, 2500, "a"), (4000, 5000, "b")]
    assert subverter.write("txt", read).text == "a\nb\n"
    text = "[00:01.00]a\n[00:02.50]\n[00:04.00]b\n[00:05.00]\n"
    assert subverter.write("lrc", read) == Written(text, ())


@pytest.mark.parametrize("ends", [False, True])
@pytest.mark.parametrize(
    ("last", "end"),
    [("[00:01.00]a", "[00:04.00]"), ("[00:01.00]<00:01.00>a <00:02.00>b<00:02.50>", "[00:05.50]")],
)
def test_the_last_lines_end_is_written_where_its_file_says_it(
    last: str, end: str, *, ends: bool
) -> None:
    """Though it be the reader's own for one of none: 3 s past its start, or its last word."""
    text = f"{last}\n{end}\n" if ends else f"{last}\n"
    read = _read(text)
    assert read.is_open is not ends
    assert _read(f"{last}\n{end}\n").cues == read.cues
    assert subverter.write("lrc", read) == Written(text, ())


def test_an_end_no_line_states_is_past_no_minute() -> None:
    """3 s on, it is past 99 minutes; but it is not written, and no reader meets it."""
    text = "[99:58.00]a\n"
    assert subverter.write("lrc", _read(text)) == Written(text, ())
    stated = subverter.write("lrc", _read(f"{text}[100:01.00]\n"))
    note = "1 lines begun or ended past 99 minutes, a stamp Navidrome reads as text: the first, a"
    assert stated == Written(f"{text}[100:01.00]\n", (note,))


def test_a_cue_of_no_text_is_named_as_written() -> None:
    read = subverter.read("srt", b"1\n00:00:01,000 --> 00:00:02,000\n<b></b>\n", "a.srt")
    note = "1 cues of no text left out, an empty line ending the one before: the first, <b></b>"
    assert subverter.write("lrc", read) == Written("", (note,))


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # ffmpeg reads a text's first "[" as a stamp's, and drops it
        ("[SPEAKER_00]: a [b]", f"{_WJ}[SPEAKER_00]: a [b]"),
        ("a[1:2]", "a[1:2]".replace("[", f"[{_WJ}")),
        # a line stamp anywhere (LrcParser), a word's, hours' (Navidrome)
        ("a [00:05.00]b", f"a [{_WJ}00:05.00]b"),
        ("[00:05.00]b", f"{_WJ}[{_WJ}00:05.00]b"),
        ("a <00:05.00>b <1:00:05>", f"a <{_WJ}00:05.00>b <{_WJ}1:00:05>"),
        # of any script's digits: LrcParser, matching them, refuses the whole file
        (
            "a[\u0660\u0661:\u0660\u0662.\u0660\u0663]",
            f"a[{_WJ}\u0660\u0661:\u0660\u0662.\u0660\u0663]",
        ),
        ("[10:5 [1.5] <3 [a:1]", f"{_WJ}[10:5 [1.5] <3 [a:1]"),
        # a tag Navidrome reads anywhere; another, at a line's start alone
        ("a [ti:b] [offset:1]", f"a [{_WJ}ti:b] [{_WJ}offset:1]"),
        ("a [ar:b] [lang:c] [al:d]", f"a [{_WJ}ar:b] [{_WJ}lang:c] [al:d]"),
        # HTML to Navidrome: an element, its end, a comment, closed or not
        ("<b>x</b> <!-- <?", f"<{_WJ}b>x<{_WJ}/b> <{_WJ}!-- <{_WJ}?"),
        ("x < 3 > <- &", "x < 3 > <- &"),
        # and references, of any name HTML has, or a longer's start
        ("&amp; &lt &notit; &#65; &#x41", " ".join(f"&{_WJ}{n}" for n in _NAMES)),
        ("R&B AT&T &nope; &#a", "R&B AT&T &nope; &#a"),
        # what is no reader's
        ("{\\an8}\\N %", "{\\an8}\\N %"),
    ],
)
def test_a_text_is_no_readers_syntax(text: str, said: str) -> None:
    assert subverter.write("lrc", _plain((0, 0, text))).text == f"[00:00.00]{said}\n"
    # a joiner aside, what subverter reads back
    ((_, again),) = [(cue.start, cue.text) for cue in _read(f"[00:00.00]{said}\n").cues]
    assert subverter.unstamped(again).replace(_WJ, "") == text


def test_a_title_is_a_tag_no_text_of_it_ends() -> None:
    written = subverter.write("lrc", _plain(title=" A [B]\n&amp; <i> "))
    assert written.text == f"[ti:A (B) &{_WJ}amp; <{_WJ}i>]\n"
    assert _read(written.text).title == f"A (B) &{_WJ}amp; <{_WJ}i>"


def test_a_speaker_is_before_their_words() -> None:
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n<v Bob>hi\n"
    read = subverter.read("vtt", vtt.encode(), "a.vtt")
    assert subverter.write("lrc", read) == Written(f"[00:01.00]{_WJ}[Bob]: hi\n[00:02.00]\n", ())


def test_an_lrc_into_its_own_is_as_written() -> None:
    lrc = (
        "[TI:T [a]\n[ar:x]\n[00:01.234]<00:01.23>one <b> &amp;\n[00:01.234]two\n"
        "[00:02.5] [00:09.00] twice\n[00:03.00]\n[100:00.00]late\n"
    )
    again = (
        "[TI:T [a]\n[ar:x]\n[00:01.234]<00:01.23>one <b> &amp;\n[00:01.234]two\n"
        "[00:02.50] twice\n[00:03.00]\n[00:09.00] twice\n[100:00.00]late\n"
    )
    note = (
        "1 lines begun or ended past 99 minutes, a stamp Navidrome reads as text: the first, late"
    )
    assert subverter.write("lrc", _read(lrc)) == Written(again, (note,))
    assert subverter.write("lrc", _read(again)) == Written(again, (note,))


def test_an_lrcs_own_cue_of_its_own_end_is_ended() -> None:
    # built, or changed: a reader's ends are the next's starts, its last's its own
    cues = (Cue(1000, 1500, "a"), Cue(2000, 9000, "b"))
    own = Reading("t", has_words=False, cues=cues, markup=Markup.LRC, title="T")
    text = "[ti:T]\n[00:01.00]a\n[00:01.50]\n[00:02.00]b\n[00:09.00]\n"
    assert subverter.write("lrc", own) == Written(text, ())


def test_a_header_is_its_own_formats_alone() -> None:
    header = ("[ar:x]", "[al:y]")
    own = Reading("t", has_words=False, cues=(), markup=Markup.LRC, title="T", header=header)
    assert subverter.write("lrc", own) == Written("[ti:T]\n[ar:x]\n[al:y]\n", ())
    vtt = b"WEBVTT\n\nSTYLE\n::cue(b) { color: red }\n\n00:01.000 --> 00:02.000\na\n"
    written = subverter.write("lrc", subverter.read("vtt", vtt, "a.vtt"))
    assert written.text == "[00:01.00]a\n[00:02.00]\n"


def test_an_lrcs_own_lines_ms_apart_are_not_one() -> None:
    text = "[00:01.001]a\n[00:01.004]b\n"
    assert subverter.write("lrc", _read(text)) == Written(text, ())


def test_an_lrcs_own_ends_no_line_says_are_noted() -> None:
    cues = (Cue(0, 3000, "a"), Cue(1000, 2000, "b"), Cue(2500, 5500, "c"), Cue(2500, 2600, "d"))
    own = Reading("t", has_words=False, cues=cues, markup=Markup.LRC)
    assert subverter.write("lrc", own) == Written(
        "[00:00.00]a\n[00:01.00]b\n[00:02.00]\n[00:02.50]c\n[00:02.50]d\n[00:05.50]\n",
        ("1 cues joined to another of their start: the first, d", f"2 {_ENDS}a"),
    )


def test_an_lrcs_background_vocals_lose_their_line_noted() -> None:
    written = subverter.write("lrc", _read("[00:01.00]a\n[bg:<00:01.50>ooh]\n"))
    note = "1 background vocals written before the lines, not after their own: the first, "
    assert written == Written("[bg:<00:01.50>ooh]\n[00:01.00]a\n", (f"{note}[bg:<00:01.50>ooh]",))


_PIECES = (
    *("a", "b ", " ", "[", "]", "<", ">", "&amp;", "<00:01.00>", "[ti:", ":", "1", "é", "\\N"),
)


@settings(max_examples=150)
@given(
    st.lists(
        st.tuples(
            st.lists(st.integers(0, 9999), min_size=1, max_size=3),
            st.lists(st.sampled_from(_PIECES), max_size=6).map("".join),
        ),
        max_size=6,
    )
)
def test_an_lrc_written_reads_the_same(lines: list[tuple[list[int], str]]) -> None:
    stamps = [
        ("".join(f"[00:{ms // 1000:02d}.{ms % 1000:03d}]" for ms in at), t) for at, t in lines
    ]
    # "x", for a text's brackets are no more stamps
    read = _read("[ti:T]\n[ar:x]\n" + "".join(f"{at}x{text}\n" for at, text in stamps))
    again = _read(subverter.write("lrc", read).text)
    assert (again.cues, again.title, again.header) == (read.cues, read.title, read.header)


@settings(max_examples=150)
@given(
    st.lists(
        st.tuples(
            st.integers(0, 900),
            st.integers(0, 300),
            st.lists(st.sampled_from((*_PIECES, "\n")), max_size=6).map("".join),
        ),
        max_size=6,
    )
)
def test_a_line_written_reads_as_its_cues(cues: list[tuple[int, int, str]]) -> None:
    source = _plain(*((at * 10, (at + size) * 10, text) for at, size, text in cues))
    said: dict[int, list[str]] = {}
    ends: dict[int, int] = {}
    for cue in sorted(source.cues, key=lambda cue: cue.start or 0):
        text = "".join(run.text for run in styler(source)(cue).runs).replace("\n", " ")
        if text and cue.start is not None and cue.end is not None:
            said.setdefault(cue.start, []).append(text)
            ends[cue.start] = max(ends.get(cue.start, 0), cue.end)
    again = _read(subverter.write("lrc", source).text)
    shown = {cue.start: cue for cue in again.cues if cue.text}
    assert {at: cue.text.replace(_WJ, "") for at, cue in shown.items()} == {
        at: " ".join(texts) for at, texts in said.items()
    }
    for (at, end), after in zip(ends.items(), [*list(ends)[1:], _NEVER], strict=False):
        if at < end:
            assert shown[at].end == min(end, after)


@pytest.mark.parametrize("piece", ["[", "[1:", "<", "&", "&a", "[ti:", "&#", "[1:1", "1", "<1:1."])
def test_a_long_text_is_written_in_linear_time(piece: str) -> None:
    began = time.process_time()
    _ = subverter.write("lrc", _plain((0, 0, piece * 50_000)))
    assert time.process_time() - began < 1
