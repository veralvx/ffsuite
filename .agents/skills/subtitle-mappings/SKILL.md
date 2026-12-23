---
name: subtitle-mappings
description: Element-by-element mappings between SubRip (.srt), WebVTT (.vtt), ASS/SSA (.ass, .ssa), LRC (.lrc), CSV, TSV, whisper JSON (whisper-cli, OpenAI whisper, OpenAI API verbose_json, WhisperX, ffmpeg whisper filter) and plain text - every direction, what crosses and what is lost (times, centisecond rounding, ends, escapes, line breaks, inline styles, colours, positions, speakers, identifiers, comments, titles, word timings); what FFmpeg n9.0.2's conversions through ASS keep and break; how libass and Chromium draw karaoke, timestamps, styles and positions; and what ffman and subverter read back. Use whenever converting subtitles or transcripts between formats, explaining markup, escapes, positions, speakers or word timings lost or shifted by ffmpeg or a player, choosing a target for word-level subtitles, or working on subverter or ffman's subtitle converters. Each format's own syntax is its own skill's.
---

# SubRip, WebVTT, ASS, LRC, tables, whisper JSON, plain text: the mappings

How each subtitle and transcript format's elements map to the others', every direction, what FFmpeg
n9.0.2's conversions keep and lose, and what ffman and subverter read back. The formats themselves
are their skills' -- [subrip](../subrip/SKILL.md), [webvtt](../webvtt/SKILL.md),
[ass](../ass/SKILL.md), [lrc](../lrc/SKILL.md),
[whisper-transcripts](../whisper-transcripts/SKILL.md): read by one, map by this one, write by the
other. Everything here is read in the readers' and writers' sources or measured at ffsuite's pins
(FFmpeg n9.0.2, libass 0.17.1, 0.17.4 and 0.17.5, Chromium 141.0.7390.37, openai-whisper v20250625,
WhisperX v3.8.5, whisper.cpp v1.8.4).

The full measured tables live in three references:

- [references/mappings.md](references/mappings.md) -- element-by-element mappings across all eight
  formats (times, ends, escapes, breaks, styles, colours, positions, speakers, headers).
- [references/ffmpeg.md](references/ffmpeg.md) -- every conversion direction among SubRip, WebVTT,
  ASS and LRC through `ffmpeg -i in.X out.Y`, and round-trips back.
- [references/words.md](references/words.md) -- every by-word form, what ffman reads back, how
  libass draws `\k`/`\kf`/`\ko` and Chromium draws WebVTT timestamps, and by-word target choices.

`scripts/ffmpeg.py`, `scripts/mappings.py` and `scripts/words.py` re-measure those tables;
`scripts/check_skill.py FFMPEG PYTHON` checks this file's frontmatter, examples and centisecond
rounding rule against `ffmpeg` and `subverter`/`ffman`, failing on any difference.

## What each format holds

A direction loses whatever the target's column lacks of the source's, plus what its converter drops.

| Element                 | SubRip                   | WebVTT                                       | ASS (SSA)                           | LRC                                                | CSV / TSV                | whisper JSON                                        | Plain text |
| ----------------------- | ------------------------ | -------------------------------------------- | ----------------------------------- | -------------------------------------------------- | ------------------------ | --------------------------------------------------- | ---------- |
| Times                   | start, end; ms           | start, end; ms                               | start, end; cs                      | start; cs                                          | start, end; ms           | whisper-cli ms (x10); OpenAI, WhisperX seconds      | none       |
| Line breaks             | lines                    | lines                                        | `\N`                                | none (ffmpeg repeats the start; subverter a space) | CSV quoted; TSV broken   | `\n`                                                | none       |
| Bold, italic, underline | `b i u`, and `s`         | `b i u`; strike by `STYLE`                   | `\b \i \u \s`                       | none                                               | none                     | none                                                | none       |
| Colour, font, size      | `<font color face size>` | `STYLE` classes                              | styles, `\c \fn \fs`                | none                                               | none                     | none                                                | none       |
| Position                | `{\an1-9}`               | `line`, `position`, `align`, `size`, regions | alignment, margins, `\pos`, `\move` | none                                               | none                     | none                                                | none       |
| Speakers                | text prefix              | `<v name>`                                   | `Name`                              | none                                               | CSV `-di` column; TSV no | `speaker` (whisper-cli `-di`, WhisperX `--diarize`) | none       |
| Word times              | a cue a word (`<u>`)     | timestamps; a cue a word                     | `\k` (`\kf`, `\ko`)                 | Enhanced LRC `<mm:ss.xx>`                          | a row a word             | `-ojf` tokens; per-segment or top-level `words`     | none       |
| Identifiers, comments   | index                    | identifiers, `NOTE`                          | `Comment:` events                   | none                                               | none                     | none                                                | none       |
| Title, header           | none                     | `WEBVTT` title text                          | `Title`, `[Script Info]`            | `[ti:]` and ID tags                                | header row               | `result.language`, model, `duration`                | none       |

