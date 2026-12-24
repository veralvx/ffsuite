# SubRip, WebVTT, ASS, LRC, CSV, TSV, whisper JSON and plain text: the mappings

Every direction among ffman's subtitle formats, element by element: how each format holds it,
what ffmpeg makes of it (FFmpeg n9.0.2; it converts SubRip, WebVTT, ASS and LRC alone), what
ffman reads of it (subverter's readers, then `ffman.subs.ingest`), and what subverter's converters
write (`subverter.write`). Sources: the format
records (`subrip`, `webvtt`, `ass`, `lrc`, `whisper-transcripts`), [`ffmpeg.md`](ffmpeg.md)
(every direction ffmpeg converts), [`words.md`](words.md) (word times); where they left a mapping
open, `../scripts/mappings.py` measured it (its output is the rows marked *measured*): ffmpeg's
conversions, ffman's readings, and libass 0.17.5 (through ffmpeg's `ass` filter) and Chromium
141.0.7390.37 (a `<track>`) drawing on 1280x720.

## Every direction: what each format holds

A direction loses what its target's column lacks of its source's, and what its converter drops
besides (the sections below).

| Element                 | SubRip                   | WebVTT                                       | ASS (SSA)                             | LRC                          | CSV                      | TSV      | whisper JSON                                               | Plain text |
| ----------------------- | ------------------------ | -------------------------------------------- | ------------------------------------- | ---------------------------- | ------------------------ | -------- | ---------------------------------------------------------- | ---------- |
| Times                   | start, end; ms           | start, end; ms                               | start, end; cs                        | start; cs                    | start, end; ms           | the same | whisper-cli ms (multiples of 10); WhisperX, OpenAI seconds | none       |
| Line breaks             | lines                    | lines                                        | `\N`                                  | none (a line each, repeated) | inside quotes            | none     | `\n`                                                       | none       |
| Bold, italic, underline | `b i u`, and `s`         | `b i u`; strike by `STYLE`                   | `\b \i \u \s`                         | none                         | none                     | none     | none                                                       | none       |
| Colour, font, size      | `<font color face size>` | by `STYLE` classes                           | styles, `\c \fn \fs`...               | none                         | none                     | none     | none                                                       | none       |
| Position                | `{\an1-9}`               | `line`, `position`, `align`, `size`, regions | alignment, margins, `\pos`, `\move`   | none                         | none                     | none     | none                                                       | none       |
| Speakers                | none (a text prefix)     | `<v name>`                                   | `Name`                                | none                         | whisper-cli `-di` column | none     | `speaker` (whisper-cli `-di`, WhisperX `--diarize`)        | none       |
| Word times              | a cue a word (`<u>`)     | timestamps; a cue a word                     | `\k` and kin                          | Enhanced LRC's tags          | a row a word             | the same | tokens, words                                              | none       |
| Identifiers, comments   | the index                | identifiers, `NOTE`                          | `Comment:` events                     | none                         | none                     | none     | none                                                       | none       |
| Title, header           | none                     | the `WEBVTT` line's text                     | `Title` and every `[Script Info]` key | `[ti:]` and the ID tags      | the header row           | the same | `result.language`, the model                               | none       |

## Times

| From -> to                        | ffmpeg                                                                                                                                          | ffman reads                                                                                    | subverter writes                                                                                                 |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| ms -> ASS's cs                    | start and duration rounded apart: *measured*, `1.006 -> 2.004` and `2.004 -> 3.000` became `1.01 -> 2.01` and `2.00 -> 3.00` -- an overlap made | the source's ms exact (*measured*)                                                             | each time rounded alone, half up, as ffman rounds a time: never an overlap a source lacks (rounding keeps order) |
| ms -> LRC                         | starts, `[mm:ss.xx]`; 1.995 s written `[00:01.100]` (the `lrc` record)                                                                          | --                                                                                             | each start and end rounded alone, half up; an LRC's own to the ms                                                |
| LRC -> any                        | each line to the next start; the last of no length                                                                                              | each line to the next start, the last 3 s on                                                   | --                                                                                                               |
| LRC, a line of several stamps     | a line each, *measured*: `[00:01.00][00:04.00]chorus` at 1 s and 4 s; a blank between two drops the second (`read_ts` scans from the blank)     | a line each, blanks between too (*measured*; before 6.8.1, its first alone, the rest its text) | --                                                                                                               |
| whisper-cli's (10 ms), WhisperX's | --                                                                                                                                              | ms, half up (`fields.ms`)                                                                      | --                                                                                                               |
| 10 h and later into ASS           | written `9:59:59.99`, no length: no event read back (the `ass` record)                                                                          | --                                                                                             | written as is: libass reads hours past 9 (the `ass` record); Aegisub caps at `9:59:59.99`                        |

