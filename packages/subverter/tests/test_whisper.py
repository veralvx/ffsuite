"""whisper JSON against its rules (``readers/whisper.py``, docs/decisions.md's rows): whisper-cli's
offsets and tokens, OpenAI whisper's and WhisperX's seconds and words, each value as typed; its
refusals.

Every expectation is worked by hand from a rule, not taken from a run: what a reader yields
before ffman's normalising (no trim, no sort, no clamp, no cue dropped).
"""

import json
import re
import time
from collections.abc import Mapping, Sequence
from itertools import groupby
from typing import Final, cast

import pytest
import subverter
from hypothesis import given, settings
from hypothesis import strategies as st
from subverter import Cue, Markup, Reading, Timing

_NUL_NOTE: Final = "{n} NULs read as U+FFFD, as the W3C reads them: the first in {where}"

# --- whisper JSON: refused unless whisper-cli's, OpenAI whisper's or WhisperX's

_NOT_A_TRANSCRIPT: Final = (
    "not a whisper-cli (.transcription), OpenAI API (.words), "
    + "OpenAI whisper or WhisperX (.segments) JSON transcript"
)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"{", "not valid JSON"),
        # closed: an unclosed one is invalid JSON too, which a machine whose parser holds
        # 100000 levels reports first
        pytest.param(
            b"[" * 100_000 + b"]" * 100_000,
            "JSON nested too deeply to be a transcript",
            id="100000 deep",
        ),
        pytest.param(
            b"[" * 1001 + b"]" * 1001, "JSON nested too deeply to be a transcript", id="1001 deep"
        ),
        pytest.param(b"[" * 1000 + b"]" * 1000, _NOT_A_TRANSCRIPT, id="1000 deep"),
        (b"[]", _NOT_A_TRANSCRIPT),
        (b"5", _NOT_A_TRANSCRIPT),
        (b'{"transcription": [{"tokens": [{"text": 5}]}]}', "unreadable whisper-cli -ojf JSON"),
    ],
)
def test_a_json_not_a_transcript_is_refused(data: bytes, message: str) -> None:
    with pytest.raises(subverter.Error, match=f"^{re.escape(message)}: a\\.json$"):
        _ = subverter.read("json", data, "a.json")


def test_json_past_the_parsers_stack_is_refused_as_too_deep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # the machine's limit, wherever it falls: a RecursionError from json.loads itself
    def out_of_stack(*_args: object, **_kwargs: object) -> object:
        raise RecursionError

    monkeypatch.setattr(json, "loads", out_of_stack)
    message = "JSON nested too deeply to be a transcript: a.json"
    with pytest.raises(subverter.Error, match=f"^{re.escape(message)}$"):
        _ = subverter.read("json", b"[]", "a.json")


# --- whisper-cli: offsets in ms; with -ojf, words from tokens, DTW times where they hold


def _cli(entries: list[object], language: str = "en") -> bytes:
    return json.dumps({"result": {"language": language}, "transcription": entries}).encode()


def test_whisper_cli_without_tokens_is_cues_alone_their_text_as_written() -> None:
    data = _cli([{"offsets": {"from": 0, "to": 1500}, "text": " Hi"}])
    assert subverter.read("json", data, "a.json") == Reading(
        "whisper-cli JSON",
        markup=Markup.PLAIN,
        has_words=False,
        cues=(Cue(0, 1500, " Hi", "0"),),
        language="en",
    )


def _token(text: object, start: int, end: int, dtw: object = None) -> dict[str, object]:
    token: dict[str, object] = {"text": text, "offsets": {"from": start, "to": end}}
    if dtw is not None:
        token["t_dtw"] = dtw
    return token


def test_words_from_tokens_timed_by_dtw_where_inside_and_in_order() -> None:
    # " He" + "llo" one word (a leading space starts one); [_TT_] skipped; t_dtw in 10 ms units
    tokens = [_token(" He", 0, 200, 5), _token("llo", 200, 400, 15), _token(" world", 400, 900, 50)]
    tokens.append(_token("[_TT_150]", 900, 1000))
    data = _cli([{"offsets": {"from": 0, "to": 1000}, "text": " Hello world", "tokens": tokens}])
    reading = subverter.read("json", data, "a.json")
    assert (reading.source, reading.has_words, reading.notes) == ("whisper-cli -ojf JSON", True, ())
    # each word from the last one's DTW time, its end, to its own last token's
    assert reading.words == (Timing("0", 0, 150, " Hello"), Timing("0", 150, 500, " world"))


def test_whisper_clis_dtw_times_are_its_words_ends() -> None:
    """whisper-cli 1.8.4 -m tiny.en -ojf -dtw tiny.en on its samples/jfk.wav, a second sentence.

    `ask` is said from 8.2 s to 8.6 (the offsets, an independent measure, say 8.24): read as
    starts, the times had each word one late.
    """
    before: object = _entry(
        0, 7960, _token(" for", 6880, 6900, 726), _token(" you", 7010, 7550, 802)
    )
    said = ((" ask", 8240, 8240, 866), (" what", 8290, 8490, 894), (" country", 10020, 10760, 1074))
    after = _entry(7960, 10760, *(_token(*t) for t in said), _token(".", 10760, 10760, 1074))
    found = subverter.read("json", _cli([before, after]), "a.json")
    assert found.words == (
        Timing("0", 0, 7260, " for"),
        Timing("0", 7260, 7960, " you"),  # past its sentence's end: at it
        Timing("1", 8020, 8660, " ask"),  # from the sentence before's own last time
        Timing("1", 8660, 8940, " what"),
        Timing("1", 8940, 10740, " country."),
    )
    assert found.notes == ()


@pytest.mark.parametrize("last", [100, 170], ids=["past the first's end", "at the start"])
def test_a_dtw_time_of_another_window_starts_no_word(last: int) -> None:
    # whisper.cpp reads a window's times from its own start: one before may be past it
    entries: list[object] = [
        _entry(0, 1000, _token(" a", 0, 1, last)),
        _entry(1000, 2000, _token(" b", 0, 1, 170)),
    ]
    found = subverter.read("json", _cli(entries), "a.json")
    assert found.words[1] == Timing("1", 1000, 1700, " b")


