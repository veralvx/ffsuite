"""Word times: read from a text's own marks, and written by word -- what each format says of them.

The expected values are worked from the formats' readers: W3C WebVTT ("WebVTT cue timestamp"),
libass's ``ass_process_karaoke_effects``, Navidrome's ``parseEnhancedLine``, and OpenAI whisper's
``--highlight_words`` (``utils.py``, ``iterate_result``).
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import pairwise

import pytest
import subverter
from hypothesis import given, settings
from hypothesis import strategies as st
from subverter import Cue, Markup, Reading, Timing

type _Word = tuple[int | None, int | None, str]
type _Sentence = tuple[int, int, str, Sequence[_Word]]

_WJ = "\u2060"
_ASS = """[Script Info]
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour
Style: Default,Arial,16,&H00FFFFFF

[Events]
Format: Start, End, Style, Text
Dialogue: 0:00:01.00,0:00:03.00,Default,{}
"""


def _lrc_line(text: str) -> Reading:
    return _lrc(f"[00:01.00]{text}\n[00:03.00]\n")


def _words(reading: Reading) -> list[_Word]:
    return [(word.start, word.end, word.text) for word in reading.words]


def _vtt(text: str) -> Reading:
    data = f"WEBVTT\n\n00:01.000 --> 00:03.000\n{text}\n"
    return subverter.read("vtt", data.encode(), "t.vtt")


def _ass(text: str) -> Reading:
    return subverter.read("ass", _ASS.format(text).encode(), "t.ass")


def _lrc(text: str) -> Reading:
    return subverter.read("lrc", text.encode(), "t.lrc")


def _timed(*sentences: _Sentence, speaker: str = "", language: str = "") -> Reading:
    """A reading of sentences, each of its words' times."""
    return Reading(
        "test",
        has_words=True,
        cues=tuple(
            Cue(start, end, text, segment=str(k), speaker=speaker)
            for k, (start, end, text, _) in enumerate(sentences)
        ),
        markup=Markup.PLAIN,
        words=tuple(
            Timing(str(k), *word) for k, (*_, words) in enumerate(sentences) for word in words
        ),
        language=language,
    )


def _texts(fmt: str, reading: Reading) -> list[str]:
    """What is written in each cue, event or line by word."""
    lines = subverter.write(fmt, reading, "word").text.splitlines()
    match fmt:
        case "vtt":
            return [text for before, text in pairwise(lines) if "-->" in before]
        case "ass":
            return [line.split(",", 9)[9] for line in lines if line.startswith("Dialogue")]
        case _:
            return lines


_HELLO: _Sentence = (1000, 3000, "Hello there", [(1000, 1500, "Hello"), (1700, 2500, "there")])


# reading


@pytest.mark.parametrize(
    ("text", "words"),
    [
        # the first starts the cue; a word ends where the next starts, the last where the cue does
        ("Hello <00:01.500>there", [(1000, 1500, "Hello"), (1500, 3000, "there")]),
        ("a<00:00:01.500><c> b</c>", [(1000, 1500, "a"), (1500, 3000, "b")]),
        # a timestamp before a blank, or nothing, ends the word before
        ("<00:01.100>a<00:01.500> <00:02.000>b<00:02.500>", [(1100, 1500, "a"), (2000, 2500, "b")]),
        # one of several words: the first's start alone
        ("a<00:01.500> b\nc<00:02.000>", [(1000, 1500, "a"), (1500, None, "b"), (None, None, "c")]),
        # of the cue's own start and end, taken; before, past and out of order, no time
        ("<00:01.000>a<00:03.000>", [(1000, 3000, "a")]),
        ("<00:00.999>a <00:02.000>b", [(1000, 2000, "a"), (2000, 3000, "b")]),
        ("a <00:02.000>b <00:03.001>", [(1000, 2000, "a"), (2000, 3000, "b")]),
        (
            "a <00:02.000>b <00:01.999>c",
            [(1000, 2000, "a"), (2000, None, "b"), (None, None, "c")],
        ),
        # a character's reference as written; a tag no part of a word
        ("<b>a&amp;</b>b <00:02.000>c", [(1000, 2000, "a&amp;b"), (2000, 3000, "c")]),
        # one to the text's end
        ("a <00:02.000", [(1000, 2000, "a")]),
    ],
)
def test_a_webvtts_timestamps_time_its_words(text: str, words: list[_Word]) -> None:
    found = _vtt(text)
    assert found.has_words
    assert _words(found) == words
    assert found.source == ".vtt"
    assert found.cues == (Cue(1000, 3000, text, segment="0"),)


