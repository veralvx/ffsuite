# ffman: the command-line spec

**Status: the contract, kept with the code (plan: [`ffman-python.md`](ffman-python.md)).**
**A** marks what is the bash implementation's (nixos-config's `tools/ffman.sh` at its tag
`ffman-bash-final`: its values, ranges and messages, not its help text's), exactly but where a line
says otherwise. **B** marks what is planned, not offered yet. **New** marks what has no bash
counterpart.

## 1. Invocation

```
ffman [-h | --help | --version]
ffman COMMAND [OPTIONS]
```

- **Commands:** `convert`, `effects`, `meta`; `concat`, `transcribe`,
  `probe` (phase 7). Any other word is refused: `unknown command: X (see
  ffman --help)`. No command: usage on stderr, exit 1.
- **Platform** (New): POSIX's -- ffman runs its tools in their own process
  group and stops them by it, on SIGINT, SIGTERM and SIGHUP. On Windows,
  refused before anything else: `ffman runs on Linux and macOS; on Windows, run
  it in WSL`.
- **Tools** (New): ffmpeg and ffprobe, on `PATH`. `convert` looks both up
  before any work -- but for metadata files alone (3.9) and subtitles converted (3.16), which need neither --
  refused: `ffmpeg not found: install ffmpeg (https://ffmpeg.org)` (and
  `ffprobe ...` alike). Any other tool ffman needs, missing, is refused
  by its name (`TOOL not found`); an optional one is noted instead (3.7, 3.13); `meta` needs ffprobe alone, and
  only for a media file.
- **ffmpeg-normalize** (as before; re-assessed at NixOS 26.11): `--preset
  youtube` runs it when the sound is not AAC LC, 48 kHz, stereo already, or with
  `--normalize` -- as `env XDG_CONFIG_HOME=H ffmpeg-normalize ...`, H ffman's
  own presets (carried in its package, `ffman/normalize`, however installed) or,
  set, `FFMAN_NORMALIZE_HOME`. Refused before it runs: `missing ffmpeg-normalize
  preset P in D`; not on `PATH`, `env` names it and the job is refused:
  `ffmpeg-normalize failed`. A pip install needs it on `PATH`.

The tools at a glance -- each a program on `PATH` (the Nix package brings them
all):

| Tool                        | Serves                                                                                                                                                                                 | Without it                                                                                |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| ffmpeg, ffprobe             | every job on media                                                                                                                                                                     | refused, before any work; metadata files and subtitles converted need neither             |
| ffmpeg-normalize, `env`     | `--preset youtube`'s sound, when not AAC LC 48 kHz stereo or `--normalize`                                                                                                             | that job refused (`ffmpeg-normalize failed`; without `env`, `env not found`)              |
| metaflac                    | a source FLAC's CUESHEET block, carried (3.13)                                                                                                                                         | noted, left out; the job done                                                             |
| oxipng, jpegoptim, gifsicle | PNG, JPEG, GIF outputs optimised losslessly (3.7)                                                                                                                                      | noted, written unoptimised; the job done                                                  |
| nproc                       | the processor count -- FFV1's slices past four, ffmpeg's threads past its cap of 16 (below, ffmpeg threads itself); it honours OpenMP's variables, cgroup v2 quotas from coreutils 9.8 | Python's count of the processors usable (`os.process_cpu_count`), noted; 1 if it has none |

- **Old commands** (`resize`, `overlay`, `attach`) are refused, printing the
  equivalent (D4, §7).
- **Values:** `--opt VALUE` and `--opt=VALUE`. An empty `--opt=` is refused
  (`option --opt requires a value`), as is a missing value (`option --opt
  requires a value`). An unknown option: `convert: unknown option: X (see ffman
  convert --help)`; a flag given a value (`--overwrite=1`) is unknown as a whole.
- **Numbers** (a size, a ratio's side, a sigma, an effect's number) are of 100 characters at
  most; a longer one is refused as any that is not one, by its option's message (New).