def test_dtw_out_of_order_falls_back_to_the_offsets_and_says_so() -> None:
    tokens = [_token(" one", 0, 400, 60), _token(" two", 400, 900, 20)]  # 600 ms, then 200: back
    data = _cli([{"offsets": {"from": 0, "to": 1000}, "text": " one two", "tokens": tokens}])
    reading = subverter.read("json", data, "a.json")
    assert reading.words == (Timing("0", 0, 400, " one"), Timing("0", 400, 900, " two"))
    assert reading.notes == (
        "DTW word times were outside their sentence or not in order in 1 of 1 sentences: used token offsets there",
    )


@pytest.mark.parametrize(
    "window",
    [
        {"from": None, "to": 900},
        {"from": 0, "to": "zz"},
        {"from": 900, "to": 100},
        {"from": 500, "to": 500},
        {"from": -900, "to": 0},
    ],
    ids=["no start", "no end", "ending before it begins", "of no length", "before 0"],
)
def test_a_sentence_no_player_shows_is_no_dtw_sentence(window: dict[str, object]) -> None:
    # no time, or none a player shows, to check its DTW times against: its cue its consumer's to
    # drop, noted -- before, counted a fallback too (`2 of 2`, then `1 cues dropped`)
    data = _cli(
        [
            {"offsets": window, "text": " gone", "tokens": [_token(" gone", 0, 900, 10)]},
            {
                "offsets": {"from": 1000, "to": 2000},
                "text": " late",
                "tokens": [_token(" late", 1000, 2000, 50)],
            },
        ]
    )
    reading = subverter.read("json", data, "a.json")
    assert reading.notes == (
        "DTW word times were outside their sentence or not in order in 1 of 1 sentences: used token offsets there",
    )
    # its token offsets; before 0, its times in order: it is dropped all the same
    assert [w.start for w in reading.words] == [-900 if window["to"] == 0 else 0, 1000]


def test_a_language_without_spaces_makes_every_token_a_word() -> None:
    tokens = [_token("東", 0, 300), _token("京", 300, 600)]
    data = _cli(
        [{"offsets": {"from": 0, "to": 600}, "text": "東京", "tokens": tokens}], language="ja"
    )
    assert subverter.read("json", data, "a.json").words == (
        Timing("0", 0, 300, "東"),
        Timing("0", 300, 600, "京"),
    )


# whisper-cli writes each token's bytes (whisper_token_to_str) and escapes only `"` and `\`: a
# character its vocabulary lacks spans tokens, so the file is not UTF-8; a control character raw


def _with_bytes(value: object, texts: list[bytes]) -> bytes:
    """``value`` as JSON, each ``"@N@"`` string written as ``texts[N]``'s bytes: whisper-cli's way."""
    data = json.dumps(value).encode()
    for k, text in enumerate(texts):
        data = data.replace(f'"@{k}@"'.encode(), b'"' + text + b'"')
    return data


def _sentence(start: int, end: int, text: str, *tokens: dict[str, object]) -> dict[str, object]:
    return {"offsets": {"from": start, "to": end}, "text": text, "tokens": list(tokens)}


# " café", its é split over two tokens: C3, then A9
_SPLIT: Final = _with_bytes(
    {
        "transcription": [
            _sentence(0, 1000, "@0@", _token("@1@", 0, 500, 10), _token("@2@", 500, 1000, 60))
        ]
    },
    [" café".encode(), b" caf\xc3", b"\xa9"],
)


@pytest.mark.parametrize("bom", [b"", b"\xef\xbb\xbf"], ids=["", "a BOM"])
def test_a_character_split_across_tokens_is_joined_into_its_word(bom: bytes) -> None:
    reading = subverter.read("json", bom + _SPLIT, "a.json")
    assert reading.cues == (Cue(0, 1000, " café", "0"),)
    assert reading.words == (Timing("0", 0, 600, " café"),)  # to its last byte's token's time


def test_without_spaces_a_split_character_is_one_word_over_its_tokens() -> None:
    # 鬱 (E9 AC B1), not one of whisper's tokens: two of them -- one word, from the first's start
    tokens = (_token("@1@", 0, 300), _token("@2@", 300, 600), _token("は", 600, 900))
    sentence = _sentence(0, 900, "@0@", *tokens)
    data = _with_bytes(
        {"result": {"language": "ja"}, "transcription": [sentence]},
        ["鬱は".encode(), b"\xe9\xac", b"\xb1"],
    )
    assert subverter.read("json", data, "a.json").words == (
        Timing("0", 0, 600, "鬱"),
        Timing("0", 600, 900, "は"),
    )


def test_a_character_over_three_tokens_is_one() -> None:
    # 😀 (F0 9F 98 80) over " F0 9F", "98", "80": one word, the three tokens' span
    tokens = (_token("@0@", 0, 100), _token("@1@", 100, 200), _token("@2@", 200, 300))
    sentence = _sentence(0, 300, " 😀", *tokens)
    data = _with_bytes({"transcription": [sentence]}, [b" \xf0\x9f", b"\x98", b"\x80"])
    assert subverter.read("json", data, "a.json").words == (Timing("0", 0, 300, " 😀"),)


def test_a_character_split_across_sentences_is_the_one_where_it_starts() -> None:
    # -ml N splits a sentence between tokens: é's C3 ends one, its A9 starts the next
    first = _sentence(0, 500, "@0@", _token("@0@", 0, 500))
    second = _sentence(500, 1000, "@1@", _token("@2@", 500, 600), _token(" ok", 600, 1000))
    data = _with_bytes({"transcription": [first, second]}, [b" caf\xc3", b"\xa9 ok", b"\xa9"])
    reading = subverter.read("json", data, "a.json")
    assert reading.cues == (Cue(0, 500, " café", "0"), Cue(500, 1000, " ok", "1"))
    assert reading.words == (Timing("0", 0, 500, " café"), Timing("1", 600, 1000, " ok"))


@pytest.mark.parametrize(
    ("data", "where"),
    [
        (_with_bytes({"transcription": [{"text": "@0@"}]}, [b"caf\xe9"]), ".transcription[0].text"),
        (
            _with_bytes(
                {"transcription": [_sentence(0, 500, " ok", _token("@0@", 0, 500))]}, [b" \xc3"]
            ),
            ".transcription[0].tokens[0].text",
        ),
        (
            _with_bytes({"transcription": [{"text": "@0@"}, {"text": "@1@"}]}, [b"\xc3", b"x"]),
            ".transcription[0].text",
        ),
        (
            _with_bytes(
                {"transcription": [{"text": "@0@"}, {"text": "@1@"}]}, [b"\xc3", b"\xa9\xff"]
            ),
            ".transcription[1].text",
        ),
        (_with_bytes({"segments": [{"text": "@0@"}]}, [b"\xff"]), ".segments[0].text"),
        (
            b'{"segments": [{"text": "a", "words": [{"word": "\\ud800"}]}]}',
            ".segments[0].words[0].word",
        ),
    ],
    ids=[
        "a Latin-1 byte",
        "a character never completed",
        "a character broken by the next text",
        "a byte past a character joined",
        "WhisperX",
        "a lone surrogate",
    ],
)
def test_text_not_utf8_once_joined_is_refused_where_it_is(data: bytes, where: str) -> None:
    with pytest.raises(subverter.Error, match=f"^{re.escape(f'not UTF-8: a.json ({where})')}$"):
        _ = subverter.read("json", data, "a.json")