@pytest.mark.parametrize(
    "text",
    [
        "Hello there",
        "<00:01.5>a",
        "<00:01.500 >a",
        "<x00:01.500>a",
        "<00:60.000>a",
        "<60:01.500>a",
        "<01:01.500>a",
        "&lt;00:01.500>a",
    ],
)
def test_no_timestamp_times_none(text: str) -> None:
    found = _vtt(text)
    assert not found.has_words
    assert not found.words
    assert found.cues == (Cue(1000, 3000, text),)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        (r"{\k50}Hello {\kf70}there", [(1000, 1500, "Hello"), (1500, 2200, "there")]),
        # a gap: a tag of a blank, or of nothing
        (r"{\k50}a{\k20} {\ko30}b", [(1000, 1500, "a"), (1700, 2000, "b")]),
        (r"{\k20}{\K30}a", [(1200, 1500, "a")]),
        # past the last tag's end, no word
        (r"{\k50}a{\k10}", [(1000, 1500, "a")]),
        # \kt from the event's start; no number, a second; a decimal cut to the ms
        (r"{\kt100\k20}a{\k}b", [(2000, 2200, "a"), (2200, 3000, "b")]),
        (r"{\kt\k50}a{\kt(120)\k20}b", [(1000, 2200, "a"), (2200, 2400, "b")]),
        (r"{\k12.59}a{\k10}b", [(1000, 1125, "a"), (1125, 1225, "b")]),
        # below 0, the time goes back: the next is out of order
        (r"{\k50}a{\k-20}b{\k10}c", [(1000, 1500, "a"), (1500, 3000, "bc")]),
        # before the first tag, from the event's start
        (r"a {\k0}{\k50}b", [(1000, 1000, "a"), (1000, 1500, "b")]),
        # another tag, a drawing and a break are no word's text; an escape as written
        (r"{\k50\b1}a{\i1}b\Nc", [(1000, None, "ab"), (None, None, "c")]),
        (r"{\k50}a\nb{\k10}\h\{", [(1000, None, "a"), (None, None, "b"), (1500, 1600, r"\h\{")]),
        (r"{\k50}a{\p1}m 0 0{\p0}{\k50}b", [(1000, 1500, "a"), (1500, 2000, "b")]),
    ],
)
def test_an_asss_karaoke_times_its_words(text: str, words: list[_Word]) -> None:
    found = _ass(text)
    assert found.has_words
    assert _words(found) == words


def test_an_asss_other_tags_time_none() -> None:
    assert not _ass(r"{\b1\t(\k50)}a{\be1}").has_words


def test_an_enhanced_lrcs_stamps_time_its_words() -> None:
    lines = [
        "[00:01.00]<00:01.00>Hello <00:01.50>there",
        "[00:03.00]one",
        "[00:04.00]two words",
        "[00:05.00]<00:05.00>a<00:06.00> <00:09.00>b<00:13.00>",
    ]
    found = _lrc("\n".join(lines))
    assert _words(found) == [
        (1000, 1500, "Hello"),
        (1500, 3000, "there"),
        (3000, 4000, "one"),  # its line's: no several of them to tell apart
        (5000, 6000, "a"),
        (9000, 13000, "b"),
    ]
    assert [(cue.start, cue.end, cue.segment) for cue in found.cues] == [
        (1000, 3000, "0"),
        (3000, 4000, "1"),
        (4000, 5000, "2"),
        (5000, 16000, "3"),  # 3 s past its last stamp
    ]


