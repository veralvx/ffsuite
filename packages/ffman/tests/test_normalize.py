"""subs.normalize's words, each placed in its sentence's window by the rules ``_place`` states; its cues."""

import pytest
from subverter.markup import Markup
from subverter.transcript import Cue, Timing

from ffman.subs.normalize import cues, words
from ffman.subs.transcript import Chunk, Word

type Raw = tuple[int | None, int | None, str]
WINDOW = Chunk(1000, 2000, "a sentence", "0")


@pytest.mark.parametrize(
    ("raw", "times", "placed"),
    [
        pytest.param(
            [(500, 1400, "a"), (1500, 1600, "b")],
            [(1000, 1400), (1500, 1600)],
            0,
            id="a start before the window counts from its start",
        ),
        pytest.param(
            [(1000, 1100, "a"), (2000, 2100, "b")],
            [(1000, 1100), (1100, 2000)],
            1,
            id="one at the window's end is none: placed after its anchor's end",
        ),
        pytest.param(  # 10 ms each, the 380 left by characters: 2 of 3 are 253
            [(None, None, "aa"), (None, None, "b"), (1400, 1500, "c")],
            [(1000, 1263), (1263, 1400), (1400, 1500)],
            2,
            id="words before the first anchor share what is before it",
        ),
        pytest.param(
            [(None, None, "a"), (1000, 1200, "b"), (1500, 1600, "c")],
            [(1000, 1250), (1250, 1500), (1500, 1600)],
            1,
            id="an anchor at the window's start: they join its group, its end before its start",
        ),
        pytest.param(
            [(1000, 1100, "a"), (1000, 1200, "b"), (1500, 1600, "c")],
            [(1000, 1250), (1250, 1500), (1500, 1600)],
            1,
            id="a word starting with its anchor ties it: the group shares it all",
        ),
        pytest.param(
            [(1000, 1100, "a"), (1000, 1200, "b"), (1500, 1600, "c"), (None, None, "d")],
            [(1000, 1250), (1250, 1500), (1500, 1600), (1600, 2000)],
            2,
            id="the next group's anchor, untied, keeps its end",
        ),
        pytest.param(
            [(1200, 1300, "a"), (1100, 1150, "b"), (1500, 1600, "c")],
            [(1200, 1300), (1300, 1500), (1500, 1600)],
            1,
            id="a start before its anchor's is none",
        ),
        pytest.param(  # 10 ms each, 980 by characters
            [(1000, 1000, "a"), (None, None, "b")],
            [(1000, 1500), (1500, 2000)],
            1,
            id="an anchor of no length has no end of its own",
        ),
        pytest.param(
            [(1000, 1500, "a"), (None, None, "b"), (1500, 1600, "c")],
            [(1000, 1250), (1250, 1500), (1500, 1600)],
            1,
            id="an end at the next anchor's start leaves its followers no room",
        ),
        pytest.param(
            [(1000, None, "a"), (None, None, "b")],
            [(1000, 1500), (1500, 2000)],
            1,
            id="an anchor of no end shares its group",
        ),
        pytest.param(
            [(1000, 1700, "a"), (1500, 1600, "b")],
            [(1000, 1500), (1500, 1600)],
            0,
            id="an end past the next word's start is cut there",
        ),
        pytest.param(  # 25 ms for 3: 8 each, the 1 left by characters
            [(1000, 1975, "a"), (None, None, "bbb"), (None, None, "c"), (None, None, "d")],
            [(1000, 1975), (1975, 1984), (1984, 1992), (1992, 2000)],
            3,
            id="less than a step each where there is no room",
        ),
        pytest.param(
            [(1000, 1998, "a"), (None, None, "b"), (None, None, "c"), (None, None, "d")],
            [(1000, 1998), (1998, 1999), (1999, 1999), (1999, 2000)],
            3,
            id="less than a ms each",
        ),
    ],
)
def test_a_sentence_s_words(raw: list[Raw], times: list[tuple[int, int]], placed: int) -> None:
    timed = [Timing("0", start, end, text) for start, end, text in raw]
    out = tuple(Word("0", a, b, text) for (a, b), (_, _, text) in zip(times, raw, strict=True))
    assert words((WINDOW,), timed, Markup.PLAIN) == (out, placed, 0)


def test_a_bare_sentence_is_counted_the_next_s_words_placed() -> None:
    """None of its words timed; the words of no sentence (no segment), none's."""
    chunks = (WINDOW, Chunk(2000, 3000, "next", "1"), Chunk(3000, 4000, "a cue", ""))
    timed = [
        Timing("", 3000, 3100, "z"),
        Timing("0", None, None, "a"),
        Timing("1", 2000, 2500, "b"),
    ]
    assert words(chunks, timed, Markup.PLAIN) == ((Word("1", 2000, 2500, "b"),), 0, 1)


def test_a_lead_is_cleaned_as_its_text() -> None:
    """A speaker's ``&amp;`` in a WebVTT is ``&`` in both, so the text still starts with it."""
    raw = Cue(0, 1000, "[A&amp;B]: hi", "", "[A&amp;B]: ")
    (chunk,) = cues((raw,), Markup.WEBVTT).chunks
    assert (chunk.text, chunk.lead) == ("[A&B]: hi", "[A&B]:")