## What ffmpeg's conversions keep and lose

ffmpeg converts SubRip, WebVTT, ASS and LRC alone -- JSON, CSV, TSV and plain text have no subtitle
demuxer or muxer in ffmpeg (except a `.txt` whose first line opens `[`, which `lrc_probe` misreads
as LRC with 0 cues).

- **Everything crosses through ASS**: `ffmpeg -i in.X out.Y` decodes `in.X` into ASS events
  (`subrip`, `webvtt`, `ass`, or `text` for LRC) and encodes again (`lrcenc` uses the `subrip`
  encoder). Even converting a format into itself transcodes unless `-c copy` is given: SubRip trims
  leading/trailing spaces and turns `X1..Y2` boxes into `{\an5}`; WebVTT drops identifiers and
  settings.
- **Unescaped text into WebVTT**: ffmpeg's WebVTT encoder escapes neither `&` nor `<`. Converting
  SubRip or ASS `A & B < C > D` to WebVTT writes `A & B < C > D` verbatim -- invalid WebVTT, read
  back as `A & B  D` (with `< C >` eaten as a tag).
- **Separate start/duration rounding into ASS**: ffmpeg rounds an event's start and duration
  independently to centiseconds and adds them for the end. Adjacent cues `1.006 -> 2.004` and
  `2.004 -> 3.000` become `1.01 -> 2.01` and `2.00 -> 3.00`, creating a 10 ms overlap.
- **10-hour ASS cap**: `assenc.c` clamps times at `9:59:59.99`, collapsing any event at or past 10 h
  to zero length (`9:59:59.99 -> 9:59:59.99`), which its demuxer then reads as no event.
- **Markup and metadata lost**:
  - From **SubRip** to WebVTT: `<s>`, `<font color/face/size>`, `{\an8}` and coordinates dropped.
  - From **WebVTT** to any (including WebVTT): identifiers, `NOTE`, `STYLE`, classes (`<c.red>`),
    `<v Bob>`, settings (`line`, `align`, `position`), and inline timestamps dropped -- but into
    ASS, where ffmpeg 9 makes each timestamp a `\kf` (8.1 dropped them).
  - From **ASS** to SubRip/WebVTT: `\pos`, `\move`, `Name`, `Title`, `Comment:`, karaoke (`\k`)
    dropped; into WebVTT, `\s`, `\c`, `\fn`, `\fs`, `{\an8}` dropped too.
  - Into **LRC**: all end times are lost, multi-line cues become repeated start lines, and SubRip
    tags (`<b>`, `{\an8}`) are written as literal text (then escaped on reading back).

## Times, ends, escapes and whitespace

- **Exact ms to ASS centiseconds**: round each timestamp independently half up (`(ms + 5) // 10`),
  never start and duration separately. Independent monotonic rounding preserves order: if
  `end1 <= start2`, then `to_cs(end1) <= to_cs(start2)`.

  ```python
  def to_cs(ms: int) -> int:
      """Whole milliseconds to centiseconds, rounded half up (never negative)."""
      return max((ms + 5) // 10, 0)
  ```