def test_an_lrcs_other_stamps_time_none() -> None:
    # of a minus, of seconds no reader reads
    text = "<-00:01.00>a <00:099.00>b"
    found = _lrc(f"[00:01.00]{text}\n")
    assert not found.has_words
    assert found.cues == (Cue(1000, 4000, text),)


def test_an_lrcs_words_move_with_their_line() -> None:
    found = _lrc("[offset:500]\n[00:01.00][00:11.00]<00:01.00>a <00:01.50>b\n")
    assert _words(found) == [
        (500, 1000, "a"),
        (1000, 10500, "b"),
        (10500, 11000, "a"),
        (11000, 14000, "b"),
    ]


# writing


def test_a_subrips_words_are_whispers_highlighted_cues() -> None:
    written = subverter.write("srt", _timed(_HELLO, (3000, 4000, "Bye", [])), "word")
    cues = [
        ("00:00:01,000 --> 00:00:01,500", "<u>Hello</u> there"),
        ("00:00:01,500 --> 00:00:01,700", "Hello there"),
        ("00:00:01,700 --> 00:00:02,500", "Hello <u>there</u>"),
        ("00:00:02,500 --> 00:00:03,000", "Hello there"),
        ("00:00:03,000 --> 00:00:04,000", "Bye"),
    ]
    assert written.text == "\n".join(
        f"{n}\n{times}\n{text}\n" for n, (times, text) in enumerate(cues, 1)
    )
    assert written.notes == ("1 cues written whole, holding no word of a time: the first, Bye",)


def test_a_cue_of_no_length_is_written_by_word_too() -> None:
    empty = _timed((1000, 1000, "a", [(1000, 1000, "a")]))
    assert "00:00:01,000 --> 00:00:01,000\na\n" in subverter.write("srt", empty, "word").text
    assert _texts("vtt", empty) == ["a"]
    assert _texts("ass", empty) == ["a"]
    assert _texts("lrc", empty) == ["[00:01.00]a"]
    assert _texts("tsv", empty)[1:] == ["1000\t1000\ta"]


@pytest.mark.parametrize(
    ("sentence", "vtt", "ass", "lrc"),
    [
        (
            _HELLO,
            "<c>Hello</c><00:00:01.500> <00:00:01.700><c>there</c><00:00:02.500>",
            r"{\k50}Hello{\k20} {\k80}there{\k50}",
            "[00:01.00]<00:01.00>Hello<00:01.50> <00:01.70>there<00:02.50>",
        ),
        (  # abutting; a break between; the first after the cue's start, the last to its end
            (1000, 3000, "ka\nra", [(1200, 2000, "ka"), (2000, 3000, "ra")]),
            "<00:00:01.200><c>ka</c>",  # its first line's
            r"{\k20}{\k80}ka\N{\k100}ra",
            "[00:01.00]<00:01.20>ka <00:02.00>ra",
        ),
        (  # unspaced, a gap of no blank
            (1000, 3000, "今日", [(1000, 1500, "今"), (2000, 3000, "日")]),
            "<c>今</c><00:00:01.500><00:00:02.000><c>日</c>",
            r"{\k50}今{\k50}{\k100}日",
            "[00:01.00]<00:01.00>今<00:01.50><00:02.00>日",
        ),
    ],
)
def test_a_texts_marks_time_its_words(sentence: _Sentence, vtt: str, ass: str, lrc: str) -> None:
    reading = _timed(sentence)
    assert _texts("vtt", reading) == [vtt]
    assert _texts("ass", reading) == [ass]
    assert _texts("lrc", reading) == [lrc, "[00:03.00]"]
    for fmt in ("vtt", "ass", "lrc"):
        notes = subverter.write(fmt, reading, "word").notes
        assert not [note for note in notes if "breaks" not in note]