- **Text** (any value but a file's name, which may be any bytes) is UTF-8, else refused: `option
  --opt: not UTF-8: VALUE` (New).
- **Optional values** (`-b/--bblur` only, now that the effects are specs):
  bare means `auto`. The next token is taken as the value unless it starts
  with `-` followed by a letter or `-`. So `-1` is a value, and a bad one,
  exactly as bash (`optval`).
- **An empty value given apart** (`-o ""`) is accepted by the parser, as by
  bash's `take`; what it then means is each option's, as bash tested it
  (probed on bash, 17 options): **unset** for `-i` (so: required), `-o`
  (the default output), `-w`, `-H`, `-a`, `-p`, `--video-codec`,
  `--audio-codec`, `--font-size`, `--burn-subs`, `--add-subs`, `--language`, `--metadata`;
  **a value, validated** for `-r`, `-b`, `--overlay-mode`, `--highlight-mode`,
  `--highlight-colorize`, `--font-color`, `--outline-color`, `--margin-bottom`, `--subs-by` (each refused, with its own message) and `--vfx`; **kept
  as given** for `-f/--font` (an empty family name).
- **Global options on every command:** `-h/--help`, `-y/--overwrite`,
  `--dry-run` (New). `--dry-run` prints each command that
  writes, shell-quoted, one per line, and runs none of them; the read-only
  analyses its commands depend on still run; nothing is written. To a
  terminal, a command's control characters are escaped, as on stderr (New).
  `-v/--verbose` waits for stage B and a meaning: this spec gave it none, and
  stage A had accepted it and done nothing with it (vulture found the field
  never read) -- an option that does nothing is not offered.
- **Messages** keep bash's text. The old command's prefix (`resize:`,
  `overlay:`, `attach:`) becomes `convert:` where a prefix remains; where
  a message names an old flag, it names the new one.

## 2. Exit status and signals (A)

| Case                                                 | Result                                                                                      |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| success                                              | 0                                                                                           |
| any refusal or failure                               | 1, stderr `ffman: error: MESSAGE`                                                           |
| stdout's reader gone (`ffman … \| head`)             | 141, silent (A: bash died of SIGPIPE)                                                       |
| the environment (a folder not writable, a disk full) | 1, stderr `ffman: error: STRERROR: FILE` (New: bash printed the failing tool's own message) |
| SIGINT / SIGTERM / SIGHUP                            | 130 / 143 / 129                                                                             |

A signal ignored when ffman starts (`nohup`) stays ignored (New). On a signal, ffman sends TERM to the tool's process group, polls every 0.3 s
for up to 3 s, then sends KILL. On any exit it removes the partial output
and the work directory. The first signal resets the handlers, so a second one
acts at once. One that comes as a tool starts waits until it has, then stops it. A signal exits silently (bash printed nothing).

## 3. `convert`

### 3.1 I/O

| Option             | Value      | Rule and message                                                                                                                                                                                                                      |
| ------------------ | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-i/--input FILE`  | path       | required: `convert: --input is required`                                                                                                                                                                                              |
| `-o/--output FILE` | path       | the extension is required and selects the container: `output needs an extension (it selects the container): X`. Default `STEM.ffman.EXT` beside the input (New)                                                                       |
| `--in-place`       | flag (New) | replaces the input. Exclusive with `-o`: `--in-place and --output exclude each other`                                                                                                                                                 |
| `-y/--overwrite`   | flag       | an existing output needs it: `output exists: X (use --overwrite to replace it)`; a directory is none (New): `the output is a directory: X`; its folder is looked at before any work (New): `the output's folder cannot be written: D` |

- Writes go to a hidden partial file beside the output (`.ffman.XXXXXX.EXT`),
  renamed into place on success (A). An empty result is refused: `ffmpeg
  produced no output` (A). The result takes the replaced file's permissions,
  or 0666 less the umask (A). Folders are created only when writing (A).
- The output may equal the input only with `--in-place` (New; bash allowed it
  implicitly): `the output is the input: use --in-place to replace it: X`.
  `--in-place` writes through the input's real path, so a symlinked input's
  target is replaced, not the link (A).
- The output's path, once written, is printed on stdout: to a pipe or a file exactly, to a
  terminal each control character escaped, as on stderr (New).

### 3.2 Picture (A)

| Option                  | Value                                             | Rule and message                                                                                                                                                                                                    |
| ----------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-w/-W/--width N`       | integer ≥ 1                                       | `--width must be a positive integer: X`                                                                                                                                                                             |
| `-H/--height N`         | integer ≥ 1                                       | `--height must be a positive integer: X`                                                                                                                                                                            |
| `-a/--aspect-ratio A:B` | `^[0-9]+(\.[0-9]+)?:[0-9]+(\.[0-9]+)?$`, both > 0 | `--aspect-ratio must look like 16:9 or 2.39:1: X`; `--aspect-ratio parts must be positive: X`; with `-w` and `-H`, they must agree: `--width W and --height H are R:1, which is not the requested --aspect-ratio X` |
| `-r/--resize-mode M`    | `fit` (default), `cover`, `stretch`               | `--resize-mode must be stretch, cover or fit: X`                                                                                                                                                                    |
| `-b/--bblur [SIGMA]`    | `auto`, or a number 0–1024 (0 = off)              | `--bblur must be auto or a number from 0 to 1024: X`; only with `fit`: `--bblur only applies to --resize-mode fit (the only mode with borders); got --resize-mode M`                                                |

Without a size or a ratio, `--bblur` and a `--resize-mode` but `fit` are refused in
every job (New: bash refused them with burned subtitles alone, else ignored them): `--bblur and --resize-mode need a size or a ratio to resize to (-w, -H
or -a)`.

A video cannot become an image (`a video cannot be resized into an image
(.EXT)`), and an image cannot become a video other than a GIF (`an image
cannot be resized into a video (.EXT)`).

Sizes follow bash's rules computed exactly (Corrected, G4): the true value
rounded half up -- to the nearest even, at least 2, for video -- and a ratio
agreeing with both sides when either is within 1 px. bash rounded twice
(`%.6g`, then to the integer) and so broke those rules in 0.2% of realistic
requests: a size 2 px off, a tie rounded down, a size exactly 1 px from the
ratio refused.

### 3.3 Effects: `--vfx SPEC` (New surface, A processing), `--afx SPEC` (phase 7)

Grammar (plan §3.3): `NAME[:ARG[,ARG…]]`, where `ARG` is either a leading
`VALUE` (the main parameter) or `KEY=VALUE`. No value means auto; the same
effect twice is refused.

| Effect                 | Parameters (the main one first) | Range and message (bash)                                                                                                                                                                                                                               |
| ---------------------- | ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `blur`                 | `sigma`                         | auto, or > 0 and ≤ 1024: `--blur must be auto or a sigma above 0, up to 1024`                                                                                                                                                                          |
| `pixelate`             | `size`                          | auto, or an integer 2–1024: `--pixelate must be auto or a block size from 2 to 1024 px`                                                                                                                                                                |
| `invert`               | none                            |                                                                                                                                                                                                                                                        |
| `chromatic-aberration` | `px`                            | auto, or an integer 1–255: `--chromatic-aberration must be auto or a shift from 1 to 255 px`                                                                                                                                                           |
| `halation`             | none                            |                                                                                                                                                                                                                                                        |
| `camcorder`            | `date`, `time`                  | `date`: a real date, `YYYY-MM-DD` or `YYYY:MM:DD`, one separator throughout: `--date must be a real date, YYYY-MM-DD or YYYY:MM:DD`. `time`: `HH:MM:SS`, 24-hour: `--time must be HH:MM:SS (24-hour)`                                                  |
| `datamosh`             | `seconds`                       | auto, or > 0: `--datamosh must be auto or the seconds each mosh lasts`; needs a moving source: `--datamosh melts scene cuts: it needs a moving source`; at most 8191 pixels a side: `--datamosh: its MPEG-4 holds at most 8191 pixels a side, not WxH` |
| `vhs`                  | none                            |                                                                                                                                                                                                                                                        |
| `dither`               | `colours`                       | auto (16), or an integer 2–256: `--dither must be auto or a palette size from 2 to 256 colours`                                                                                                                                                        |
| `crt`                  | none                            |                                                                                                                                                                                                                                                        |

In the new messages, the effect's spec replaces the old flag: bash's `--blur
must be auto or a sigma above 0, up to 1024: X` is `--vfx blur: must be auto or
a sigma above 0, up to 1024: X`; a named parameter keeps its name (`--vfx
camcorder: date must be a real date, …`). Checked against bash's
`fx_validate` on 124 values: identical, except that a date from 0001-01-01 is
required (New: GNU date also takes 0000, which the clock's calendar cannot
render). The grammar's own refusals (New): `--vfx: unknown effect: X (see
ffman effects)`, `--vfx E takes no value: SPEC`, `--vfx E takes named values
(date=, time=): SPEC`, `--vfx E: only the first value may go without a name:
SPEC`, `--vfx E: unknown parameter: K (KNOWN)`, `--vfx E: K given twice`,
`--vfx E given twice`. The old flags are refused with their spec:
`--blur 8` → `--vfx blur:8`, `--camcorder --date D --time T` → `--vfx
camcorder:date=D,time=T`.

`blur` and `--bblur` average light (New: in floats). Where the source is transparent and the
output keeps an alpha, both blur the alpha too, each colour weighed by it (New); where it keeps
none, the opaque picture.

### 3.4 Burned subtitles (A; from `overlay`)

| Option                                | Value                                                                                                                               | Rule and message                                                                                                                                                                        |
| ------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--burn-subs FILE`                    | srt, vtt, lrc, csv, tsv, json (whisper-cli, OpenAI whisper, OpenAI API `verbose_json`, WhisperX, ffmpeg's whisper filter), ass, ssa | the source must be a video: `--burn-subs needs a video, not an image: X`                                                                                                                |
| `--overlay-mode M`                    | `plain` (default), `chunk-word`, `word`, `word-highlight`                                                                           | `--overlay-mode must be plain, chunk-word, word or word-highlight: X`; ass/ssa only `plain`; word timing requirements as bash (its three messages, naming OpenAI whisper's outputs too) |
| `--highlight-colorize C`              | `#RRGGBB` (the `#` optional), a colour's name (default gold), `rainbow`, `lsd`, `iridescent`, `rectangle`                           | `--highlight-colorize must be #RRGGBB, a colour name, rainbow, lsd, iridescent or rectangle: X`; only with `chunk-word` or `word-highlight` (New)                                       |
| `--font-color C`, `--outline-color C` | `#RRGGBB`, a colour's name (default white, black), `rainbow`, `lsd`, `iridescent`                                                   | `--font-color must be #RRGGBB, a colour name, rainbow, lsd or iridescent: X`, `--outline-color` alike (New)                                                                             |
| `--highlight-mode M`                  | `plain` (default), `pop`                                                                                                            | `--highlight-mode must be plain or pop: X`; only with `chunk-word` or `word-highlight`                                                                                                  |
| `-f/--font NAME`                      | family, no comma (default IBM Plex Sans)                                                                                            | `--font must not contain a comma: X`                                                                                                                                                    |
| `--font-size N`                       | a positive number: points on a 1080-line frame (default 57, 64 in the word modes)                                                   | `--font-size must be a positive number: X`                                                                                                                                              |
| `--margin-bottom M`                   | a fraction in [0, 1) or a percentage                                                                                                | `--margin-bottom must be a fraction in [0, 1) or a percentage: X`                                                                                                                       |

- The styling options need `--burn-subs`: `--X needs --burn-subs` (New).
- The old `-s/--standard`, `--chunk-word`, `--word` and `--word-highlight`
  keep their refusals (`X is now --overlay-mode Y`).
- The output must be a video: `the output must be a video to burn subtitles
  into`.
- A transcript's texts are UTF-8: a character whisper-cli splits between tokens
  or, with `-ml`, cues -- or the whisper filter, with `max_len`, records -- is joined into the
  text it starts in; what else is not
  UTF-8 is refused by its line, `not UTF-8: FILE (line N)`, a JSON's by the
  text's path, `not UTF-8: FILE (.transcription[0].tokens[3].text)` (New).
- A WebVTT transcript opens with its signature, `WEBVTT` alone on its line or before a space
  or a tab (W3C): else `not a WebVTT file: FILE (its first line is not WEBVTT)`; in UTF-16,
  `not a WebVTT file: FILE (UTF-16: WebVTT is UTF-8)` (New).
- A SubRip in UTF-16 (its BOM) is read, as ffmpeg's reader recodes it, an LRC, as Navidrome and
  Jellyfin read it, a CSV or a TSV, as a spreadsheet may write it, and the whisper filter's JSON;
  a unit not UTF-16 is refused by its line: `not UTF-16: FILE (line N)` (New).
- A transcript's lines end at an LF, a CRLF or a CR alone: a SubRip's and an LRC's CRs before
  an LF part of that end, as ffmpeg reads them; a WebVTT's each CR an end (W3C) (New).
- A SubRip cue reads on past an empty line to the next timing line, as ffmpeg reads it, the text
  after one noted; past a line of spaces too, as MPC-HC and Subtitle Edit read it (ffmpeg's
  decoder ends the text there), noted. A WebVTT cue ends at an empty line alone, a line of spaces
  its text (W3C); text after it in no cue dropped, noted past the first cue: `1 text blocks
  dropped: after an empty line, in no cue (W3C), the first lost on line 6` (New).
- A WebVTT text's `{\...}` and typed `\n` or `\t` are text, as every reader shows them; a
  SubRip's read as ffmpeg and libass read them (New).
- An LRC text is as written -- its tags, braces and backslashes too, as ffmpeg and Jellyfin show
  them -- but for Enhanced LRC's word stamps, `<mm:ss.xx>`, taken off, as Navidrome and Jellyfin
  read them: `x<3 and y>2` as written (New).
- Words timed by a text's own marks are word timings, for `chunk-word`, `word` and `word-highlight`
  too: a WebVTT's timestamps (`<00:01.500>`) and Enhanced LRC's stamps. A word lasts to the next
  mark, the last to its cue's end; a mark with only blanks after it, or nothing, times no word: it
  ends the one before; a mark outside its cue, or earlier than the mark before it, is ignored,
  noted: `1 words' times ignored, outside their cue or earlier than the one before: the first, in
  TEXT`. An LRC's last line lasts 3 s past its last stamp. In `chunk-word` a word timed by its
  syllables has no space between them (`ka`, `ra`: `kara`); in `word` and `word-highlight` each is a
  word of its own (New).
- A CSV's, TSV's or JSON's text is as written -- its tags, braces, backslashes and a typed `\n`
  too: whisper-cli, OpenAI whisper, WhisperX and ffmpeg's whisper filter mark up none -- its tab
  a space, its line break as a cue's (New).
- A TSV text broken by a line break, as OpenAI whisper and WhisperX write one, is read back into
  its record: in a TSV whose text is its last column, a line of no tab after a record ending at it
  is that record's text, noted: `1 TSV lines of no tab read as the text of the record before, a
  line break in it (OpenAI whisper's and WhisperX's TSV): the first, newline on line 3` (New).
- ffmpeg's `whisper` filter's JSON (`format=json`: one object a line, its text unescaped) is read
  by its form, each text as written; a record not of it is dropped, noted: `1 records not as
  ffmpeg's whisper filter writes one dropped: the first, ... on line N` (New).
- OpenAI whisper's JSON is named so, by its top-level `text`, not WhisperX's, and a highlighted
  SubRip or WebVTT `OpenAI whisper or WhisperX --highlight_words .srt`; the JSON and `.txt` refusals
  and the word modes' name OpenAI whisper's outputs too, each tool's options as it parses them
  (`--word_timestamps True`, `--highlight_words True`) among the sources of word timings (New).
- OpenAI API `verbose_json` (`TranscriptionVerbose`) top-level `words` (`word, start, end` in
  seconds) are read as `OpenAI API verbose_json`: beside `segments` (without per-segment `words`),
  each word is assigned to its timed segment by midpoint (nearest in a gap; untimed words inherit
  the previous or first timed segment), grouped by segment order; alone (no `segments`, or empty
  `segments`), each word is its own cue and word timing (`--overlay-mode chunk-word` refused as
  word-level) (New).
- A highlighted SubRip or WebVTT is read into sentences and words in WhisperX's `ja` and `zh` too
  -- a gap's cue joined by nothing, a highlighted one by spaces: each sentence without those
  spaces, as its gap cues join it -- and when every cue is a word wholly underlined (OpenAI whisper
  `--max_words_per_line 1`), a sentence a word; before, plain cues, the words lost (New).
- A highlighted sentence's speaker, WhisperX's `[SPEAKER_00]: `, leads its `chunk-word` line, never
  lit, its words spaced as the text after it -- `[SPEAKER_00]: 今日は良い天気です`, as its plain line
  and WhisperX's gap cue show it, every word timed; before, no speaker, `今 日 は 良 い 天 気 で す` (New).
- A highlighted sentence's word no cue underlines -- one WhisperX left untimed -- is placed between
  its neighbours, noted, as its JSON's: `chunk-word` draws `Room 101 is open.`; before, `101` lost
  from that mode (New).
- A diarized JSON's or CSV's speaker leads its text, as its writer's SubRip writes it: whisper-cli's
  `(speaker 0) Hello`, WhisperX's `[SPEAKER_00]: Hello`, its JSON and SubRip burned alike; before,
  the speaker dropped (New).
- An LRC line whose stamps follow blanks is read, as Navidrome and Jellyfin read it (ffmpeg drops
  it), and a stamp's minus as a time before 0, as ffmpeg writes and reads it -- each noted; any
  other line but a tag or an empty one is dropped, noted: `2 LRC lines dropped, opened by no stamp
  ffman reads nor a tag: the first, no stamp on line 5` (New).
- An LRC stamp's seconds past 60 are read, as Navidrome and Jellyfin read them (ffmpeg drops the
  line), noted; past 60 of more digits, which no reader reads, the line is dropped, noted (New).
- An LRC line of several stamps is a line each; lines sharing a start are one, their texts joined,
  as Navidrome and Jellyfin show each (ffmpeg's lrcenc writes a cue's lines so), noted; a text
  the start shows already, once (New).
- An LRC's `[offset:]` moves every line, in ms, `+` sooner, the last of whole ms applied, noted:
  `LRC offset on line 2 applied: every line 500 ms sooner`; each other ignored -- after blanks,
  not whole, past a double's range, or another after it -- noted, each reason counted (New).
- A WebVTT text's `<` with no `>` after it opens a tag to the text's end (W3C), as Chromium and
  ffmpeg show it, noted: `1 texts cut at a < with no > after it, a tag to their end (W3C): the
  first, <3 you`; a SubRip's is text (New).
- A SubRip's `<` opens a tag as ffmpeg's decoder reads one -- a name it knows or likely one,
  dropped, `<br>` a line break -- else it is text: `1 < 2 and 3 > 2` as written (New).
- A cue's line break -- a line, `\N`, `<br>`, an LRC's lines of one stamp, one in a CSV, TSV or
  JSON text -- is a space, but nothing between two CJK characters (East Asian Width F, H or W, not
  Hangul or an emoji) or beside a zero-width space: WhisperX's `ja` cue `今日は良`, `い天気で` burned
  `今日は良い天気で` (New).
- A cue dropped whose text a player shows -- one of no time read for its start or end, one
  ending before it begins, one beginning with the next (one cue shown at a time) -- is noted:
  `1 cues dropped: ending before they begin, the first, backwards`; its braced runs, its tag no `>`
  closes, and a whisper-cli sentence's DTW fallback, of one of no time or none a player shows,
  counted by no other note (New).
- A transcript of no timed text is refused, `no timed text found in: FILE`, after its notes -- the
  lines, cues and text blocks noted as dropped, the texts noted as hidden; a cue of no text or of
  no length, which no player shows, is dropped unnoted. An ASS or SSA of no event
  drawn is refused alike (New).
- A note quotes a transcript's text, or a metadata file's name or value, as a refusal quotes
  input: on one line, each character visible, 60 characters at most (New). Every line ffman writes on stderr, a note or a refusal,
  writes each control character as Python does -- an ESC `\x1b`, a tab `\t`, a name's byte
  not UTF-8 `\udc9b` -- so a file's name or text commands no terminal (New).
- A NUL in a transcript's text reads as U+FFFD, as the W3C reads one, noted: `1 NULs read as
  U+FFFD, as the W3C reads them: the first in line 3`; an ASS's or SSA's alike, in the copy
  ffman gives ffmpeg, burned or attached (New).
- A U+FFFE noncharacter (valid UTF-8, rejected by ffmpeg's subtitle decoders) reads as U+FFFD in
  kept cues and placed words, noted: `1 U+FFFE noncharacters read as U+FFFD (ffmpeg's decoders
  reject U+FFFE): the first, a\ufffeb`; an ASS's or SSA's alike, in the copy ffman gives ffmpeg,
  burned or attached (`the first in line 13`) (New).
- An ASS or SSA in UTF-16 (its BOM) is UTF-8 in that copy, as ffmpeg's reader recodes it; a
  unit not UTF-16 is refused by its line: `not UTF-16: FILE (line N)`. Without that BOM, the
  file is UTF-8, else refused by its line: `not UTF-8: FILE (line N)` (New).
- An ASS or SSA opens with `[Script Info]` and has a type (a `[V4+ Styles]` or `[V4 Styles]`
  section, or `ScriptType: v4.00+` or `v4.00`), as ffmpeg detects one and libass needs. Else:
  `not an ASS file: FILE (its first line is not [Script Info])`, or
  `not an ASS file: FILE (no [V4+ Styles] or [V4 Styles] section, nor ScriptType v4.00+ or v4.00)` -- `not an SSA file` for one (New).
- An ASS's or SSA's events are read as libass draws them, burned or attached alike: by the
  `Format:` line's order, each line ended by LF, CR LF or CR. A comma before a time's fraction, which
  libass reads not, is its point, noted: `1 events timed with a comma, read as its point (libass
  reads none): the first, Hello`. One ending before it begins is noted as another format's; one
  outside `[Events]`, `1 events outside [Events]: not drawn: the first, Dialogue: ...`. Attached,
  none outlasts the media, as another format's, its fades and moves timed as before the cut. Into MP4 and WebM it is converted: its text as
  drawn -- no `{comment}` nor drawing's commands, a `{` that opens no block, `\h`, `\{` and `\}` as
  they are shown -- in a style the script has, else libass's own `Default`; into MP4, which shows one text at a time, those shown together are one, a line each; noted: `FILE: converted to
  mov_text, which holds no layout or effect of it: left out` (New).
- A transcript of which nothing is text before the media's end is attached, noted: `FILE: no text of
  it before the media's end: its track is empty` (New).
- An ASS or SSA is burned in its own styles: a burn's look -- `--font`, `--font-size`,
  `--font-color`, `--outline-color`, `--margin-bottom` -- is refused with one: `--font-size does not apply to an .ass file: it is burned in its own
  styles`; ffman's font is not noted missing from the fonts folder, the script naming its own (New).

### 3.5 Soft subtitles (A; from `attach`)

| Option            | Value                                   | Rule and message                                                                                                                                                                      |
| ----------------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--add-subs FILE` | repeatable; the same formats as burning |                                                                                                                                                                                       |
| `--language CODE` | repeatable; `^[a-z]{3}$` (ISO 639-2)    | `--language must be a three-letter ISO 639-2 code (eng, por, ...): X`; zero, or one per `--add-subs`: `each --add-subs takes one --language: got N --language for M --add-subs` (New) |

- A subtitle-only job copies every other stream (A).
- The container must carry subtitles: `a .EXT file cannot carry a subtitle
  track; give --output with .mka or .m4a (audio), .mkv or .mp4 (video)`.
- Stage A accepts one `--add-subs`, as bash did (`--add-subs given N times: one track per run, for now`). Several arrive in stage B.
- Without `--language`, no language tag is written (A: bash read it from
  `--language` only). Taking it from the transcript or the file name arrives
  in stage B.

### 3.6 Encoding and audio

| Option            | Value                                                                                                                                                 | Stage                                                | Rule and message                                                                                                                                                                                                                                                                                                                            |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--video-codec C` | `h264`/`avc`/`x264`/`libx264`, `hevc`/`h265`/`x265`/`libx265`, `vp9`/`libvpx-vp9`, `av1`/`aom`/`libaom-av1`, `ffv1`                                   | A (lossless encoders)                                | `no lossless encoder for video codec 'C'; choose --video-codec h264, hevc, vp9, av1 or ffv1`; `copy` when the picture changes: `--video-codec copy is impossible here: the picture is re-rendered`; missing encoder: `this ffmpeg has no E encoder`                                                                                         |
| `--audio-codec C` | `copy` (default), `none`, `flac`, `aac`, `opus`, `mp3`, `vorbis`, `alac`, `pcm`                                                                       | A                                                    | `unsupported --audio-codec 'C' (copy, none, flac, aac, opus, mp3, vorbis, alac, pcm)`                                                                                                                                                                                                                                                       |
| `-p/--preset P`   | `youtube` (alias `yt`); `ffmetadata`, `vorbiscomment` (New: a `.txt` output's format, 3.9); `whisper-cli`, `whisperx` (New: a `.json` output's, 3.16) | A                                                    | `unknown preset: X (youtube, ffmetadata, vorbiscomment, whisper-cli, whisperx)`; `youtube` excludes `--lossless`, `--video-codec`, `--audio-codec`: `--preset youtube sets the codecs: --X cannot be added` (New); output `.mp4`: `YouTube's container is MP4: --output must end in .mp4`; SDR only; bt709/bt601 matrices (bash's messages) |
| `--normalize`     | flag                                                                                                                                                  | A                                                    | only with `--preset youtube`: `--normalize needs --preset youtube` (New: bash had no other place for it)                                                                                                                                                                                                                                    |
| `--lossless`      | flag                                                                                                                                                  | A: the default when video is re-encoded; B: explicit | excludes `--preset youtube` (its message above)                                                                                                                                                                                                                                                                                             |
| `--crf N`         | per codec: x264/x265 0–51, vp9/av1 0–63                                                                                                               | B                                                    | excludes `--lossless`, `--preset`                                                                                                                                                                                                                                                                                                           |

### 3.7 GIF (A)

- A `.gif` output selects the GIF pipeline.
- `--loop` (forever) and `--loop-reverse` (forward, then back) need a `.gif`
  output (`--loop and --loop-reverse need a .gif output`) and a moving source
  (`--loop and --loop-reverse need a moving source: an image makes a one-frame
  GIF`).
- Giving both is refused: `--loop and --loop-reverse exclude each other` (New; in bash the last one won).
- Image and GIF outputs are optimised losslessly, in place before the rename (A):
  PNG by `oxipng -o max`, JPEG by `jpegoptim --auto-mode`, GIF by `gifsicle -O3`.
  Each optimiser is optional (New): not on `PATH`, noted -- `TOOL not found: the
  .EXT written unoptimised` -- the output kept, the job done. A failing one ends
  the job: `TOOL failed (its message is above)` (Surface: bash exited with the
  tool's status, silently).

### 3.8 Flows: what a job does (plan.py)

`convert` does what one of the bash commands did, chosen by the options, or a remux (New); two of
them together -- a preset with a resize -- are refused, for now (New messages). In order:

0. A subtitle file into a subtitle file or a `.txt` (New, 3.16): that job alone; else a metadata
   file in or out (New, 3.9): that job alone.
1. `--preset youtube`: bash's `convert`. With a picture option (`-w`, `-H`,
   `-a`, `-b`, `-r`, `--vfx`, `--burn-subs`; a GIF's `--loop`, `--loop-reverse`)
   or `--add-subs`: `--preset youtube
   is a job of its own: X cannot be added, for now`.
2. `--add-subs`: bash's `attach` -- the track added, every other stream
   copied. With a picture option or a codec option (`--video-codec`,
   `--audio-codec`, `--lossless`): `--add-subs copies the picture and the
   sound: X cannot be added, for now`.
3. A picture option: bash's `overlay` with `--burn-subs`, else its `resize`.
4. Another extension, a codec or `--metadata`, and none of 3.'s: a remux (3.11).
5. Nothing asked: `convert: nothing to do: give a size (-w, -H, -a), an effect
   (--vfx), subtitles (--burn-subs, --add-subs), another container, a codec
   or --preset`.

Each flow then decides every stream as its bash command did (A), with its
refusals -- each before any work, from the options, the probe and the transcript
(stage B: bash refused some after its passes and its writes): a video into an
image, an image into a video (not a GIF), 3.4's of a burn's source and output, the loop rules (3.7), `--datamosh melts
scene cuts: it needs a moving source`; a picture re-encoded losslessly in the
source's codec or `--video-codec`'s (`copy` refused), a GIF, or one image frame
(`unsupported image output '.EXT' (png, jpg, webp, avif, tiff)`); every audio
stream under `--audio-codec` (a video output only); subtitle streams as
3.12's; attachments carried within one container family, else dropped with a
note: `attachments are not carried into .EXT (another container family)`
(Surface: bash's named `attach`, for the subtitles it then dropped too).

### 3.9 Metadata files (New, 6.6)

`.ffmeta`, `.txt` and `.cue` are metadata files: ffmetadata, Vorbis comments in
ffman's text form, cue sheets -- the formats are the skills' (`.agents/skills`),
what crosses between them `metadata-mappings`' (`packages/ffmeta/src/ffmeta`).

| Input, output      | The job                                                                                                                                    |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| metadata, metadata | read, converted, written in the output's format                                                                                            |
| media, metadata    | the media's global tags and chapters, as ffprobe reads them; a chapter's times from the file's start (`start_time`), as ffmpeg copies them |
| metadata, media    | refused: `a metadata file makes a metadata file: X`                                                                                        |

- **Formats.** `.ffmeta` is ffmetadata, `.cue` a cue sheet; a `.txt` input is
  ffmetadata when its first line begins `;FFMETADATA`, else Vorbis comments. A
  `.txt` output is `--preset ffmetadata` (the default; of a subtitle file, asked: else 3.16's text)
  or `vorbiscomment`.
  A `.ffmeta` or `.cue` output takes none: `--preset P: a .EXT output is FORMAT`;
  a `.txt` preset with a media output: `--preset P is for a .txt output`.
- **The file.** UTF-8 (a cue's BOM skipped): else `not UTF-8: FILE (byte N)`. A
  line the format refuses: `FILE:LINE: MESSAGE` (the readers', 6.6.3).
- **A cue sheet.** A chapter past a cue's last time (`999999:59:74`, MM:SS:FF's
  last) left out, noted. Written from media, its `FILE` names the input; from
  another metadata file, which names no media, the input's stem -- one no sheet holds refused,
  `the cue's FILE: no cue sheet holds 'NAME': name it, ffman meta --file` -- noted: `the
  cue's FILE: STEM, the media a metadata file does not name -- check it`. Read, one
  over several files is refused: its tracks are placed by the files'
  durations, which a metadata file does not hold.
- **Losses** are notes on stderr (`ffman: NOTE`): the conversion's, then the
  writer's -- what the output's format cannot hold.
- **Output.** The default `STEM.ffman.EXT` takes the input's extension (a file
  rewritten in ffman's form); `--in-place`, `-y`, the partial file and the
  printed path as 3.1. `--dry-run`: read, converted, its notes shown; nothing
  written.
- **Nothing else.** Any other option: `a metadata file is a job of its own: X
  cannot be added`.

### 3.10 `--metadata FILE` (New)

A metadata file's tags and chapters applied to a media output: `.ffmeta`,
`.txt` (ffmetadata or Vorbis comments, told by its first line) or `.cue`,
converted to ffmetadata (3.9's notes; a cue's last track ends with the media)
and given to ffmpeg as one more input. They **replace** the media's: its
global tags and chapters are the file's (`-map_metadata N -map_chapters N`,
ffmpeg's `copy_meta`), each stream's own tags kept. To merge, `meta` first:
`ffman meta -i film.mkv -o m.ffmeta`, edited, applied.

- In every flow that keeps metadata: a picture's (resize, effects, burned
  subtitles), `--add-subs`, `--preset youtube`.
- Alone: a job of its own, 3.11's -- a remux, the file's tags and chapters
  applied.
- Refused, each before any work: `--metadata takes a metadata file (.ffmeta,
  .txt, .cue): X`; `--metadata: a .EXT holds no tags or chapters` (a GIF, an
  image); `--metadata: a cue over N files describes N media`; in
  the metadata job, 3.9's `a metadata file is a job of its own`. Noted: `the
  file's stream sections: not applied -- each stream keeps its own tags`.

Its notes -- the file's conversion, its stream sections -- are told with the
job's others, after its refusals (F6): a refused job tells its refusal alone.

### 3.11 A container or a codec changed (New)

Another extension, `--video-codec`, `--audio-codec`, `--lossless` or
`--metadata`, with no size, effect or burned subtitles: a **remux** -- each
stream copied as it is unless a codec is asked for -- its data
streams too where the output holds them, else noted (but a timecode, which the muxer writes
from the picture's tag, and chapters' text, always written anew); the picture encoded, if so
asked, losslessly, as 3.3's; the sound as `--audio-codec` says. Its subtitles as
3.12's, its attachments as 3.3's; an attached picture (a cover) as 3.15's. The same extension with nothing asked is still `nothing to do`, but for a
subtitle file (3.16).

Whether the output holds each stream is **asked of ffmpeg** before any work:
the planned command, with `-t 0`, writes only the header (each encoder
opened), into a scratch file of the output's extension. A failure is told by
kind, retried alone: `a .EXT holds no CODEC video, the source's: --video-codec
to give one it holds` (`audio`: `--audio-codec`); an asked one, `--video-codec C: a .EXT
holds no C`; neither alone: `a .EXT holds not these streams together: MESSAGE`.
A data stream not held is noted, not refused; a render notes every one, and each picture after the first (New).
The picture's flow (resize, effects, burn) asks the same of its encoder. A GIF or an image
is a picture made anew, not a remux: `convert: a .EXT is a picture made anew:
give a size (-w, -H, -a) or an effect`.

### 3.12 Subtitle streams kept (New)

Each of the input's subtitle streams, in a video output (a remux, a resize,
effects, burned subtitles, `--preset youtube`), on its own: the first of these the output holds --
asked of ffmpeg as 3.11's, a trial each -- **copied as it is**, else converted
to `mov_text`, `webvtt`, `srt` or `ass`, in that order -- one answer a codec, the trial seeing no more of a stream. So
Matroska keeps SRT,
ASS and WebVTT as they are; the MP4 family takes `mov_text`, WebM `webvtt`. An
image subtitle passes the copy alone -- no conversion makes text of a picture
-- so it is kept where held. Each conversion noted (it loses what the target
cannot say: ASS's styles into `mov_text`): `subtitle track N (LANGUAGE,
TITLE): CODEC converted to TARGET`, an ASS or SSA into `mov_text`
or `webvtt` read by ffman first, as one attached is (New); each left out noted: `subtitle track N
(LANGUAGE, TITLE): CODEC -- a .EXT holds it neither as it is nor as text: left
out`. A SubRip or WebVTT file whose cues end before they begin is read without them, noted (New,
6.8.5). Attachments, in every video flow (`--add-subs` and `--preset
youtube` too): 3.3's family rule, its note.

### 3.13 Tags and chapters kept (New)

Every video or sound output keeps the input's tags and chapters (or
`--metadata`'s, 3.10), each as the output holds it:

- **Tags** the output holds not are told: the job's own mapping written into a
  header-only trial (3.11's) and read back, so `the tags K1, K2: a .EXT holds
  them not: left out` -- the MP4 family keeps iTunes' set (`movenc.c`'s
  `ilst`: title, artist, album, date, genre...), not `use_metadata_tags`'s
  `mdta`, which would drop iTunes' atoms for every tag (the owner's choice). A
  trial ffprobe cannot read back (Matroska and WebM hold any key) is
  taken as holding them all. A FLAC's is read, its names compared as ffmpeg
  renames Vorbis' (`DISCSUBTITLE` is `disc_subtitle`). An MP4's of sound alone is a
  second long: without a track, ffprobe reads few of its tags. An empty tag is no loss.
- **An Ogg's tags** (`.ogg`, `.oga`, `.ogv`, `.spx`, `.opus`), which ffmpeg reads as each
  stream's, are its sound's, then its picture's, the first of a name (covers apart; not the
  `DURATION` a remux from Matroska leaves): given to a file of another kind as its own by
  `-metadata`, but the encoder's, each stream's kept beside; `meta` reads them the same. Its
  language stays its stream's, noted where MP4 holds it not (`en`).
- **Tags into an Ogg**, whose streams' own ffmpeg keeps over the file's: `--metadata`'s go on
  each stream, in place of an Ogg's old ones (its language kept); the media's go on a lone stream; else, the trial's streams
  read back, those none holds are noted: `the tags K1: the .EXT's streams have their own: left
  out` (New).
- **Chapters** into Ogg (`.ogg`, `.oga`, `.ogv`, `.spx`, `.opus`) and FLAC,
  where ffmpeg's muxers write none (and its Opus one writes starts a second
  late), as `CHAPTERxxx` comments -- 6.6.3's converter, its notes -- by
  `-metadata`, ffmpeg's chapters off (`-map_chapters -1`). `encoder` is
  removed first: ffmpeg's dictionary moves its last entry into the slot of one
  replaced (`dict.c`), and the muxer replaces `encoder` -- else the last
  chapter's title would move ahead of its time, and be lost. A tag of a name they are written by
  (`CHAPTER001`) gives way, noted: `the tags CHAPTER001: the chapters are written by these names:
  left out` (New).
  The chapters a FLAC source holds are read from its own comment block,
  byte-exact (`media/flac.py`): ffmpeg reads a FLAC with a CUESHEET block merged
  with the block's tracks, titles lost; and a text export (`metaflac
  --export-tags-to`) cannot tell a value's line break from two comments.
  An end is noted only when it says more than the
  comments imply: the next one's start, exactly; the last one's, the media's
  end within a millisecond (ffmpeg rounds a comment's last end so).
  Each comment goes to `-metadata` raw, as ffmpeg takes it -- not the text
  form's escapes (a `\` doubled, a line break written `\n`). A FLAC's chapter
  comments malformed are read as ffmpeg reads them, noted: `the source's
  chapter comments: WHY: read as ffmpeg reads them` -- never a refusal of the
  job.
- **A source FLAC's CUESHEET block**, which ffmpeg drops, carried into a FLAC
  output by `metaflac` -- optional: asked only when ffman finds a block (its
  type, read from the file); not on `PATH`, `the source's CUESHEET block:
  metaflac not found: left out`, the job done -- never made from
  chapters (the owner's decision): a FLAC holding both the block and the
  comments reads back, in ffmpeg and mpv, as untitled chapters (`flacdec.c`
  makes the block's tracks chapters by track number; `avpriv_new_chapter`
  overwrites the comments' of the same id). With `--metadata`, whose chapters
  replace the source's: `the source's CUESHEET block: --metadata's chapters
  replace it: left out`. `metaflac` failing, the job is refused, its output
  unwritten: `metaflac failed (its message is above)`.

### 3.14 Attached metadata files (New)

Into Matroska an input's attachments are carried as they are (3.3's family
rule). Elsewhere -- where none is held (MP4 fails on them, WebM drops them) --
an attached metadata file (`.ffmeta`, `.txt`, `.cue`, by its filename) is
applied as `--metadata` would apply it (3.10: its tags and chapters replace
the media's), the first one that applies (tried in order); `--metadata` given, it wins. Noted: `the
attached NAME: its tags and chapters applied, in place of the media's` (told
with the job's other notes, after its refusals: F6); `the attached NAME: FIRST
applied already: left out`; `the attached NAME: WHY: left out` (WHY: the refusal reading it, or `ffmpeg
extracted none`) -- never a refusal of the job.

### 3.15 Cover art (New)

A cover -- a picture marked `attached_pic`, as MP4, FLAC, MP3 hold one and
ffmpeg reads a Matroska `cover.*` attachment -- kept in every video or sound
output (`--add-subs` too, its maps all but covers), the first one (others noted):

- **Into Matroska**, extracted (byte-exact) and attached as `cover.png` or
  `cover.jpg` -- `cover_land.*` wider than tall -- its mimetype set (Matroska's
  cover art: JPEG and PNG alone, its names case-sensitive; a
  Matroska muxer would write it as a video track). Another codec: noted, left
  out. Carried after the input's own attachments where those are carried
  (ffmpeg appends `-attach` after the mapped streams; Matroska asks the cover
  first -- only a Matroska input with a cover-as-track meets both).
- **Into MOV**: noted, left out -- MOV's muxer drops it without a word
  (measured).
- **Into FLAC, a picture not a cover**: not mapped, noted -- `flacenc.c` takes
  one and drops it at warning level (`not an attached picture. Ignoring`):
  `the picture (CODEC): a .flac holds covers alone: left out`. Asked for by
  `--video-codec`, refused before any work: `--video-codec CODEC: a .flac holds
  pictures as covers alone` (`--lossless` asks the sound too, which a FLAC holds:
  noted).
- **Elsewhere**: copied with `attached_pic`, after the pictures, if a header
  trial (3.11's) holds it; else noted (WebM, Ogg fail on one: measured).

Notes: `the cover (CODEC): WHY: left out`, WHY one of `a .EXT holds none`, `a
.mov drops it, its muxer silent`, `Matroska's covers are JPEG or PNG`, `ffmpeg
extracted none`; and `the cover: one kept, not two: left out`.

### 3.16 Subtitles converted (New, 6.8.4)

```
ffman convert -i talk.json -o talk.vtt [--subs-by chunk|word]
ffman convert -i talk.vtt -o talk.json [--subs-by chunk|word] [-p whisper-cli|whisperx]
```

A subtitle file into another: `convert`'s, as a metadata file is (3.9), no command of its own --
the extensions say the job, and `.srt` into `.vtt` or `.ass` was `convert`'s already, by ffmpeg,
which loses text there (`&` and `<` unescaped in WebVTT). Read and written by subverter
(`packages/subverter`), neither ffmpeg nor ffprobe needed.

| Input                                                           | Output                                                  | The job                                                               |
| --------------------------------------------------------------- | ------------------------------------------------------- | --------------------------------------------------------------------- |
| `.srt`, `.vtt`, `.ass`, `.ssa`, `.lrc`, `.csv`, `.tsv`, `.json` | `.srt`, `.vtt`, `.ass`, `.lrc`, `.csv`, `.tsv`, `.json` | read, converted, written in the output's format                       |
| one of them                                                     | `.txt`                                                  | its words without their times; with a `.txt`'s preset, its tags (3.9) |
| one of them                                                     | `.ssa`                                                  | refused: `an .ssa is read, never written: give an .ass output`        |
| `.txt`                                                          | one of them                                             | refused: `a .txt transcript has no timestamps; ...` (subverter's)     |
| `.srt`, `.vtt`, `.ass`, `.ssa`, `.lrc`                          | a metadata file but a `.txt`; a container               | as before: its tags (3.9); a remux, a track alone (3.11)              |
| `.csv`, `.tsv`, `.json`                                         | the same, or a `.txt` by its preset                     | refused, as before: `ffprobe cannot read: X`                          |
| a container                                                     | `.srt`, `.vtt`, `.ass`, `.ssa`, `.lrc`                  | as before, a remux (3.11): an only subtitle stream, by ffmpeg         |
| a container                                                     | `.csv`, `.tsv`, `.json`                                 | refused, as before: `a .EXT holds no ...` (3.11)                      |

| Option                    | Value                                                                                                   | Rule and message                                                                                           |
| ------------------------- | ------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `--subs-by M`             | `chunk` (a cue a sentence or so), `word`                                                                | `--subs-by must be chunk or word: X`; in any other job: `--subs-by needs subtitles converted to subtitles` |
| `-p/--preset whisper-cli` | a `.json` output's form, the default: whisper-cli's `-oj`, by word its `-ojf`                           | with any other output, or in any other job: `--preset P needs subtitles converted to a .json`              |
| `-p/--preset whisperx`    | a `.json` output's form: WhisperX's (OpenAI whisper's `segments`), its words where the input times them | the same                                                                                                   |

- `word`: each word timed too, the way the format's readers have -- SubRip, whisper's
  `--highlight_words` cues; WebVTT, timestamps; ASS, `\k`; LRC, Enhanced LRC's stamps; CSV and TSV,
  a row a word; JSON, whisper-cli's `-ojf` or WhisperX's `words`. Its text is the same as by chunk.
- `word` is refused where the input times no words, and into plain text: `no word timings to write
  as WebVTT by word: .srt times none`, `no word timings to write as plain text: it holds no time`.
- `chunk`: no word timed, those the input times noted: `6 word timings left out: written by chunk`.
- Without it: by chunk, but a text written into its own format is as it was, its words' marks too --
  but highlighted cues, read as one a sentence, are written so -- and WhisperX's JSON has its words.
- **A `.json` output** is the form its preset names, whatever the input's: a WhisperX's JSON
  rewritten stays one with `-p whisperx`.
- **Losses** are notes on stderr: the reader's, then the writer's.
- **Output.** As 3.9's: the default `STEM.ffman.EXT` takes the input's extension (a file rewritten
  in ffman's form; an `.ssa`'s refused, as above); `--in-place`, `-y`, the partial file, the
  printed path; `--dry-run` reads, converts and shows the notes, nothing written. UTF-8.
- **Refused** after its notes, where no cue is written: `no timed text found in: X`. `word`'s
  refusals come after the reader's.
- **Nothing else.** Any other option: `a subtitle file is a job of its own: X cannot be added`; a
  `.txt`'s preset: `--preset P is for a .txt output`.

## 4. `effects` (New)

```
ffman effects [video] [NAME]
```

Prints the catalogue, generated from the registry: each effect in stage order,
each parameter's range (read from its refusal's text) and what leaving it out
means. `NAME` shows one effect; `audio` arrives with the audio effects (phase
7). Refused: `unknown effect: X (see ffman effects)`, `effects: unexpected: …
(see ffman effects --help)`.

## 5. Environment (A)

| Variable               | Meaning                                                                                                                                                                                                                                                                                                                                                                                                                             |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FFMAN_FONTS_DIR`      | a fonts directory for libass, in place of ffman's own (IBM Plex Sans, the captions'; IBM Plex Mono Bold, the camcorder's stamp's: carried, 6.7.3) -- for a burn and the camcorder alike. Characters ffmpeg's filter syntax splits on: refused. Lacking it: the system's font in its place (its own Plex if installed -- rendered a little apart all the same -- else a substitute), noted; the captions' line widths then estimated |
| `FFMAN_NORMALIZE_HOME` | an `XDG_CONFIG_HOME` of ffmpeg-normalize presets (`ffmpeg-normalize/presets/NAME.json`), in place of ffman's own (carried in the package). Unset or empty: ffman's own                                                                                                                                                                                                                                                              |
| `OMP_NUM_THREADS`      | the processor count's minimum, as `nproc` reads it (even above the processors); `OMP_THREAD_LIMIT` its maximum. Without `nproc`, neither read: Python's count, which `PYTHON_CPU_COUNT` overrides                                                                                                                                                                                                                                   |
| `FFMAN_NO_FDK=1`       | a test hook: act as if `libfdk_aac` were absent                                                                                                                                                                                                                                                                                                                                                                                     |

## 6. Defaults that change in stage B

| Now (A)                                               | B                                                                                        |
| ----------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| video re-encodes losslessly in the source's codec     | D2's delivery default; `--lossless` keeps the old behaviour                              |
| one `--add-subs`; its language only from `--language` | several; the language also from the transcript (whisper JSON) or a `name.por.srt` suffix |
| `--video-codec` lists lossless encoders only          | delivery encoders with `--crf`                                                           |

## 7. Migration messages (D4)

| Old                                              | Message                                                                                                                                                                                                     |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ffman resize …`                                 | `resize is now: ffman convert …` (the same options)                                                                                                                                                         |
| `ffman overlay -i F --input-subs S …`            | `overlay is now: ffman convert -i F --burn-subs S …`                                                                                                                                                        |
| `ffman attach -i F --input-subs S [-l L] [-o O]` | `attach is now: ffman convert -i F --add-subs S [--language L] (-o O \| --in-place)`                                                                                                                        |
| `--input-video`, `--input-media`                 | `X is now --input`                                                                                                                                                                                          |
| `--input-subs`                                   | `--input-subs is now --burn-subs (burn in) or --add-subs (a track)`                                                                                                                                         |
| each old effect flag                             | `--X is now --vfx X`, then the form its values take, from the effects registry: `(a value: --vfx X:VALUE)`, or camcorder's `(its values: --vfx camcorder:date=D,time=T)`; none for an effect without values |
| `--date`, `--time`                               | `--date and --time are now parameters: --vfx camcorder:date=D,time=T`                                                                                                                                       |
| `-l`                                             | `-l is now --language`                                                                                                                                                                                      |

## 8. `meta` (New, 6.6)

```
ffman meta [-i FILE] (-o FILE | -o - | --in-place) [TAG EDITS] [CHAPTER EDITS] [CUE EDITS] [-p P] [-y] [--dry-run]
```

A metadata file written or edited (`docs/ffman-phase6.md` 6.6.4): read as
`convert` reads one (3.9; a media file's tags and chapters too), converted to
the output's format, edited, written. Without `-i`, an empty one; `-o` is then
required: `meta: --output is required without --input`. The output, `-p`,
`-y`, `--in-place`, `--dry-run` and the notes as 3.9.

**Keys** are ffmpeg's generic ones (`avformat.h`: `title`, `artist`, `album`,
`album_artist`, `date`, `genre`, `track`, `disc`, `comment`, `composer`...),
any case, or Vorbis' own (`ALBUMARTIST`, `TRACKNUMBER`, `DISCNUMBER`,
`DISCSUBTITLE`, `DESCRIPTION`: the `comment`, but in ffmetadata, where
`description` is a key of its own). Each is written in the output's spelling, from the field table
the converter maps by (`packages/ffmeta/src/ffmeta/fields.py`): ffmetadata's generic key,
Vorbis' name (its own, else upper case), a cue's command. Another key is
written as given -- a cue has none: `--set K: a cue sheet holds no K (it
holds: FIELDS)`.

**Edits** say what the result holds, so their order on the line is none of
theirs: `--clear` (every tag), then `--unset K` (each value of K; a K the
input holds none of, or a cue cannot hold, is nothing to remove), `--set K=V`
(K's one value, where K stood, else last), `--add K=V` (one more value: Vorbis
keeps both; ffmetadata joins them with `;`, noted). What goes is removed in the
input's words, before converting, so nothing removed is noted lost; what comes
is added in the output's.

**Refused**, each before any work: `--set needs KEY=VALUE: X` (no `=`, or an
empty key; `--add` alike); `--unset needs a KEY`; `--set K twice: --add gives
another value` (as the output's format compares keys); `--set K and --unset K contradict` (`--add` alike; by the output's keys too: a `.txt`'s `comment` is its `DESCRIPTION`); `--set K: a
cue sheet holds no K (it holds: FIELDS)`; `--add K: a cue sheet holds one K`;
`--in-place and --output exclude each other`; `meta: --output is required
without --input`; `unknown preset: X (ffmetadata, vorbiscomment)`; `meta writes
a metadata file (.ffmeta, .txt, .cue): X`; a preset as 3.9's. A value the
format cannot hold is the writer's to note (3.9).

**Chapters** (in a cue sheet, a track). A **time** is `SECONDS`, `M:SS` or
`H:MM:SS`, each with an optional `.FRACTION`, or `FRAMESf` (1/75 s): exact;
never `MM:SS:FF`, which would read as `H:MM:SS`. Else `a time is SECONDS, M:SS
or H:MM:SS (each with a .fraction) or FRAMESf: X`. **N** is the input's chapter
N, from 1.

- `--clear-chapters` (every chapter), `--drop-chapter N`, `--retitle N=TITLE`
  (`--chapter-set N:title=TITLE`), `--chapter-set N:K=V` (K as a tag's: a cue's
  track holds `title`, `performer`, `ISRC`, its gains) -- in the input's words,
  before converting, so N is always the input's.
- `--chapter TIME[..END][=TITLE]`: one more, in time order, in the output's
  words. In a cue: a track at the nearest frame (noted when moved), its end
  left out (noted: a track ends where the next starts); the tracks numbered
  again, track 1 holding the time before it (`INDEX 00` at 0, the convention
  convert writes); a new cue's `FILE` the output's stem, noted.
- **Refused:** `a chapter number is 1, 2, 3...: X`; `--retitle needs
  N=TITLE: X`; `--chapter-set needs N:KEY=VALUE: X`; `chapter N: the input has
  M chapters` (any N an edit names past them); `--drop-chapter N and --retitle
  N contradict` (`--chapter-set` alike); `chapter N's K set twice` (by
  `--retitle` or `--chapter-set`; in Vorbis, `NAME` is the title);
  `--clear-chapters and --drop-chapter N contradict` (each edit of an input
  chapter alike); `--chapter-set N:K: a cue's track holds no K (it holds:
  FIELDS)`; `--chapter X: its end before its start`; in a cue, `--chapter T:
  inside track N (its INDEX II at frame F)` and `--chapter T: a cue over N
  files: which one the track is in cannot be told`; `--chapter T: past a cue's
  last time (999999:59:74)`; `--chapter X: a cue sheet holds tracks 01-99`.
- The first track dropped, the next holds the time before it (`INDEX 00` at 0).

**A cue sheet's own.** Its `CATALOG` is `--set barcode=EAN` and a track's ISRC
`--chapter-set N:ISRC=CODE` (the field table's): for a cue, each is refused
unless well formed -- `--set barcode: a cue's CATALOG is 13 digits: X`,
`--chapter-set N:ISRC: a cue's ISRC is CCOOOYYSSSSS (12): X` -- where a
conversion's writer notes and leaves one out (3.9).

- `--flags N=FLAGS` (`DCP`, `4CH`, `PRE`, `SCMS`, comma-separated, any case;
  empty: none) and `--pregap N=TIME` (track N's `INDEX 00`, the pregap in the
  file -- not `PREGAP`, silence it has not; empty: none): a cue's tracks, so
  its input a cue sheet, N its track N, applied before converting as the
  other edits of N.
- `--file NAME`: the media its one `FILE` names (`WAVE`), the stem's guess
  (3.9) and its note replaced.
- **Refused:** `--flags needs N=FLAGS: X` (`--pregap`: `N=TIME`); `FLAGS are
  DCP, 4CH, PRE, SCMS, each once: X`; `--flags N twice` (`--pregap` alike);
  `--drop-chapter N and --flags N contradict` (`--pregap` alike; with
  `--clear-chapters` alike); `--flags edits a cue's tracks: the input is
  FORMAT` (`--pregap` alike); `--file names a cue's media: the output is
  FORMAT`; `--file: a cue over N files names N`; `--file: a cue's FILE name has no line
  break, NUL or byte not UTF-8, nor -- a quote in it, or a final '\' -- a quote first or a
  space at either end: X`; `--pregap N=T: after its
  INDEX 01 (frame F)`; `--pregap N=T: inside track M (its INDEX II at frame
  F)`.

**`-o -`**: the result to stdout -- inspection, pipes. Its format: `-p`'s
(`ffmetadata`, `vorbiscomment` or `cue`, this one stdout's alone), else the
input's if a metadata file, else ffmetadata. No partial file, no path printed,
`-y` moot; the notes on stderr, so stdout is the text alone, in UTF-8 whatever the
locale (as a metadata file); an empty result
prints nothing (a pipe takes it: no "nothing to write"); `--dry-run` prints
nothing. A new cue's `FILE` there, the edits naming none, is `media`, noted.
Refused: `--preset cue: a .txt output is ffmetadata or Vorbis comments`;
`unknown preset: X (ffmetadata, vorbiscomment, cue)`. To a file, an empty result is
refused: `nothing to write: no tag or chapter of SOURCE is one TARGET holds`.
