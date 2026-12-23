# subverter

Subtitles and transcripts read into one model, and written from it. Read: SubRip, WebVTT, ASS and
SSA, LRC, CSV and TSV, and whisper-cli's, OpenAI whisper's, OpenAI API's (`verbose_json`),
WhisperX's and ffmpeg's whisper filter's JSON. Written: SubRip, WebVTT, ASS, LRC, CSV, TSV, plain
text, and whisper-cli's and WhisperX's JSON.

A file read becomes what it holds: its cues, the word timings where the format
keeps them, notes on what of its cues it read otherwise than written or dropped, and a refusal --
with its reason -- for what cannot be read. Its texts keep their markup, and
`Reading.markup` says whose: `Markup.SUBRIP`, `WEBVTT`, `ASS` or `LRC`, or `PLAIN` (CSV, TSV and
JSON). What stands beside its cues is held too: a title, a header (`STYLE` and `REGION` blocks, an
ASS's styles, an LRC's ID tags), comments, a language, a model; and a cue's speaker, settings,
identifier and ASS event.

| Format  | Read as                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| SubRip  | cues -- UTF-8, or UTF-16 by its BOM (ffmpeg's); lines ending at an LF, a CRLF or a CR, the CRs before an LF part of its end (ffmpeg's); a cue's text on past an empty line to the next timing line, noted, as ffmpeg reads it, and past a line of spaces, noted, as MPC-HC reads it; a cue's lines joined by a line break; a time hours, minutes and seconds, its fraction optional (VLC's, noted), one not of three digits a count of ms, as ffmpeg and VLC read it, and a number alone right before a timing line the next cue's index, as ffmpeg reads it, each noted; `Markup.SUBRIP`: its texts are ASS's, `drawn` reading them as ffmpeg's decoder and libass do (its tags as that decoder reads them, `<br>` a break; `{...}` blocks hidden; `\N`, `\n`, `\h`, `\{`, `\}`); OpenAI whisper's and WhisperX's highlighted cues read back into words, a speaker its sentence's `lead`, a word no cue underlines one of no time -- with `read(..., as_cues=True)`, cues as they stand, a WebVTT's too |
| WebVTT  | cues -- lines ending at each CRLF, CR or LF (W3C), a cue's joined by a line break; a cue ending at an empty line alone (W3C), a block of text after it in no cue dropped, noted; a file not opening with `WEBVTT` refused; each timing line the W3C's, else its block dropped, noted; `Markup.WEBVTT`: its texts hold HTML character references, each run between tags `decoded`; its tags `untagged(..., webvtt=True)`, one no `>` closes running to the text's end (W3C; `unclosed`); its timestamps, `<00:01.500>`, its words' times                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ASS/SSA | cues -- each `Dialogue:` as libass reads it: its section, its `Format:`'s order, its times in hundredths; a `Comment:` a comment; any other line the header; a time's fraction after a comma read as after a point, noted; a line of no text or outside `[Events]` dropped, noted; a file of no styles and no `ScriptType` refused, as libass takes it for no script; its karaoke (`\k` and its kin), its words' times, a syllable a word                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| LRC     | a line's times, its text -- UTF-8, or UTF-16 by its BOM, and lines ending, as SubRip's; a line a stamp -- after blanks, with a minus (before 0) or seconds past 60, noted; lines sharing a stamp one cue, their texts joined by a line break, noted; any other line but a tag or an empty one dropped, noted; every time moved by `[offset:]` (ms, `+` sooner), noted; `Markup.LRC`: its texts as written, Enhanced LRC's word stamps, `<mm:ss.xx>`, moved with their line, its words' times, which `unstamped` takes off, as Navidrome and Jellyfin read them                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| CSV/TSV | start, end, text (milliseconds), columns by header, as whisper-cli, OpenAI whisper and WhisperX write them, a CSV's `speaker` before the text as whisper-cli's SubRip writes it (`(speaker 0)`) -- UTF-8, or UTF-16 by its BOM, as SubRip's; a TSV text broken by a line break, as OpenAI whisper and WhisperX write one, read back into its record, each run of line breaks one, noted                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| JSON    | whisper-cli's, OpenAI whisper's, OpenAI API's (`verbose_json`) and WhisperX's: chunks and word timings (top-level `.words` assigned to `.segments` by midpoint, or each word its own cue and timing when `.segments` is absent or empty), a `speaker` before the text as its writer's SubRip writes it (`(speaker 0)`, `[SPEAKER_00]: `); ffmpeg's `whisper` filter's, one object a line, read by its form, each text as written                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |

## Installing

```sh
pip install subverter
```

Python 3.13 or later; the standard library alone.

## Using it

```pycon
>>> import subverter
>>> reading = subverter.read(
...     "srt", b"1\n00:00:01,000 --> 00:00:02,500\nHello <i>there</i>\n", "talk.srt"
... )
>>> cue = reading.cues[0]
>>> cue.start, cue.end, cue.text
(1000, 2500, 'Hello <i>there</i>')
>>> reading.markup is subverter.Markup.SUBRIP
True
>>> subverter.untagged(cue.text)
'Hello there'
>>> subverter.read("json", b"[1, 2]", "talk.json")
Traceback (most recent call last):
  ...
subverter.Error: not a whisper-cli (.transcription), OpenAI API (.words), OpenAI whisper or WhisperX (.segments) JSON transcript: talk.json
```

## Writing

`write(format, reading)` gives a file's text, and a note for each thing the format does not hold:

```pycon
>>> import subverter
>>> reading = subverter.read(
...     "srt", b"1\n00:00:01,000 --> 00:00:02,500\nHello <i>there</i>\n", "talk.srt"
... )
>>> print(subverter.write("vtt", reading).text)
WEBVTT
<BLANKLINE>
00:00:01.000 --> 00:00:02.500
Hello <i>there</i>
<BLANKLINE>
>>> print(*subverter.write("csv", reading), sep="\n")
start,end,text
1000,2500,"Hello there"
<BLANKLINE>
("1 texts' bold, colours, fonts or the like left out, CSV holding none: the first, Hello there",)
```

| Format      | Written as                                                                                                                                                                              |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `srt`       | SubRip: `<b>`, `<i>`, `<u>`, `<s>`, `<font>`, a place `{\an8}`; a speaker before their words                                                                                            |
| `vtt`       | WebVTT: a look past `<b>`, `<i>` and `<u>` a class, ruled in a `STYLE` block; `<v Bob>`, `NOTE`s, a title                                                                               |
| `ass`       | ASS: one style, ffmpeg's own at 1080 lines, each look tags; a speaker its `Name`; an SSA's styles made ASS's                                                                            |
| `lrc`       | LRC: a line a start, to the hundredth, an empty one where a cue ends before the next or is the last; cues of one start joined by a space; a speaker before their words, a title `[ti:]` |
| `csv`       | whisper-cli's `start,end,text`, milliseconds, and `speaker` where a cue has one                                                                                                         |
| `tsv`       | OpenAI whisper's and WhisperX's, a line break a space                                                                                                                                   |
| `txt`       | a line a cue                                                                                                                                                                            |
| `json`      | whisper-cli's `-oj`                                                                                                                                                                     |
| `json-full` | whisper-cli's `-ojf`, its tokens the words; refused where no word is timed                                                                                                              |
| `whisperx`  | WhisperX's, words where they are timed                                                                                                                                                  |

By default each cue is a chunk, a sentence or so. `by="word"` times each word too, and is refused
where the reading times none; `by="chunk"` times none:

```pycon
>>> import subverter
>>> reading = subverter.read(
...     "vtt",
...     b"WEBVTT\n\n00:01.000 --> 00:02.500\nHello<00:01.400> <00:01.600>there\n",
...     "talk.vtt",
... )
>>> [(word.start, word.end, word.text) for word in reading.words]
[(1000, 1400, 'Hello'), (1600, 2500, 'there')]
>>> print(subverter.write("lrc", reading, by="word").text)
[00:01.00]<00:01.00>Hello<00:01.40> <00:01.60>there
[00:02.50]
<BLANKLINE>
```

| Format       | By word                                                                                                                                         |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `srt`        | OpenAI whisper's and WhisperX's highlighted cues: a cue a word, underlined in its sentence, and the sentence alone between words; no other look |
| `vtt`        | a timestamp before each word but one its cue starts with, and one where a word ends before the next                                             |
| `ass`        | `\k`, a gap one of its own; the words to come grey                                                                                              |
| `lrc`        | Enhanced LRC: a stamp before each word, and one where a word ends before the next                                                               |
| `csv`, `tsv` | a row a word, none saying its cue                                                                                                               |
| `json`       | `json-full`'s                                                                                                                                   |
| `txt`        | refused: it holds no time                                                                                                                       |

The text stays the same: a word without a time of its own goes with the word before it (before the
first, it has the cue's start), and a time the format cannot say is left out, noted. Without `by`,
a text into its own format keeps its words' marks -- but highlighted cues, read as one a sentence,
are written so -- and `whisperx` its words.

Into its own format a text, its settings and its header are kept as written; into another they are
as its players draw them: bold, italic, underline, strike, colour, font and size, one of nine places
(a WebVTT's `line:` 0%, 50%, 0 or -1; another, noted, the third it falls in).
Characters a player would take for markup are escaped, or broken by a word joiner (U+2060), which
draws nothing. Every timed cue is written, overlaps and cues of no length too, but one ending
before it begins (plain text, which says no time, keeps it) and one of no text into SubRip or LRC,
left out and noted. LRC ends a line at the next start at the latest: an end it
cannot say is noted. Of a JSON the model holds the texts, the times, the words, the speakers, the language and the model: the rest -- a
token's probability, a word's score -- is not read, and left out of a JSON written, never made up.

Times are milliseconds. A text that cannot be read is refused: `subverter.Error`, its message the
reason. Texts are UTF-8 (a file's but a WebVTT's may be UTF-16, by its BOM): a
character whisper-cli splits between tokens or, with `-ml`, cues is joined into the text it starts
in; what else is not UTF-8 is refused by its line (`not UTF-8: talk.srt (line 3)`), a JSON's text by
its path; what of a JSON is not read is not looked at. A NUL reads as U+FFFD, as the W3C reads one, noted. A note quotes a text on one line, each
character visible (a control character as Python writes it, `\x1b`), 60 characters at most.

The names in `subverter.__all__` are the API. ffman also uses the modules `subverter.markup`,
`script` and `readers` (each its `__all__`): these may change in any minor release.

## Licence

Part of [ffsuite](https://github.com/veralvx/ffsuite), beside ffman: its own package.
Licensed under either of
[MIT](https://github.com/veralvx/ffsuite/blob/main/packages/subverter/LICENSE-MIT)
or [Apache-2.0](https://github.com/veralvx/ffsuite/blob/main/packages/subverter/LICENSE-APACHE),
at your option.