def test_in_a_file_not_utf8_an_escaped_byte_surrogate_is_its_byte() -> None:
    # surrogateescape's: the raw byte B1 and the escape \udcb1 are one string once read
    data = b'{"segments": [{"text": "\xe9\xac"}, {"text": "\\udcb1"}]}'
    assert [c.text for c in subverter.read("json", data, "a.json").cues] == ["鬱", ""]


def test_a_nul_in_a_word_reads_as_u_fffd_noted_by_its_path() -> None:
    whisperx = {"segments": [{"start": 1, "end": 2, "text": "ab", "words": [{"word": "a\u0000b"}]}]}
    reading = subverter.read("json", json.dumps(whisperx).encode(), "a.json")
    assert [w.text for w in reading.words] == ["a\ufffdb"]
    assert reading.notes == (_NUL_NOTE.format(n=1, where=".segments[0].words[0].word"),)
    tokens = [_token(" a\u0000b", 0, 500)]
    cli = _cli([{"offsets": {"from": 0, "to": 500}, "text": " ab", "tokens": tokens}])
    reading = subverter.read("json", cli, "a.json")
    assert [w.text for w in reading.words] == [" a\ufffdb"]
    where = ".transcription[0].tokens[0].text"
    assert reading.notes == (_NUL_NOTE.format(n=1, where=where),)


def test_a_raw_control_character_reads_as_its_escaped_form() -> None:
    escaped = _cli([{"offsets": {"from": 0, "to": 1500}, "text": " a\tb\nc"}])
    raw = escaped.replace(b"\\t", b"\t").replace(b"\\n", b"\n")
    assert raw != escaped
    assert subverter.read("json", raw, "a.json") == subverter.read("json", escaped, "a.json")


# --- WhisperX: segments in seconds, their words their own; a value of the wrong kind is none


def test_whisperx_segments_and_words_in_seconds() -> None:
    words = [{"word": "Hi", "start": 0.5, "end": 0.8}, {"word": "there", "start": 0.9, "end": 1.25}]
    data = json.dumps(
        {"segments": [{"start": 0.5, "end": 1.25, "text": "Hi there", "words": words}]}
    )
    assert subverter.read("json", data.encode(), "a.json") == Reading(
        "WhisperX JSON",
        markup=Markup.PLAIN,
        has_words=True,
        cues=(Cue(500, 1250, "Hi there", "0"),),
        words=(Timing("0", 500, 800, "Hi"), Timing("0", 900, 1250, "there")),
    )


@pytest.mark.parametrize(
    ("segment", "text", "lead"),
    [
        ({"speaker": "SPEAKER_00"}, "[SPEAKER_00]: Hi there", "[SPEAKER_00]: "),
        ({"speaker": 1}, "[1]: Hi there", "[1]: "),  # its JSON, as any value's text
        ({"speaker": 0}, "[0]: Hi there", "[0]: "),  # a speaker 0 is one
        ({}, " Hi there ", ""),  # a segment no speaker turn meets (`diarize.py`): none
        ({"speaker": None}, " Hi there ", ""),
        ({"speaker": ""}, " Hi there ", ""),
    ],
    ids=["diarized", "a number", "zero", "none", "null", "empty"],
)
def test_a_whisperx_speaker_leads_its_text_as_its_subrip_writes_it(
    segment: dict[str, object], text: str, lead: str
) -> None:
    # WriteSRT, WriteVTT and WriteTXT (`utils.py`): `[SPEAKER_00]: ` before the text, stripped
    data = json.dumps({"segments": [{"start": 0, "end": 1, "text": " Hi there ", **segment}]})
    assert subverter.read("json", data.encode(), "a.json").cues == (
        Cue(0, 1000, text, "0", lead, lead[1:-3]),
    )


def test_a_whisper_cli_speaker_leads_its_text_as_its_subrip_writes_it() -> None:
    # -di: `"speaker": "0"`; its SubRip, `.txt` and `.lrc` `(speaker 0)` and the text (`cli.cpp`)
    entries: list[object] = [
        {"offsets": {"from": 0, "to": 1000}, "text": " Hi", "speaker": "0"},
        {"offsets": {"from": 1000, "to": 2000}, "text": " there", "speaker": "?"},
    ]
    assert subverter.read("json", _cli(entries), "a.json").cues == (
        Cue(0, 1000, "(speaker 0) Hi", "0", "(speaker 0)", "0"),
        Cue(1000, 2000, "(speaker ?) there", "1", "(speaker ?)", "?"),
    )


@pytest.mark.parametrize("text", ["", "  ", None], ids=["empty", "blank", "null"])
def test_a_speaker_of_no_text_is_none_its_cue_empty(text: str | None) -> None:
    # an empty cue dropped (Transcripts), as WhisperX's SubRip writes no cue of no word
    wx = {"segments": [{"start": 0, "end": 1, "text": text, "speaker": "SPEAKER_00"}]}
    assert [
        (c.text.strip(), c.lead)
        for c in subverter.read("json", json.dumps(wx).encode(), "a.json").cues
    ] == [("", "")]
    cli = _cli([{"offsets": {"from": 0, "to": 1000}, "text": text, "speaker": "0"}])
    assert [(c.text.strip(), c.lead) for c in subverter.read("json", cli, "a.json").cues] == [
        ("", "")
    ]


@pytest.mark.parametrize(
    ("data", "where"),
    [
        (b'{"segments": [{"text": "a", "speaker": "S\xff"}]}', ".segments[0].speaker"),
        (b'{"segments": [{"text": "a", "speaker": "\\ud800"}]}', ".segments[0].speaker"),
        (
            b'{"transcription": [{"offsets": {"from": 0, "to": 1}, "text": "a", "speaker": "\xff"}]}',
            ".transcription[0].speaker",
        ),
    ],
    ids=["WhisperX", "a lone surrogate", "whisper-cli"],
)
def test_a_speaker_not_utf8_is_refused_where_it_is(data: bytes, where: str) -> None:
    with pytest.raises(subverter.Error, match=f"^{re.escape(f'not UTF-8: a.json ({where})')}$"):
        _ = subverter.read("json", data, "a.json")