@pytest.mark.parametrize(
    ("text", "words", "units"),
    [
        # what no word holds is of the word before, but for what a word follows with no blank
        (
            'Oh, "hi" 9 (yo)',
            [(0, "Oh"), (1, "hi"), (None, "9"), (2, "yo")],
            ["Oh,", '"hi" 9', "(yo)"],
        ),
        ("a-b", [(0, "a"), (1, "b")], ["a-", "b"]),
        ('"a" b', [(0, "a"), (1, "b")], ['"a"', "b"]),
        ("he said a", [(1, "a")], ["he said", "a"]),
        ("he said a", [(0, "a")], ["he said a"]),
        ("he\n(a", [(1, "a")], ["he", "(a"]),
        # a word its text does not hold; one past another word like it is not its place
        ("one two", [(0, "one"), (1, "2"), (2, "two")], ["one", "two"]),
        ("cat a", [(0, "a")], ["cat a"]),
        ("cat a", [(1, "a")], ["cat", "a"]),
        ("a cat a", [(0, "x"), (1, "at"), (2, "a")], ["a cat a"]),
        ("a b a", [(0, "b"), (1, "a")], ["a b", "a"]),
        ("a" * 101 + " b", [(1, "b")], ["a" * 101 + " b"]),
        ("a" * 98 + " b", [(1, "b")], ["a" * 98, "b"]),
    ],
)
def test_a_word_is_found_in_its_text(
    text: str, words: list[tuple[int | None, str]], units: list[str]
) -> None:
    seconds = [(None if s is None else s * 1000, None, word) for s, word in words]
    rows = _texts("tsv", _timed((0, 9000, text, seconds)))[1:]
    assert [row.split("\t")[2] for row in rows] == units


@pytest.mark.parametrize(
    ("words", "rows", "notes"),
    [
        # tied, before the last, at the cue's end, past it: of the word before
        ([(1000, None, "a"), (1000, 1500, "b")], [(1000, 3000, "a b c")], ["b"]),
        ([(1500, None, "a"), (1400, None, "b")], [(1500, 3000, "a b c")], ["b"]),
        ([(1000, None, "a"), (3000, None, "b"), (2000, None, "c")], None, ["b"]),
        ([(1000, None, "a"), (None, 1500, "b")], [(1000, 3000, "a b c")], ["b"]),
        # before the cue's start, from it
        ([(900, 1500, "a"), (2999, None, "b")], [(1000, 1500, "a"), (2999, 3000, "b c")], []),
        # an end past the next's start or the cue's, or by its own start: there
        ([(1000, 2001, "a"), (2000, None, "b")], [(1000, 2000, "a"), (2000, 3000, "b c")], ["a"]),
        ([(1000, 3001, "a")], [(1000, 3000, "a b c")], ["a"]),
        ([(1000, 1000, "a")], [(1000, 3000, "a b c")], ["a"]),
        ([(1000, 3000, "a")], [(1000, 3000, "a b c")], []),
    ],
)
def test_a_time_no_text_can_say_is_left_out(
    words: list[_Word], rows: list[_Word] | None, notes: list[str]
) -> None:
    written = subverter.write("tsv", _timed((1000, 3000, "a b c", words)), "word")
    if rows is None:
        rows = [(1000, 2000, "a b"), (2000, 3000, "c")]
    assert written.text == "start\tend\ttext\n" + "".join(f"{s}\t{e}\t{t}\n" for s, e, t in rows)
    assert [note.rpartition(", ")[2] for note in written.notes if "words'" in note] == notes


def test_each_loss_is_noted() -> None:
    words = [(1000, 1800, "a"), (1500, None, "b"), (1500, None, "c")]
    reading = _timed((1000, 3000, "a b c", words), (3000, 4000, "d e", []))
    late = "1 words' times left out: not in order in their cue, or their text not in its"
    cut = "1 words' ends left out: past the next's start or their cue's end, or by theirs"
    notes = (
        "1 cues written whole, holding no word of a time: the first, d e",
        f"{late}: the first, c",
        f"{cut}: the first, a",
    )
    for fmt in ("srt", "vtt", "ass", "lrc"):
        assert subverter.write(fmt, reading, "word").notes == notes
    apart = "1 cues written a row a word, no row saying its cue: the first, a b c"
    for fmt in ("csv", "tsv"):
        assert subverter.write(fmt, reading, "word").notes == (*notes, apart)