- **Ends and empty cues**: LRC has no end time -- each line ends at the next start (ffmpeg ends the
  last line at its own start; ffman's `subverter` extends it 3 s). An empty timed line `[mm:ss.xx]`
  at a cue's end marks a gap's start; `subverter.write` puts one there and after the last cue.
  Reversed cues (`end < start`) are dropped by ffman (noted); zero-length cues (`end == start`) are kept by ffmpeg
  (from ASS, neither is an event since ffmpeg 9) and dropped by ffman's `normalize.cues`.
- **Escaping by target**:
  - **WebVTT**: escape `&` as `&amp;` and `<` as `&lt;` (and `-->` never in cue text); decode HTML
    character references when leaving WebVTT (`subverter.decoded`).
  - **ASS**: escape `{` and `}` as `\{` and `\}`; break `\N`, `\n`, `\h` by inserting U+2060 (word
    joiner) after `\`, as ffmpeg's `libavcodec/ass.c` and ffman's `paint.literal` do.
  - **LRC**: no escape; the same joiner after a `[` or `<` that opens a time, a tag Navidrome reads
    or HTML, after an `&` that opens a reference, and before a text's first `[` (the `lrc` record).
  - **NUL and U+FFFE**: `subverter` reads U+0000 as U+FFFD (noted); `ffman` also replaces U+FFFE
    with U+FFFD (noted) in kept cues, words, and passed-through ASS/SSA copies because ffmpeg's
    `utf8_check` rejects `0xFFFE` and drops the cue or fails the job.
- **Line breaks and spaces**: `subverter` preserves cue line breaks; `ffman` joins them with a space
  except between two CJK characters (East Asian Width F/H/W, not Hangul or emoji) or beside a
  zero-width space, where it joins with nothing. Both libass and Chromium draw inner space runs;
  libass strips leading/trailing spaces while Chromium (`white-space: pre-wrap`) shifts centred cues
  by them.

## Styling, position, speakers and headers

- **Inline styles and colours**: `b`, `i`, `u` cross freely among SubRip, WebVTT and ASS. For
  strike-through, colours, fonts and sizes into WebVTT, write explicit `STYLE` rules
  (`::cue(.c00ff80) { color: #00ff80 }`) -- **Chromium draws none of WebVTT's default colour classes**
  (`<c.red>`, `<c.lime>`, ...), rendering all eight white despite the W3C spec.
- **Position (`\an1-9` <-> WebVTT)**: measured on libass and Chromium (1280x720):
  - Vertical: `\an7/8/9` <-> `line:0`; `\an4/5/6` <-> `line:50%`; `\an1/2/3` <-> default (`line:-1`).
  - Horizontal: `\an1/4/7` <-> `align:left`; `\an2/5/8` <-> default (centre); `\an3/6/9` <->
    `align:right`.
  - `\pos` and `\move` exist in ASS alone (dropped elsewhere).
- **Speakers**: WebVTT `<v Name>`, ASS `Name`, whisper-cli `-di` CSV/JSON `speaker`, WhisperX JSON
  `speaker`. `subverter` renders whisper-cli speakers as `(speaker 0)` and WhisperX speakers as
  `[SPEAKER_00]: ` (`Cue.lead`), matching their own SubRip writers; `ffman`'s `chunk-word` draws the
  lead before the sentence's words without highlighting it.
- **Headers and offsets**: LRC `[offset:+500]` moves every line 500 ms sooner (`+` sooner) in
  `subverter` (noted), whereas FFmpeg n9.0.2 moves only the lines after the tag and reads the value
  in microseconds (0.5 ms sooner). WebVTT `NOTE`, ASS `Comment:`, WebVTT titles, ASS `Title` and LRC
  `[ti:]` are all dropped by ffmpeg conversions.

## Word timings across formats

| Form                                                | Holds                                  | Sentence boundary                | ffman / subverter reads back?                                                                                         |
| --------------------------------------------------- | -------------------------------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| whisper-cli `-ojf` (tokens)                         | start, end (ms x10); `-dtw` start      | `transcription[]` entry          | yes (DTW where ordered inside sentence)                                                                               |
| OpenAI whisper / WhisperX JSON (`segments[].words`) | start, end (seconds)                   | `segments[]` entry               | yes (unaligned words placed between neighbours)                                                                       |
| OpenAI API `verbose_json` (top-level `words`)       | start, end (seconds)                   | `.segments` by midpoint, or none | yes (into `.segments`, or word cues alone)                                                                            |
| SubRip / WebVTT `--highlight_words` (`<u>`)         | cue per word + gap cues                | run of same-text cues            | yes (unaligned words & WhisperX speaker kept)                                                                         |
| WebVTT timestamps (`<00:01.500>`)                   | start (ms); an end by one before a gap | cue                              | yes (Chromium greys `:future`)                                                                                        |
| ASS karaoke (`\k`, `\kf`, `\ko`)                    | durations (cs) from event start        | event                            | yes (subverter; ffman burns the ASS as it is)                                                                         |
| Enhanced LRC (`<mm:ss.xx>`)                         | start (cs); an end by one before a gap | line                             | yes (the stamps taken off the text)                                                                                   |
| One cue / row / line per word                       | cue's own start, end (LRC: start)      | none                             | cues alone (`word`/`word-highlight` work; `chunk-word` refuses: no word timings, or word-level when `has_words=True`) |

- **Words from none**: never fabricate word timings from chunk durations. `ffman` only places
  untimed words inside a sentence that has at least one timed anchor; a bare sentence shows without
  highlighting (noted).
- **Player quirks**: libass truncates fractional `\k` centiseconds to whole milliseconds (`\k12.59`
  -> 125 ms). Chromium matches `:past`/`:future` only on elements (`<c>word</c>`, never bare text),
  treats the currently spoken word as `:past` (its own FIXME; W3C says neither), and greys `:future`
  by default when no CSS is given.

## Examples

### 1. SubRip through ffmpeg into WebVTT and ASS

Given `in.srt`:

```srt
1
00:00:01,006 --> 00:00:02,004
A & B < C > D

2
00:00:02,004 --> 00:00:03,000
second
```

- `ffmpeg -i in.srt out.vtt` writes `A & B < C > D` unescaped; reading `out.vtt` back through
  ffmpeg or a browser drops `< C >`, leaving `A & B  D`.
- `ffmpeg -i in.srt out.ass` rounds start and duration separately: cue 1 becomes
  `0:00:01.01,0:00:02.01` and cue 2 `0:00:02.00,0:00:03.00` -- a 10 ms overlap where the source had
  none. Independent half-up rounding (`to_cs`) gives `0:00:01.01,0:00:02.00` and
  `0:00:02.00,0:00:03.00`.

### 2. Word timings: OpenAI API `verbose_json` vs `--highlight_words` SubRip

```json
{
  "task": "transcribe",
  "language": "english",
  "duration": 2.0,
  "text": "one two three",
  "segments": [{"id": 0, "start": 1.0, "end": 2.0, "text": " one two three"}],
  "words": [
    {"word": "one", "start": 1.0, "end": 1.5},
    {"word": "two", "start": 1.5, "end": 1.8},
    {"word": "three", "start": 1.8, "end": 2.0}
  ]
}
```

Both this `verbose_json` and the equivalent `--highlight_words` SubRip (`<u>one</u> two three`
1.0-1.5, `one <u>two</u> three` 1.5-1.8, `one two <u>three</u>` 1.8-2.0) ingest in `ffman` to the
same chunk `(1000, 2000, "one two three")` and the same three word timings `(1000, 1500, "one")`,
`(1500, 1800, "two")`, `(1800, 2000, "three")`.

## Sources

FFmpeg n9.0.2 (`libavformat/{srt,webvtt,ass,lrc}{dec,enc}.c`,
`libavcodec/{srt,webvtt,ass,text}{dec,enc}.c`, `libavcodec/decode.c`, `libavcodec/ass.c`); libass
0.17.1 and 0.17.4 (`ass_parse.c`, `ass_render.c`); Chromium 141.0.7390.37 (`vtt_cue.cc`,
`mediaControls.css`); W3C WebVTT; openai-whisper v20250625 (`utils.py`, `timing.py`); WhisperX
v3.8.5 (`utils.py`, `alignment.py`); whisper.cpp v1.8.4 (`cli.cpp`); OpenAI Audio Transcriptions
API (`TranscriptionVerbose`, `TranscriptionSegment`, `TranscriptionWord`); subverter (`readers/`)
and ffman (`subs/ingest.py`, `subs/normalize.py`, `subs/ass.py`). Measurements:
`scripts/ffmpeg.py`, `scripts/mappings.py`, `scripts/words.py`, `scripts/check_skill.py`.