def test_a_nul_in_a_speaker_reads_as_u_fffd_noted_by_its_path() -> None:
    wx = {"segments": [{"start": 0, "end": 1, "text": "a", "speaker": "S\u0000"}]}
    reading = subverter.read("json", json.dumps(wx).encode(), "a.json")
    assert [c.text for c in reading.cues] == ["[S\ufffd]: a"]
    assert reading.notes == (_NUL_NOTE.format(n=1, where=".segments[0].speaker"),)
    cli = _cli([{"offsets": {"from": 0, "to": 1}, "text": " a", "speaker": "\u0000"}])
    reading = subverter.read("json", cli, "a.json")
    assert [c.text for c in reading.cues] == ["(speaker \ufffd) a"]
    assert reading.notes == (_NUL_NOTE.format(n=1, where=".transcription[0].speaker"),)


def test_a_nul_in_an_ojf_speaker_is_noted() -> None:
    entry = {"offsets": {"from": 0, "to": 500}, "text": " a", "speaker": "\u0000"}
    reading = subverter.read("json", _cli([{**entry, "tokens": [_token(" a", 0, 500)]}]), "a.json")
    assert reading.notes == (_NUL_NOTE.format(n=1, where=".transcription[0].speaker"),)


@pytest.mark.parametrize(
    ("doc", "where"),
    [
        (
            {"segments": [{"text": "a", "speaker": "\u0000"}, {"text": "\u0000"}]},
            ".segments[0].speaker",
        ),
        (
            {"segments": [{"text": "a", "words": [{"word": "\u0000"}]}, {"text": "\u0000"}]},
            ".segments[0].words[0].word",
        ),
        (
            {
                "transcription": [
                    {"text": " a", "speaker": "\u0000", "tokens": [_token(" a", 0, 1)]},
                    {"text": " \u0000", "tokens": [_token(" \u0000", 1, 2)]},
                ]
            },
            ".transcription[0].speaker",
        ),
        (  # its speaker after its words
            {"segments": [{"text": "a", "speaker": "\u0000", "words": [{"word": "\u0000"}]}]},
            ".segments[0].words[0].word",
        ),
        (  # two speakers': the first
            {"segments": [{"text": "a", "speaker": "\u0000"}, {"text": "b", "speaker": "\u0000"}]},
            ".segments[0].speaker",
        ),
    ],
    ids=["a speaker", "a word", "an -ojf speaker", "a word before", "two speakers"],
)
def test_the_nul_note_names_the_first_in_the_file(doc: dict[str, object], where: str) -> None:
    # its writer's order: each sentence's text, its words or tokens, then its speaker
    notes = subverter.read("json", json.dumps(doc).encode(), "a.json").notes
    assert [n.split(": the first in ")[1] for n in notes] == [where]


def test_a_character_split_across_speakers_is_refused() -> None:
    # each speaker read alone: no character joined from the next one's
    data = b'{"segments": [{"text": "a", "speaker": "\xe4\xbd"}, {"text": "b", "speaker": "\xa0"}]}'
    with pytest.raises(subverter.Error, match=r"^not UTF-8: a\.json \(\.segments\[0\]\.speaker\)$"):
        _ = subverter.read("json", data, "a.json")


def test_whisperx_values_as_typed() -> None:
    # a decimal string a number, rounded half up to the ms (1.0005 s: 1000.5 ms, 1001); true no
    # time; null text nothing; a number as text its JSON; a JSON number past a double no time
    segments = [
        {"start": "1.0005", "end": True, "text": None},
        {"start": 1e999, "end": 0, "text": 5},
    ]
    data = b'{"segments": ' + json.dumps(segments).replace("Infinity", "1e999").encode() + b"}"
    assert subverter.read("json", data, "a.json") == Reading(
        "WhisperX JSON",
        markup=Markup.PLAIN,
        has_words=False,
        cues=(Cue(1001, None, "", "0"), Cue(None, 0, "5", "1")),
    )


# --- OpenAI whisper: .segments shaped as WhisperX's, by the same rules; its top-level text names it

# transcribe() returns dict(text, segments, language), WriteJSON dumping it whole -- its text ""
# when nothing is decoded; no WhisperX result writes a top-level text (decisions' "Whisper names")
_OPENAI_SEGMENT: Final = {
    "id": 0, "seek": 0, "start": 0.5, "end": 1.25, "text": " Hi there", "tokens": [50364],
    "temperature": 0.0, "avg_logprob": -0.2, "compression_ratio": 0.9, "no_speech_prob": 0.01,
}  # fmt: skip
_OPENAI_WORDS: Final = [
    {"word": " Hi", "start": 0.5, "end": 0.8, "probability": 0.9},
    {"word": " there", "start": 0.9, "end": 1.25, "probability": 0.8},
]


@pytest.mark.parametrize(
    ("doc", "source", "words"),
    [
        (
            {"text": " Hi there", "segments": [_OPENAI_SEGMENT], "language": "en"},
            "OpenAI whisper JSON",
            (),
        ),
        (
            {
                "text": " Hi there",
                "segments": [{**_OPENAI_SEGMENT, "words": _OPENAI_WORDS}],
                "language": "en",
            },
            "OpenAI whisper JSON",
            (Timing("0", 500, 800, " Hi"), Timing("0", 900, 1250, " there")),
        ),
        (
            {"segments": [{"start": 0.5, "end": 1.25, "text": " Hi there"}], "language": "en"},
            "WhisperX JSON",
            (),
        ),
        (
            {"text": 5, "segments": [{"start": 0.5, "end": 1.25, "text": " Hi there"}]},
            "WhisperX JSON",
            (),
        ),
        (
            {"text": " Hi there", "segments": [{"start": 0.5, "end": 1.25, "text": " Hi there"}]},
            "OpenAI whisper JSON",
            (),
        ),
    ],
    ids=[
        "OpenAI",
        "OpenAI, --word_timestamps",
        "WhisperX unaligned",
        "a text no string",
        "a text, no other key",
    ],
)
def test_a_segments_json_is_named_by_its_writers_keys(
    doc: dict[str, object], source: str, words: tuple[Timing, ...]
) -> None:
    found = subverter.read("json", json.dumps(doc).encode(), "a.json")
    assert found == Reading(
        source,
        markup=Markup.PLAIN,
        has_words=bool(words),
        cues=(Cue(500, 1250, " Hi there", "0"),),
        words=words,
        language=str(doc.get("language", "")),
    )