def test_times_are_hundredths_where_the_format_has_them() -> None:
    words = [(1004, 1495, "a"), (1504, 1506, "b"), (1506, None, "c")]
    reading = _timed((1004, 1995, "a b c", words))
    assert _texts("ass", reading) == [r"{\k50}a {\k1}b {\k49}c"]
    assert _texts("lrc", reading)[0] == "[00:01.00]<00:01.00>a <00:01.50>b <00:01.51>c"


def test_an_asss_words_to_come_are_grey() -> None:
    script = subverter.write("ass", _timed(_HELLO), "word").text
    assert "\nStyle: Default,Arial,60,&H00FFFFFF,&H00808080,&H00000000,&H00000000,0," in script
    assert "&H00808080" not in subverter.write("ass", _timed(_HELLO)).text


def test_a_words_look_is_its_own() -> None:
    read = _ass(r"{\k50\c&H0000FF&}re{\b1}d {\k50\r}on\\\{e")
    # the script's own text, by word or not
    written = (subverter.write("ass", read), subverter.write("ass", read, "word"))
    for one in written:
        assert one.text.splitlines()[-1].endswith(r",{\k50\c&H0000FF&}re{\b1}d {\k50\r}on\\\{e")
    red = "<c><c.cff0000>re</c><b><c.cff0000>d</c></b></c><b><c.cff0000> </c></b>"
    text = _texts("vtt", read)[0]
    assert text == f"{red}<00:00:01.500><c>on\\\\{{e</c><00:00:02.000>"
    again = _vtt(text)
    assert _words(again) == [(1000, 1500, "red"), (1500, 2000, "on\\\\{e")]
    note = "1 texts' bold, colours, fonts or the like left out, SubRip by word holding none"
    assert note in subverter.write("srt", read, "word").notes[0]


def test_an_asss_tags_change_at_a_word() -> None:
    read = _vtt("<b>a</b>\\<00:01.500><i>b</i>")
    assert _texts("ass", read) == [rf"{{\k50\b1}}a{{\b0}}\{_WJ}{{\k150\i1}}b"]


@pytest.mark.parametrize("text", [r"a\ {b <b>c d>", "1 --> 2 \\"])
def test_a_subrips_cues_are_of_one_text(text: str) -> None:
    said = text.split()
    words = [(1000 * k, 1000 * k + 500, word) for k, word in enumerate(said)]
    written = subverter.write("srt", _timed((0, 9000, text, words)), "word").text
    found = subverter.read("srt", written.encode(), "t.srt")
    shown = [(s, e, t.replace(_WJ, "").replace("\\{", "{")) for s, e, t in _words(found)]
    assert shown == [(s, e, t) for s, e, t in words]
    assert [(cue.start, cue.end) for cue in found.cues] == [(0, 9000)]


def test_a_speaker_is_no_word() -> None:
    reading = _timed(_HELLO, speaker="Bob")
    assert _texts("vtt", reading)[0].startswith("<v Bob><c>Hello</c>")
    assert _texts("ass", reading) == [r"{\k50}Hello{\k20} {\k80}there{\k50}"]
    assert _texts("csv", reading)[1:] == ['1000,1500,"Bob","Hello"', '1700,2500,"Bob","there"']
    assert _texts("lrc", reading)[0].startswith("[00:01.00]<00:01.00>[Bob]: Hello<00:01.50>")
    found = subverter.read("srt", subverter.write("srt", reading, "word").text.encode(), "t.srt")
    assert [(cue.speaker, cue.text) for cue in found.cues] == [("Bob", "[Bob]: Hello there")]
    assert _words(found) == [*_HELLO[3]]