## Ends, overlaps, empty and reversed cues

| Element            | Formats                                                                                                                                  | ffmpeg                                                                                                                   | ffman reads                                                                       | subverter writes                                                                                                                                                                                                                                                               |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| An end             | all but LRC and plain text                                                                                                               | into LRC lost; *measured*: LRC's empty last line `[00:03.00]` a cue of no length and no text into SubRip, WebVTT and ASS | kept by subverter; LRC's ends the next start                                      | into LRC, an empty timed line at a cue's end when the next starts later, and at the last's -- ffmpeg, Navidrome, Jellyfin and ffman each read it as an end; an end the next start comes before, of cues of one start each but the latest, or a cue's of no length, lost, noted |
| Overlapping cues   | SubRip, WebVTT, ASS, the tables, JSON                                                                                                    | kept (`ffmpeg.md`)                                                                                                       | subverter keeps them; ffman's burn cuts each at the next start (`normalize.cues`) | kept: a converter is not a burn; into LRC sorted by start, each cut at the next start, those of one start joined by a space, noted                                                                                                                                             |
| An empty cue       | WebVTT, ASS, the tables, JSON; SubRip cannot (a blank line ends a cue: ffmpeg reads no cue), nor LRC (an empty line ends the one before) | dropped from SubRip and WebVTT sources; ASS's written as a cue of no text (`ffmpeg.md`)                                  | dropped (no text, no chunk)                                                       | kept, but into SubRip, which cannot hold it, and LRC, where it would end the line before                                                                                                                                                                                       |
| A cue of no length | all but plain text                                                                                                                       | kept; ASS's no event (ffmpeg 9)                                                                                          | dropped (`normalize.cues`)                                                        | kept: it is the source's; into LRC its text alone, shown to the next start, noted                                                                                                                                                                                              |
| End before start   | every format with an end (Chromium keeps one, `3 -> 1`)                                                                                  | the gap to the next start (SubRip, WebVTT records); ASS's no event (ffmpeg 9)                                            | dropped                                                                           | dropped, noted; plain text, which says no time, keeps it                                                                                                                                                                                                                       |

## Text and its escapes