def test_openai_whispers_json_of_nothing_decoded_is_named_so() -> None:
    doc: dict[str, object] = {"text": "", "segments": [], "language": "en"}
    found = subverter.read("json", json.dumps(doc).encode(), "a.json")
    assert (found.source, found.cues) == ("OpenAI whisper JSON", ())


@pytest.mark.parametrize(("seconds", "end"), [("1e305", 10**308), ("1e306", None)])
def test_a_time_past_a_doubles_range_is_none(seconds: str, end: int | None) -> None:
    # in ms: 10**308 is inside a double's range (its largest, ~1.8e308), 10**309 past it
    data = f'{{"segments": [{{"start": 0, "end": {seconds}, "text": "x"}}]}}'.encode()
    assert subverter.read("json", data, "a.json").cues == (Cue(0, end, "x", "0"),)


def test_a_token_or_word_not_an_object_is_no_value() -> None:
    tokens = [5, _token(" ok", 0, 500)]  # a malformed token: skipped
    cli = _cli([{"offsets": {"from": 0, "to": 500}, "text": " ok", "tokens": tokens}])
    assert subverter.read("json", cli, "a.json").words == (Timing("0", 0, 500, " ok"),)
    words = ["nope", {"word": "ok", "start": 0, "end": 0.5}]  # a malformed word: skipped
    wx = json.dumps({"segments": [{"start": 0, "end": 0.5, "text": "ok", "words": words}]}).encode()
    assert subverter.read("json", wx, "a.json").words == (Timing("0", 0, 500, "ok"),)


# --- OpenAI API verbose_json: top-level words (with segments, or alone)


def _verbose(
    segments: Sequence[Mapping[str, object]] | None,
    words: Sequence[object],
    text: str = "Hi there.",
) -> bytes:
    doc: dict[str, object] = {
        "task": "transcribe",
        "language": "english",
        "duration": 5.0,
        "text": text,
        "words": words,
    }
    if segments is not None:
        doc["segments"] = segments
    return json.dumps(doc).encode()


def test_verbose_json_with_segments_and_top_level_words_assigns_words_to_segments() -> None:
    segments: list[dict[str, object]] = [
        {**_OPENAI_SEGMENT, "id": 0, "start": 0.0, "end": 2.5, "text": " Hello world."},
        {**_OPENAI_SEGMENT, "id": 1, "start": 2.5, "end": 5.0, "text": " Good night."},
    ]
    words: list[object] = [
        {"word": "Hello", "start": 0.04, "end": 0.8},
        {"word": "world", "start": 0.9, "end": 2.4},
        {"word": "Good", "start": 2.5, "end": 3.1},
        {"word": "night", "start": 3.2, "end": 4.9},
    ]
    found = subverter.read("json", _verbose(segments, words, "Hello world. Good night."), "a.json")
    assert found == Reading(
        "OpenAI API verbose_json",
        markup=Markup.PLAIN,
        has_words=True,
        cues=(Cue(0, 2500, " Hello world.", "0"), Cue(2500, 5000, " Good night.", "1")),
        words=(
            Timing("0", 40, 800, "Hello"),
            Timing("0", 900, 2400, "world"),
            Timing("1", 2500, 3100, "Good"),
            Timing("1", 3200, 4900, "night"),
        ),
        language="english",
    )


@pytest.mark.parametrize(
    ("word", "expected_segment"),
    [
        ({"word": "boundary", "start": 2.5, "end": 2.8}, "1"),
        ({"word": "zero-at-boundary", "start": 2.5, "end": 2.5}, "1"),
        ({"word": "drift-past", "start": 2.4, "end": 2.52}, "0"),
        ({"word": "drift-before", "start": 2.48, "end": 2.7}, "1"),
        ({"word": "before-all", "start": -0.2, "end": -0.1}, "0"),
        ({"word": "after-all", "start": 5.1, "end": 5.3}, "1"),
        ({"word": "start-only", "start": 3.0}, "1"),
        ({"word": "end-only", "end": 3.0}, "1"),
    ],
    ids=[
        "exact boundary",
        "zero-length at boundary",
        "drifts past seg0",
        "drifts before seg1",
        "before first segment",
        "after last segment",
        "start only",
        "end only",
    ],
)
def test_verbose_json_word_assignment_boundaries(
    word: dict[str, object], expected_segment: str
) -> None:
    segments: list[dict[str, object]] = [
        {"start": 0.0, "end": 2.5, "text": "one"},
        {"start": 2.5, "end": 5.0, "text": "two"},
    ]
    found = subverter.read("json", _verbose(segments, [word]), "a.json")
    assert [w.segment for w in found.words] == [expected_segment]


@pytest.mark.parametrize(
    ("word", "expected_segment"),
    [
        ({"word": "near0", "start": 2.02, "end": 2.08}, "0"),
        ({"word": "near1", "start": 2.12, "end": 2.18}, "1"),
        ({"word": "mid", "start": 2.05, "end": 2.15}, "0"),
    ],
    ids=["closer to seg0", "closer to seg1", "equidistant tie to earlier"],
)
def test_verbose_json_word_in_gap_picks_nearest_segment(
    word: dict[str, object], expected_segment: str
) -> None:
    segments: list[dict[str, object]] = [
        {"start": 0.0, "end": 2.0, "text": "one"},
        {"start": 2.2, "end": 4.0, "text": "two"},
    ]
    found = subverter.read("json", _verbose(segments, [word]), "a.json")
    assert [w.segment for w in found.words] == [expected_segment]


def test_verbose_json_untimed_words_inherit_previous_or_first_timed_segment() -> None:
    segments: list[dict[str, object]] = [
        {"start": 0.0, "end": 2.0, "text": "first"},
        {"start": 2.0, "end": 4.0, "text": "second"},
    ]
    words: list[object] = [
        {"word": "lead"},  # before any timed word -> first timed segment ("0")
        {"word": "late", "start": 2.5, "end": 3.0},  # -> "1"
        {"word": "tail"},  # after "late" -> inherits "1"
    ]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert [(w.segment, w.text, w.start, w.end) for w in found.words] == [
        ("0", "lead", None, None),
        ("1", "late", 2500, 3000),
        ("1", "tail", None, None),
    ]