def test_an_lrcs_line_is_its_first_cues() -> None:
    # joined to another of its start; cut where the next begins; an "&" and a "[" broken
    reading = _timed(
        (1000, 3000, "a &amp; b", [(1000, 1500, "a"), (1500, None, "&amp;"), (2500, None, "b")]),
        (1000, 3000, "[ti:c", [(1000, None, "[ti:c")]),
        (2000, 3000, "[ti:d", [(2000, None, "[ti:d")]),
    )
    written = subverter.write("lrc", reading, "word")
    assert written.text.splitlines() == [
        f"[00:01.00]<00:01.00>a <00:01.50>&{_WJ}amp; b [{_WJ}ti:c",
        f"[00:02.00]<00:02.00>[{_WJ}ti:d",
        "[00:03.00]",
    ]
    late = "words' times left out: not in order in their cue, or their text not in its"
    assert f"1 {late}: the first, b" in written.notes


# the choice


def test_by_word_is_refused_where_none_is_timed() -> None:
    plain = replace(_timed(_HELLO), has_words=False, words=())
    names = {
        "srt": "SubRip by word",
        "vtt": "WebVTT by word",
        "ass": "ASS by word",
        "lrc": "LRC by word",
        "csv": "CSV by word",
        "tsv": "TSV by word",
        "json": "whisper-cli -ojf JSON",
        "json-full": "whisper-cli -ojf JSON",
        "whisperx": "WhisperX JSON",
    }
    assert {*names, "txt"} == set(subverter.WRITTEN)
    for fmt, name in names.items():
        with pytest.raises(subverter.Error) as refused:
            _ = subverter.write(fmt, plain, "word")
        assert str(refused.value) == f"no word timings to write as {name}: test times none"
    for reading in (plain, _timed(_HELLO)):
        with pytest.raises(subverter.Error) as refused:
            _ = subverter.write("txt", reading, "word")
        assert str(refused.value) == "no word timings to write as plain text: it holds no time"


def test_json_by_word_is_its_full_form() -> None:
    reading = _timed(_HELLO)
    full = subverter.write("json-full", reading)
    assert subverter.write("json", reading, "word") == full
    assert subverter.write("json-full", reading, "word") == full
    assert subverter.write("whisperx", reading, "word") == subverter.write("whisperx", reading)


def test_by_chunk_no_word_is_timed() -> None:
    reading = _timed(_HELLO)
    plain = replace(reading, has_words=False, words=())
    note = "2 word timings left out: written by chunk"
    for fmt in subverter.WRITTEN:
        target = "json" if fmt == "json-full" else fmt
        whole = subverter.write(target, plain)
        assert subverter.write(fmt, plain, "chunk") == whole
        assert subverter.write(fmt, reading, "chunk") == (whole.text, (*whole.notes, note))


@pytest.mark.parametrize(
    ("fmt", "read", "text", "chunk"),
    [
        ("vtt", _vtt, "<c>a</c><00:01.500> b<00:02", "<c>a</c> b"),
        (
            "ass",
            _ass,
            r"{\k50}a{\k10\b1} {}b\N\{{c\kt9\kf9(1)}{\t(\k9)}{\K1\ko1}",
            r"a{\b1} {}b\N\{{c}{\t(\k9)}",
        ),
        ("lrc", _lrc_line, "<00:01.00>a <00:01.50>b", "a b"),
    ],
)
def test_a_text_into_its_own_format_keeps_its_marks_but_by_chunk(
    fmt: str, read: Callable[[str], Reading], text: str, chunk: str
) -> None:
    reading = read(text)
    whole = subverter.write(fmt, reading)
    assert text in whole.text
    assert not whole.notes
    assert subverter.write(fmt, reading, "word") == whole
    written = subverter.write(fmt, reading, "chunk")
    assert written.text == whole.text.replace(text, chunk)
    assert written.notes == (f"{len(reading.words)} word timings left out: written by chunk",)