| Format     | What it cannot hold, and its escape                                                                                                                           | Source                |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- |
| SubRip     | a blank line; no escape: `a < b and c > d` decoded `a {\b1} d`; a line of a number before an unindexed cue taken for its index                                | `subrip` record       |
| WebVTT     | a blank line; `-->`; `&` and `<` written `&amp;` `&lt;` (every HTML reference read)                                                                           | `webvtt` record       |
| ASS        | a line end (`\N` instead); `{` starts a block (`\{` `\}` literal); a `\` before `N`, `n` or `h` has no escape                                                 | `ass` record          |
| LRC        | a line end; a text starting with `[`: ffmpeg's muxer warns; a stamp or a tag anywhere, HTML and its references (Navidrome): a word joiner (U+2060) parts each | `lrc` record          |
| CSV        | nothing: RFC 4180 quotes (`"` doubled, line ends inside quotes)                                                                                               | `whisper-transcripts` |
| TSV        | a tab and a line end: OpenAI's writer makes a tab a space, a line end breaks the row                                                                          | `whisper-transcripts` |
| JSON       | nothing (whisper-cli escapes `"` and `\` alone; its raw tab and line end read as text)                                                                        | `whisper-transcripts` |
| Plain text | a line end (a line a cue)                                                                                                                                     | whisper's `-otxt`     |

*Measured* and recorded, what crosses:

| Case                                               | ffmpeg                                                                                                                                                               | ffman reads                                                                                                             | subverter writes                                               |
| -------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| SubRip or ASS `A & B < C > D` into WebVTT          | written as is: invalid, read back `A & B  D` (`ffmpeg.md`)                                                                                                           | --                                                                                                                      | `&` `<` `>` written as references: what the specification asks |
| WebVTT `&amp; &lt;` into the others                | six references decoded (`ffmpeg.md`)                                                                                                                                 | every reference decoded (`subverter.decoded`)                                                                           | decoded, then escaped as the target needs                      |
| a SubRip text line `a --> b`                       | text: kept into SubRip, WebVTT (where it ends the cue for a browser) and ASS                                                                                         | text: `a --> b c` (*measured*; before 6.8.1's fix, a timing line: the cue lost)                                         | text, as ffmpeg                                                |
| a WebVTT text line `a --> b`                       | kept, as SubRip's                                                                                                                                                    | the cue's end, `c` no cue's, noted: the cue empty (*measured*), as the specification and Chromium (the `webvtt` record) | as ffman reads it                                              |
| a SubRip time `00:00:01,5 --> 00:00:02,25`         | 1.005-2.025 s: into SubRip `00:00:01,005`, WebVTT `00:01.005`, ASS `0:00:01.01` (*measured*)                                                                         | the same, noted (*measured*; before 6.8.2, as bash, 1.5-2.25 s)                                                         | three digits, as the players read it                           |
| a WebVTT time `00:01.5 --> 00:02.25`               | read as SubRip's, 1.005-2.025 s (*measured*)                                                                                                                         | no time: the cue dropped, noted, as the specification and Chromium (*measured*)                                         | as ffman reads it                                              |
| a WebVTT time `5 --> 7`, `-00:01.000`, `00:75.000` | the sign and `00:75.000` read; at `5 --> 7` that cue and every one after it lost (*measured*)                                                                        | no time: the cue dropped, noted, as the specification and Chromium (*measured*; before 6.8.2, as bash, read)            |                                                                |
| a WebVTT without `WEBVTT` first                    | none unless the 1st block opens `WEBVTT`, `NOTE`, `STYLE`, `REGION` or is a cue (*measured*)                                                                         | refused, named, as the specification (Chromium reads no cue; *measured*; before 6.8.2, as bash, read)                   |                                                                |
| a CR line end; CR CR LF                            | SubRip read; WebVTT: CR-only's first cue lost, CR CR LF none; LRC: an LF alone (*measured*)                                                                          | each an end; CR CR LF: one in SubRip and LRC, two in WebVTT -- its cues of no text, as Chromium (*measured*)            |                                                                |
| a SubRip text after an empty line                  | the cue's: the demuxer skips the line; spaces end it (*measured*)                                                                                                    | the same, noted (*measured*; before 6.8.2, as bash, dropped)                                                            |                                                                |
| a SubRip text after a line of spaces               | dropped: the decoder ends the text there; the demuxer and a stream copy keep it (*measured*)                                                                         | the cue's, noted, as MPC-HC and Subtitle Edit read it (*measured*; before 6.8.2, dropped silently)                      |                                                                |
| a WebVTT line of spaces or a tab                   | the cue's text (*measured*)                                                                                                                                          | the same, as Chromium (*measured*; before 6.8.2, its end)                                                               |                                                                |
| a WebVTT text after an empty line                  | the cue's end; the reading's too: every later cue lost (*measured*)                                                                                                  | dropped, noted, as the specification and Chromium (*measured*; before 6.8.2, dropped silently)                          |                                                                |
| a WebVTT text `x < 10`; `a < b and c > d`          | a tag to its `>`, else the text's end: `x `; `a  d` (*measured*)                                                                                                     | the same, the cut noted, as the specification and Chromium (*measured*; before 6.8.2, `x < 10` kept)                    |                                                                |
| a SubRip text `1 < 2 and 3 > 2`; `one<br>two`      | kept: a tag only to a name it knows, or likely one; a line break (*measured*)                                                                                        | the same, as ffmpeg's decoder (*measured*; before 6.8.2's review, `1 2`; `onetwo`)                                      |                                                                |
| a SubRip text `C:\temp`                            | as written: libass reads `\N`, `\n`, `\h`, `\{`, `\}` alone (*measured*)                                                                                             | the same (*measured*; before 6.8.2's review, `C: emp`)                                                                  |                                                                |
| a NUL in a text                                    | SubRip: its cue on lost; WebVTT: cut, every later cue lost; LRC: the line cut (*measured*)                                                                           | U+FFFD, noted, as the W3C (*measured*; before 6.8.2, kept: libass ended the script there)                               |                                                                |
| a NUL in an ASS's text                             | the line cut, its rest header text; libass: the script ends there (*measured*)                                                                                       | U+FFFD in ffman's copy, burned or attached, noted (*measured*; before 6.8.2, as it was)                                 |                                                                |
| a U+FFFE noncharacter in a text or ASS             | `utf8_check` rejects `0xFFFE`: cue dropped when decoded (or exit 69); `-c copy` passes bytes; `ass` filter draws unmapped gap; `subtitles` filter fails (*measured*) | U+FFFD in ffman (`ingest`, `passed`), burned or attached, noted; subverter keeps it valid UTF-8 (*measured*)            |                                                                |
| a UTF-16 ASS (its BOM)                             | recoded to UTF-8 as read; a lone surrogate a NUL (*measured*)                                                                                                        | UTF-8 in ffman's copy; a unit not UTF-16 refused by its line (*measured*; before 6.8.2, its burn failed)                |                                                                |
| a UTF-16 SubRip (its BOM)                          | recoded to UTF-8 as read; at a lone surrogate the reading ends (*measured*)                                                                                          | the same; a unit not UTF-16 refused by its line (*measured*; before 6.8.2's review, no cue)                             |                                                                |
| a CP1252 ASS                                       | an event not UTF-8 dropped when converted; copied as read (*measured*)                                                                                               | refused by its line (*measured*; before 6.8.2, burned as Latin-1, its events dropped attached)                          |                                                                |
| an ASS not opening `[Script Info]`                 | no ASS read: no reader, or the LRC one, no event (*measured*)                                                                                                        | refused, named (*measured*; before 6.8.2, an empty track or ffmpeg's failure)                                           |                                                                |
| a CSV field over two lines; `a, b`                 | --                                                                                                                                                                   | `one\ntwo` (a break, joined by ffman: `one two`); `a, b`                                                                | the break kept                                                 |
| into plain text                                    | **none**: no muxer for `.txt` -- "Unable to choose an output format" (*measured*)                                                                                    | --                                                                                                                      | ffman's: a line a cue, the text alone (whisper's `-otxt`)      |

## Line breaks and spaces

| Case                                | ffmpeg                                                                  | ffman reads                                                      | subverter writes                                     |
| ----------------------------------- | ----------------------------------------------------------------------- | ---------------------------------------------------------------- | ---------------------------------------------------- |
| two lines, SubRip or WebVTT         | kept: lines, `\N`; into LRC a line each at the same start (*measured*)  | joined by a space (none between CJK characters): `one two`       | kept; into LRC, TSV and plain text joined by a space |
| ASS `\n` (WrapStyle 0)              | a line break into SubRip and WebVTT (the `subrip` and `webvtt` records) | --                                                               | a space, as libass draws it (below)                  |
| a SubRip line's spaces: `  a   b  ` | the leading and trailing trimmed by the decoder                         | kept by subverter; ffman trims them and collapses the run: `a b` | the leading and trailing trimmed, the run kept       |

*Measured* -- the ink's edges and width (px), libass and Chromium, the cue centred:

| Text                                 | libass           | Chromium                                  |
| ------------------------------------ | ---------------- | ----------------------------------------- |
| `ab`; `a b`                          | 44; 56           | 38; 48                                    |
| `a  b`; `a     b`                    | 68; 104: kept    | 58; 88: kept                              |
| `  ab` (leading); `ab  `             | 618-662, as `ab` | 631-669 and 611-649: each shifts the text |
| `a`, a tab, `b`                      | 56: a space      | 96: to a tab stop                         |
| `a\h\h\hb`; `a&nbsp;&nbsp;&nbsp;b`   | 80: three spaces | 68: three spaces                          |
| `a\nb` (ASS, WrapStyle 0); two lines | 56: a space      | 20 x 63: two lines                        |

| Rule                                                                                                                                                                  | Source                                                     |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| libass draws runs of spaces, and lays a line out without its leading and trailing spaces                                                                              | measured                                                   |
| Chromium keeps every space and tab: `white-space: pre-wrap` -- the specification asks `pre-line`, which collapses runs and drops a line's leading and trailing spaces | `mediaControls.css`; W3C WebVTT, "Applying CSS properties" |
| subverter writes: inner runs kept (both draw them), a line's leading and trailing spaces trimmed, a tab written as a space                                            | --                                                         |

## Bold, italic, underline, strike

| Source -> target                  | ffmpeg (`ffmpeg.md`)                     | subverter writes                                                                   |
| --------------------------------- | ---------------------------------------- | ---------------------------------------------------------------------------------- |
| `b i u` among SubRip, WebVTT, ASS | kept                                     | kept                                                                               |
| SubRip `<s>` -> WebVTT            | dropped                                  | a `STYLE` class, `text-decoration: line-through` -- Chromium draws it (*measured*) |
| ASS `\s` -> WebVTT                | dropped                                  | the same                                                                           |
| any -> LRC                        | SubRip's tags written as text            | dropped                                                                            |
| ffman reads                       | tags kept by subverter, dropped by ffman | kept: in `Reading`'s texts (`Reading.markup`)                                      |

*Measured* -- a line drawn across the text (rows inked across 90% of its width, as fractions of
its height): libass `\s1` 0.47-0.50, `\u1` 0.78-0.83; Chromium's `STYLE` line-through 0.38-0.44,
`<u>` 0.82-0.88.

## Colour, font and size

| Source -> target                                | ffmpeg (`ffmpeg.md`)      | subverter writes                                                                                 |
| ----------------------------------------------- | ------------------------- | ------------------------------------------------------------------------------------------------ |
| SubRip `<font color>`, ASS `\c` -> WebVTT       | dropped                   | a `STYLE` class per colour (`::cue(.c00ff80) { color: #00ff80 }`): Chromium draws it             |
| SubRip `face`/`size`, ASS `\fn`/`\fs` -> WebVTT | dropped                   | a `STYLE` class: `font-family`, `font-size` (a percentage of the cue's)                          |
| WebVTT classes -> SubRip, ASS                   | dropped                   | what the file's `STYLE` rules say of that class, else, of the W3C's eight, its colour            |
| ASS's style (font, size, colours) -> SubRip     | its tags around every cue | what differs from the style most of its cues have: that style's font and size are the file's own |

*Measured*: Chromium draws a `STYLE` class's colour (`#00ff80`), `font-size: 200%` (34 to 68 px
high; libass `\fs96` from 48: 40 to 81) and `font-family: serif` (230 to 212 px wide; libass
`\fnSerif`, 275 to 316); it draws **none of WebVTT's default colour classes** -- `<c.red>`,
`<c.lime>` and the six others all white -- though the specification says they "must" set the colour
("Default classes"). A converter writes a `STYLE` block, never the default classes alone.

## Position

| Source -> target              | ffmpeg                                                                              | subverter writes                                                                 |
| ----------------------------- | ----------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| ASS, SubRip `{\an}` -> WebVTT | dropped (`ffmpeg.md`)                                                               | the settings below                                                               |
| WebVTT settings -> any        | dropped                                                                             | the `{\an}` of the third of the frame `line` puts the cue in, and of its `align` |
| ASS `\pos`, `\move`           | `\pos` kept into ASS alone; SubRip's `X1..Y2` box `{\an5}{\pos(...)}` (`ffmpeg.md`) | ASS alone holds them, in its own texts: dropped elsewhere, noted                 |

*Measured* -- where each draws, the ink's box as fractions of the frame (x, y):

| libass         | Box                                          | Chromium, the same place                        | Box                                          |
| -------------- | -------------------------------------------- | ----------------------------------------------- | -------------------------------------------- |
| `\an7` `8` `9` | 0.02-0.12, 0.45-0.55, 0.88-0.98; y 0.04-0.08 | `line:0` with `align:left`, none, `align:right` | 0.00-0.09, 0.46-0.54, 0.91-1.00; y 0.01-0.05 |
| `\an4` `5` `6` | the same x; y 0.48-0.52                      | `line:50%` with the same                        | the same x; y 0.48-0.52                      |
| `\an1` `2` `3` | the same x; y 0.92-0.96                      | no `line` (or `line:-1`), the same              | the same x; y 0.95-0.98                      |

| Rule (measured, Chromium)                                                                                                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `align:start` is `align:left` (left-to-right text); `line:-1` is the default, the last line                                                                                |
| `line:50%` centres the cue; `line:90%`, y 0.86-0.89                                                                                                                        |
| No margin: a left or right cue touches the frame's edge, where libass keeps the style's margins (20 px here)                                                               |
| An inset by `position`: `position:10% align:left` x 0.10-0.19 and `position:90% align:right` x 0.81-0.90 -- but under a percentage `line`, the left one draws at 0.01-0.10 |

## Speakers

| Source -> target                                  | ffmpeg                | ffman reads (*measured*)                                                                 | subverter writes                                                                      |
| ------------------------------------------------- | --------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| WebVTT `<v Bob>` -> any                           | dropped (`ffmpeg.md`) | the tag in subverter's text; dropped by ffman                                            | ASS `Name` (one a cue; several, prefixes), WebVTT `<v>`, JSON `speaker`, CSV's column |
| ASS `Name` -> SubRip, WebVTT, LRC                 | dropped (*measured*)  | in the model (`Cue.speaker`)                                                             | the same                                                                              |
| whisper-cli `-di` `speaker`, WhisperX's `speaker` | --                    | before the text, as its writer's SubRip: `(speaker 0) hello`, `[SPEAKER_00]: hello`      | the same                                                                              |
| WhisperX's `[SPEAKER_00]: ` in SubRip, WebVTT     | text, as written      | text; a highlighted sentence's, its `lead`, drawn before `chunk-word`'s words, never lit | the same                                                                              |
| a speaker into SubRip, LRC, TSV, plain text       | --                    | its text's prefix in what it writes: the `--add-subs` track, the burn                    | a text prefix, its writer's, as read (above), else `[Bob]: `                          |

## Identifiers, comments and titles

| Source -> target                           | ffmpeg (*measured*)                                                  | ffman reads                                                                                               | subverter writes                                                               |
| ------------------------------------------ | -------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| WebVTT identifier (`intro`)                | dropped by every conversion (a stream copy keeps it)                 | held by subverter (`Cue.identifier`)                                                                      | kept into WebVTT; elsewhere none holds it, noted                               |
| WebVTT `NOTE`; ASS `Comment:`              | dropped                                                              | held by subverter (`Reading.comments`)                                                                    | each other's: a `NOTE` an ASS `Comment:`, and back                             |
| WebVTT's title (`WEBVTT - The title`)      | dropped                                                              | held by subverter (`Reading.title`)                                                                       | ASS `Title`, LRC `[ti:]` -- its `[` and `]` round, as the first `]` ends a tag |
| ASS `Title`                                | dropped                                                              | held by subverter (`Reading.title`)                                                                       | WebVTT's title line, LRC `[ti:]`                                               |
| LRC `[ti:]`, `[ar:]` and the other ID tags | read as metadata (`title`, `artist`), written into none (*measured*) | held by subverter (`title`, `header`)                                                                     | `[ti:]` the title as above; the rest kept into LRC alone                       |
| LRC `[offset:+500]`                        | applied, in microseconds (the `lrc` record)                          | applied in ms, `+` sooner, wherever it stands, noted (*measured*: `one` at 500 ms; before 6.8.1, ignored) | applied in ms, as the convention says                                          |
| SubRip's index                             | renumbered                                                           | --                                                                                                        | renumbered                                                                     |

## Word times

[`words.md`](words.md): how each holds them, what ffman reads back, how libass and Chromium draw
them, and what a by-word output is in each.