def test_verbose_json_out_of_order_words_and_segments_stay_grouped_by_segment() -> None:
    # Segments out of chronological order, words out of order: words grouped by segment index
    segments: list[dict[str, object]] = [
        {"start": 2.0, "end": 4.0, "text": "later"},
        {"start": 0.0, "end": 2.0, "text": "earlier"},
    ]
    words: list[object] = [
        {"word": "b1", "start": 2.1, "end": 2.5},
        {"word": "a1", "start": 0.2, "end": 0.6},
        {"word": "b2", "start": 2.6, "end": 3.0},
    ]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert [(w.segment, w.text) for w in found.words] == [
        ("0", "b1"),
        ("0", "b2"),
        ("1", "a1"),
    ]


def test_verbose_json_duplicate_segment_starts_consistently_pick_last() -> None:
    # Two pairs of segments sharing a start (matching normalize.cues, which keeps the last):
    # leading untimed, before-first, inside, and gap-closer-to-next all pick the last of each pair
    segments: list[dict[str, object]] = [
        {"start": 0.0, "end": 1.0, "text": "first-a"},
        {"start": 0.0, "end": 2.0, "text": "first-b"},
        {"start": 3.0, "end": 4.0, "text": "second-a"},
        {"start": 3.0, "end": 5.0, "text": "second-b"},
    ]
    words: list[object] = [
        {"word": "untimed"},
        {"word": "early", "start": -0.5, "end": -0.1},
        {"word": "inside", "start": 0.2, "end": 0.8},
        {"word": "gap-to-next", "start": 2.7, "end": 2.9},
    ]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert [(w.segment, w.text) for w in found.words] == [
        ("1", "untimed"),
        ("1", "early"),
        ("1", "inside"),
        ("3", "gap-to-next"),
    ]


def test_verbose_json_skips_invalid_segments_and_non_dict_words() -> None:
    segments: list[dict[str, object]] = [
        {"start": None, "end": 1.0, "text": "untimed"},
        {"start": 2.0, "end": 1.0, "text": "reversed"},
        {"start": 1.5, "end": 1.5, "text": "zero"},
        {"start": -2.0, "end": -1.0, "text": "before-zero"},
        {"start": 1.0, "end": 3.0, "text": "valid"},
        {"start": 1.0, "end": 3.0, "text": "   "},  # blank: must not shadow "valid"
    ]
    words: list[object] = [42, {"word": "ok", "start": 1.5, "end": 1.6}]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert found.words == (Timing("4", 1500, 1600, "ok"),)


def test_verbose_json_clamps_negative_segment_starts_to_zero() -> None:
    # [-0.5, 1.0] clamps to start 0, shadowed by [0.0, 2.0] (matching normalize.cues)
    segments: list[dict[str, object]] = [
        {"start": -0.5, "end": 1.0, "text": "neg-start"},
        {"start": 0.0, "end": 2.0, "text": "at-zero"},
    ]
    words: list[object] = [{"word": "hi", "start": -0.1, "end": 0.3}]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert found.words == (Timing("1", -100, 300, "hi"),)


def test_verbose_json_with_no_valid_timed_segments_or_empty_words_has_no_words() -> None:
    no_valid = _verbose(
        [{"start": 2.0, "end": 1.0, "text": "rev"}],
        [{"word": "x", "start": 1.0, "end": 1.5}],
    )
    found = subverter.read("json", no_valid, "a.json")
    assert (found.source, found.has_words, found.words) == ("OpenAI API verbose_json", False, ())
    empty_words = _verbose([{"start": 0.0, "end": 1.0, "text": "hi"}], [])
    found2 = subverter.read("json", empty_words, "a.json")
    assert (found2.source, found2.has_words, found2.words) == ("OpenAI API verbose_json", False, ())


def test_per_segment_words_take_precedence_over_top_level_words() -> None:
    seg = {**_OPENAI_SEGMENT, "words": _OPENAI_WORDS}
    data = _verbose([seg], [{"word": "ignored", "start": 0.5, "end": 1.0}])
    found = subverter.read("json", data, "a.json")
    assert found.source == "OpenAI whisper JSON"
    assert found.words == (Timing("0", 500, 800, " Hi"), Timing("0", 900, 1250, " there"))


@pytest.mark.parametrize("segments", [None, []], ids=["omitted", "empty list"])
def test_verbose_json_words_only_reads_each_word_as_cue_and_timing(
    segments: list[dict[str, object]] | None,
) -> None:
    words: list[object] = [
        "skip-me",
        {"word": "Hello", "start": 0.1, "end": 0.5},
        {"word": "world", "start": 0.6, "end": 1.2},
    ]
    found = subverter.read("json", _verbose(segments, words), "a.json")
    assert found == Reading(
        "OpenAI API verbose_json",
        markup=Markup.PLAIN,
        has_words=True,
        cues=(Cue(100, 500, "Hello", "0"), Cue(600, 1200, "world", "1")),
        words=(Timing("0", 100, 500, "Hello"), Timing("1", 600, 1200, "world")),
        language="english",
    )


def test_verbose_json_words_only_empty_has_no_cues_or_words() -> None:
    found = subverter.read("json", _verbose(None, [], ""), "a.json")
    assert found == Reading(
        "OpenAI API verbose_json",
        markup=Markup.PLAIN,
        has_words=False,
        cues=(),
        words=(),
        language="english",
    )


@pytest.mark.parametrize(
    ("data", "where"),
    [
        (
            b'{"segments": [{"start": 0, "end": 1, "text": "a"}], "words": [{"word": "\\ud800", "start": 0, "end": 1}]}',
            ".words[0].word",
        ),
        (
            b'{"words": [{"word": "ok", "start": 0, "end": 0.5}, {"word": "\\ud800", "start": 0.5, "end": 1}]}',
            ".words[1].word",
        ),
    ],
    ids=["with segments", "words only"],
)
def test_verbose_json_word_not_utf8_is_refused_at_its_path(data: bytes, where: str) -> None:
    with pytest.raises(subverter.Error, match=f"^{re.escape(f'not UTF-8: a.json ({where})')}$"):
        _ = subverter.read("json", data, "a.json")