def test_a_highlighted_file_by_word_is_highlighted_again() -> None:
    srt = subverter.write("srt", _timed(_HELLO), "word").text
    found = subverter.read("srt", srt.encode(), "t.srt")
    assert subverter.write("srt", found, "word").text == srt
    assert "<u>" not in subverter.write("srt", found).text
    vtt = "WEBVTT\n\n" + srt.replace(",", ".")
    found = subverter.read("vtt", vtt.encode(), "t.vtt")
    assert _texts("vtt", found) == _texts("vtt", _timed(_HELLO))


# every form reads back


@st.composite
def _sentences(draw: st.DrawFn) -> list[_Sentence]:
    """Sentences of words in order, some with a gap after them, each text unlike the last's."""
    found: list[_Sentence] = []
    at = 0
    for k in range(draw(st.integers(1, 3))):
        start = at
        words: list[_Word] = []
        for n in range(draw(st.integers(2, 4))):
            at += 10 * draw(st.integers(0, 3))
            end = at + 10 * draw(st.integers(1, 200))
            text = draw(st.text(st.sampled_from("ab.<>&{}\\[]:1é今"), min_size=1, max_size=4))
            words.append((at, end, f"{k}{text}{n}"))
            at = end
        at += 10 * draw(st.integers(0, 3))
        found.append((start, at, " ".join(text for *_, text in words), words))
    return found


@settings(max_examples=300)
@pytest.mark.parametrize("fmt", ["srt", "vtt", "ass", "lrc", "json", "whisperx"])
@given(_sentences())
def test_words_written_are_read_back(fmt: str, sentences: list[_Sentence]) -> None:
    reading = _timed(*sentences)
    written = subverter.write(fmt, reading, "word")
    assert not [note for note in written.notes if "word" in note]
    by = "json" if fmt == "whisperx" else fmt
    # again into plain JSON: its texts as their markup is drawn
    found = subverter.read(by, written.text.encode(), f"t.{by}")
    found = subverter.read(
        "json", subverter.write("whisperx", found, "word").text.encode(), "t.json"
    )
    cues = [
        (cue.start, cue.end, cue.text.replace(_WJ, "")) for cue in found.cues if cue.text.strip()
    ]
    assert cues == [(start, end, text) for start, end, text, _ in sentences]
    said = [(start, end, text.replace(_WJ, "")) for start, end, text in _words(found)]
    assert said == [word for *_, words in sentences for word in words]


@pytest.mark.parametrize("fmt", ["srt", "vtt", "ass", "lrc", "csv"])
@given(sentences=_sentences(), late=st.lists(st.none() | st.integers(0, 3000)))
def test_by_word_a_text_says_what_it_says_by_chunk(
    fmt: str, sentences: list[_Sentence], late: list[int | None]
) -> None:
    whole = _timed(*sentences)
    times = iter(late)
    words = tuple(replace(w, start=next(times, w.start)) for w in whole.words)
    written = subverter.write(fmt, replace(whole, words=words), "word").text
    found = subverter.read(fmt, written.encode(), f"t.{fmt}")
    if fmt == "csv":
        said = "".join(cue.text for cue in found.cues)
    else:
        lines = subverter.write("txt", found).text.splitlines()
        said = "".join(lines[k] for k in range(len(lines)) if not k or lines[k] != lines[k - 1])
    assert said.replace(" ", "").replace(_WJ, "") == "".join(
        text.replace(" ", "") for _, _, text, _ in sentences
    )


@pytest.mark.parametrize("fmt", ["vtt", "ass", "lrc", "csv"])
@pytest.mark.parametrize("piece", ["a ", "a", "<", "{\\k1}", "<00:01.00>", "&"])
def test_a_long_text_is_timed_in_linear_time(fmt: str, piece: str) -> None:
    text = piece * 20_000
    words: list[_Word] = [(k, None, "zz" if k % 2 else piece.strip()) for k in range(20_000)]
    assert subverter.write(fmt, _timed((0, 20_000, text, words)), "word").text