def test_verbose_json_nuls_in_top_level_words_noted_by_path_and_order() -> None:
    both = _verbose(
        [{"start": 0, "end": 1, "text": "a\u0000"}],
        [{"word": "b\u0000", "start": 0, "end": 1}],
    )
    found_both = subverter.read("json", both, "a.json")
    assert found_both.notes == (_NUL_NOTE.format(n=2, where=".segments[0].text"),)

    words_only_nul = _verbose(
        [{"start": 0, "end": 1, "text": "a"}],
        [{"word": "b\u0000", "start": 0, "end": 1}],
    )
    found_word = subverter.read("json", words_only_nul, "a.json")
    assert found_word.notes == (_NUL_NOTE.format(n=1, where=".words[0].word"),)

    alone = _verbose(None, [{"word": "c\u0000", "start": 0, "end": 1}])
    found_alone = subverter.read("json", alone, "a.json")
    assert found_alone.cues == (Cue(0, 1000, "c\ufffd", "0"),)
    assert found_alone.words == (Timing("0", 0, 1000, "c\ufffd"),)
    assert found_alone.notes == (_NUL_NOTE.format(n=1, where=".words[0].word"),)


def test_verbose_json_bounded_work_on_large_transcript() -> None:
    # 2,000 segments and 8,000 top-level words (integer seconds: isolates assignment from float
    # parsing): O((M + W) log M), not O(M * W) (16M comparisons)
    segments: list[dict[str, object]] = [
        {"start": i * 4, "end": (i + 1) * 4, "text": f"s{i}"} for i in range(2000)
    ]
    words: list[object] = [{"word": f"w{i}", "start": i, "end": i + 1} for i in range(8000)]
    data = _verbose(segments, words)
    t0 = time.process_time()
    found = subverter.read("json", data, "big.json")
    elapsed = time.process_time() - t0
    assert len(found.words) == 8000
    assert elapsed < 2.0


@given(
    segments=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=100),
            st.integers(min_value=1, max_value=20),
        ),
        min_size=1,
        max_size=10,
    ),
    words=st.lists(
        st.tuples(
            st.one_of(st.none(), st.integers(min_value=-5, max_value=125)),
            st.one_of(st.none(), st.integers(min_value=-5, max_value=125)),
        ),
        min_size=1,
        max_size=25,
    ),
)
@settings(max_examples=100)
def test_verbose_json_words_assigned_contiguously_to_valid_segments(
    segments: list[tuple[int, int]],
    words: list[tuple[int | None, int | None]],
) -> None:
    seg_dicts: list[dict[str, object]] = [
        {"start": s, "end": s + d, "text": f"s{k}"} for k, (s, d) in enumerate(segments)
    ]
    word_dicts: list[object] = [
        {"word": f"w{j}", "start": ws, "end": we} for j, (ws, we) in enumerate(words)
    ]
    found = subverter.read("json", _verbose(seg_dicts, word_dicts), "p.json")
    assert found.source == "OpenAI API verbose_json"
    assert len(found.words) == len(words)
    valid_keys = {str(k) for k in range(len(segments))}
    assert all(w.segment in valid_keys for w in found.words)
    # Contiguous by segment so normalize.words's groupby never splits a segment
    seen_groups = [seg for seg, _ in groupby(found.words, key=lambda w: w.segment)]
    assert len(seen_groups) == len(set(seen_groups))


# --- each rule at its edge: where a bound, an order or a value's type decides


def _entry(start: int, end: int, *tokens: object) -> dict[str, object]:
    return {"text": "x", "offsets": {"from": start, "to": end}, "tokens": tokens}


@pytest.mark.parametrize(
    ("value", "text"),
    [(True, "true"), (False, ""), ([1.5, {"é": 2}], '[1.5,{"é":2}]')],
    ids=["true", "false", "a list"],
)
def test_a_text_no_string_is_its_json(value: object, text: str) -> None:
    data = json.dumps({"segments": [{"start": 0, "end": 1, "text": value}]}).encode()
    assert [c.text for c in subverter.read("json", data, "a.json").cues] == [text]


def test_a_file_not_utf8_reads_its_numbers_and_control_characters_alike() -> None:
    data = (
        b'{"segments": [{"start": 0.0005, "end": 1.5, "text": "a\tb \xc3"},'
        b' {"start": 2, "end": 3, "text": "\xa9"}]}'
    )
    assert subverter.read("json", data, "a.json").cues == (
        Cue(1, 1500, "a\tb é", "0"),
        Cue(2000, 3000, "", "1"),
    )


@pytest.mark.parametrize(
    ("window", "dtws", "times", "note"),
    [
        ((0, 100), (3, 6, 9), ((0, 30), (30, 60), (60, 90)), None),
        ((0, 100), (0, 3, 6), ((0, 1), (1, 2), (2, 3)), "1 of 1"),  # the first of no length
        ((0, 100), (-1, -1, -1), ((0, 1), (1, 2), (2, 3)), None),  # whisper.cpp's -1: none
        ((0, 100), (0, 3, -1), ((0, 1), (1, 2), (2, 3)), None),  # one word of none: none used
        ((0, 60), (3, 5, 7), ((0, 30), (30, 50), (50, 60)), None),  # the last past the end: at it
        ((0, 60), (3, 5, 8), ((0, 1), (1, 2), (2, 3)), "1 of 1"),  # its middle past it
        ((0, 60), (3, 6, 7), ((0, 1), (1, 2), (2, 3)), "1 of 1"),  # the last from the end
        ((0, 100), (3, 6, 6), ((0, 1), (1, 2), (2, 3)), "1 of 1"),  # two at one time: no order
        ((0, 1), (1, 2, 3), ((0, 1), (1, 2), (2, 3)), "1 of 1"),  # a window of 1 ms has a time
    ],
    ids=[
        "in order",
        "at the start",
        "none",
        "one of none",
        "past",
        "too far past",
        "at the end",
        "alike",
        "1 ms",
    ],
)
def test_dtw_times_at_their_bounds(
    window: tuple[int, int],
    dtws: tuple[int, ...],
    times: tuple[tuple[int, int], ...],
    note: str | None,
) -> None:
    tokens = [_token(f" {c}", n, n + 1, dtw) for n, (c, dtw) in enumerate(zip("abc", dtws))]  # noqa: B905 -- three each
    found = subverter.read("json", _cli([_entry(*window, *tokens)]), "a.json")
    assert tuple((w.start, w.end) for w in found.words) == times
    where = "DTW word times were outside their sentence or not in order in {} sentences"
    assert found.notes == (
        () if note is None else (f"{where.format(note)}: used token offsets there",)
    )


def test_dtw_each_sentence_fallen_back_is_counted() -> None:
    early = _token(" a", 0, 1, 98)
    (note,) = subverter.read(
        "json", _cli([_entry(990, 999, early), _entry(999, 1008, early)]), "a.json"
    ).notes
    assert "in 2 of 2 sentences" in note


def test_a_token_of_a_character_alone_ends_its_word() -> None:
    data = _cli(
        [_entry(0, 9, "no token", _token("[_BEG_]", 0, 0), _token(" a", 0, 1), _token("b", 1, 2))]
    )
    assert subverter.read("json", data, "a.json").words == (Timing("0", 0, 2, " ab"),)
    split = _cli([_entry(0, 9, _token(" \udcc3", 0, 1), _token("\udca9", 1, 2))])
    raw = split.replace(b"\\udcc3", b"\xc3").replace(b"\\udca9", b"\xa9")
    assert subverter.read("json", raw, "a.json").words == (Timing("0", 0, 2, " é"),)


@pytest.mark.parametrize(
    ("entries", "n", "where"),
    [
        pytest.param(  # a text before its speaker, its speaker after its tokens
            [{"text": "\0", "speaker": "\0", "tokens": [_token("\0", 0, 1)]}],
            3,
            ".transcription[0].text",
            id="its text",
        ),
        pytest.param(
            [{"text": "a", "speaker": "\0", "tokens": [_token(" a", 0, 1), _token("\0", 0, 1)]}],
            2,
            ".transcription[0].tokens[1].text",
            id="its tokens",
        ),
        pytest.param(
            [{"text": "a", "speaker": "\0"}, {"text": "b", "tokens": [_token("\0", 0, 1)]}],
            2,
            ".transcription[0].speaker",
            id="the entry before's speaker",
        ),
    ],
)
def test_whisper_cli_the_first_nul_named_is_the_files_first(
    entries: list[dict[str, object]], n: int, where: str
) -> None:
    assert subverter.read("json", _cli([*entries]), "a.json").notes == (
        _NUL_NOTE.format(n=n, where=where),
    )


@pytest.mark.parametrize(
    ("doc", "where"),
    [
        (
            {
                "segments": [
                    {"text": "a", "speaker": "\0", "words": [{"word": "a"}, {"word": "\0"}]}
                ]
            },
            ".segments[0].words[1].word",
        ),
        (
            {
                "segments": [
                    {"text": "a", "speaker": "\0"},
                    {"text": "b", "words": [{"word": "\0"}]},
                ]
            },
            ".segments[0].speaker",
        ),
        (
            {
                "segments": [{"start": 0, "end": 1, "text": "a"}, {"text": "b", "speaker": "\0"}],
                "words": [{"word": "\0"}],
            },
            ".segments[1].speaker",  # the top-level words stand after them
        ),
    ],
    ids=["its words", "the segment before's speaker", "a speaker before the top-level words"],
)
def test_segments_the_first_nul_named_is_the_files_first(
    doc: dict[str, object], where: str
) -> None:
    assert subverter.read("json", json.dumps(doc).encode(), "a.json").notes == (
        _NUL_NOTE.format(n=2, where=where),
    )


def _placed(segments: Sequence[tuple[int, int]], word: Mapping[str, object]) -> str:
    """The segment a top-level word goes to: the ``segments``' times and the word's in ms."""
    doc = {
        "segments": [{"start": a / 1000, "end": z / 1000, "text": "x"} for a, z in segments],
        "words": [{"word": "w"} | {k: cast("int", v) / 1000 for k, v in word.items()}],
    }
    (found,) = subverter.read("json", json.dumps(doc).encode(), "a.json").words
    return found.segment


@pytest.mark.parametrize(
    ("segments", "word", "segment"),
    [
        (((0, 10), (100, 110), (200, 210)), {"start": 40, "end": 40}, "0"),  # the nearer, before
        (((0, 10), (100, 110), (200, 210)), {"start": 160, "end": 160}, "2"),  # and after
        (((0, 10), (100, 110), (200, 210)), {"start": 60, "end": 60}, "1"),
        (((0, 100), (100, 200)), {"start": 90}, "0"),  # one time alone is its place
        (((0, 100), (100, 200)), {"end": 90}, "0"),
        (((0, 1), (1, 2)), {"start": 0, "end": 1}, "0"),  # segments of 1 ms, each its own
    ],
)
def test_a_top_level_word_goes_to_the_segment_of_its_midpoint_or_the_nearest(
    segments: tuple[tuple[int, int], ...], word: dict[str, int], segment: str
) -> None:
    assert _placed(segments, word) == segment


def test_top_level_words_no_segment_of_a_time_takes_are_noted() -> None:
    doc = {"segments": [{"text": "a b"}], "words": [{"word": "a", "start": 0, "end": 1}, 7]}
    found = subverter.read("json", json.dumps(doc).encode(), "a.json")
    assert (found.words, found.has_words) == ((), False)
    assert found.notes == ("1 words left out: no segment has a time to place them by",)


def test_a_number_of_more_digits_than_python_reads_is_no_broken_json() -> None:
    long = "9" * 5000  # CPython's int() refuses 4301
    doc = f'{{"segments":[{{"id":{long},"start":0,"end":1,"text":"a"}},{{"end":-{long},"text":"b"}}]}}'
    found = subverter.read("json", doc.encode(), "a.json")
    assert found.cues == (Cue(0, 1000, "a", "0"), Cue(None, None, "b", "1"))


@pytest.mark.parametrize("language", ["zh", "yue", "ja", "th", "lo", "km", "my"])
def test_a_language_of_no_spaces_has_a_word_a_token(language: str) -> None:
    # whisper.cpp splits a word at a space (`should_split_on_word`): these write none
    doc = {
        "result": {"language": language},
        "transcription": [_entry(0, 9, _token("a", 0, 1), _token("b", 1, 2))],
    }
    found = subverter.read("json", json.dumps(doc).encode(), "a.json")
    assert [word.text for word in found.words] == ["a", "b"]


@pytest.mark.parametrize("tokens", [{}, {"tokens": []}])
def test_whisper_clis_json_names_its_language_and_model(tokens: dict[str, list[object]]) -> None:
    doc = {
        "model": {"type": "tiny"},
        "result": {"language": "en"},
        "transcription": [{"offsets": {"from": 0, "to": 9}, "text": "a", **tokens}],
    }
    read = subverter.read("json", json.dumps(doc).encode(), "a.json")
    assert (read.has_words, read.language, read.model) == (tokens != {}, "en", "tiny")
