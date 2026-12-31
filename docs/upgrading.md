# At a nixpkgs bump

ffman holds to behaviour of the tools nixpkgs pins -- whisper-cli's, OpenAI whisper's and WhisperX's
outputs, ffmpeg's filters and encoders, libass, mpv's defaults -- each read in its source or
measured, then held by the suite. `flake.lock` holds nixpkgs alone, on the
rolling `nixos-unstable`: `nix flake update` moves it. nixos-config's `ffsuite` input follows its
own nixpkgs: on another rev it builds ffman on tools the suite never ran, and on another ffmpeg the
suite there refuses (the conftests' pins), so take the same rev there -- or here,
`nix flake lock --override-input nixpkgs github:NixOS/nixpkgs/<its rev>`. At every bump, re-check
these, then run the checks: `nix flake check` (the suite, the matrix, the installed binary, on each
Python). nixos-config builds the same checks on its own channel, the system's Python alone and
`pins` left out (its run-book 11.49), and takes ffsuite's changes by `nix flake update ffsuite`.
Moved from that run-book; nixos-config's own couplings stay there.

1. whisper-cli still prints a leading space and has no option to drop it, `-ojf` still turns on
   token timestamps, and `t_dtw` is still a token's end, in 10 ms units (`cli.cpp`, `whisper.cpp`).
2. the `-ojf` layout (`transcription[].tokens[]` with `offsets` and `t_dtw`, `[_…]` special
   tokens) and the CSV header with an optional `speaker` column.
3. SVT-AV1 still lacks 4:4:4 (else AVIF could move to it) and libaom `-crf 0 -auto-alt-ref 0`
   is still lossless, on moving pictures at 10 bits (`tests/suite/test_render_keeps.py`).
4. `oxipng -o max` exists in the pinned oxipng (10.x).
5. `yuvj444p` is still accepted by the mjpeg encoder.
6. libass `fontsdir` still non-recursive, and the pinned IBM Plex Sans still ships `.otf`.
7. x264 still embeds its settings string, which the suite reads.
8. colour tags: 8.1.2 ignored `-color_primaries`/`-color_trc` as encoder options, so `convert`
   tags frames with `setparams` -- keep that even if a release honours the options again, since
   it works on both.
9. `-enc_time_base:v demux` and `-movflags negative_cts_offsets` still exist (the former needs
   ffmpeg >= 7), and ffprobe still reports rotation in `side_data_list[].rotation`.
10. `overlay`'s default format is still yuv420 (why the blur path sets `format=auto`).
11. a `-ojf` segment's token offsets still lie inside its own window (the DTW fallback relies on
    it), and `t_dtw` is still -1 without `--dtw`.
12. WhisperX is not pinned by this flake -- when its writers (`utils.py`: srt/vtt/tsv/json,
    `--highlight_words`) or alignment (`alignment.py`: omitted times, nearest interpolation)
    change, regenerate the `wx*` fixtures with its own writers. Its `WriteTSV`, OpenAI whisper's
    too, still writes three columns, a text's tabs made spaces and its line breaks kept: subverter
    reads a broken text back by it (`readers/table.py`).
13. whisper-cli JSON still names the language in `result.language` (the no-space-script rule
    reads it).
14. mpv's sub_style_conf defaults (sub/osd.c) and its 720-line canvas -- ffman's plain style
    copies them -- and cropdetect's log line (y1/y2) and options round/reset/skip, and that it takes none with an
    alpha but as RGB (`burn.py`, `detection_chain`); lut's formats, no transparent YUV of 9 to 12 bits
    (`source.py`, `drawn_whole`).
15. gblur's sigma is still the Gaussian's standard deviation in pixels, to 1024, and steps still
    runs 1-6 (the blur, the bar blur, halation and VHS use steps=6, or several of 3;
    `ffmpeg -h filter=gblur`), and its floats still overflow past sigma 113 at 6 for PQ's peak
    (`graph/light.py`: 100): `python3 .agents/skills/vfx-blur/scripts/measure.py` measures it.
    zscale still weighs a frame's colours by its alpha unless its `alpha_mode` says so, and drops an
    ICC profile, as mergeplanes does.
16. `-noaccurate_seek` still starts at the keyframe before -ss, and a raw stream still yields no
    frames after `-ss 0` (`subs/layout.py` samples it unseeked).
17. palettegen still reserves a transparency slot by default; negate is still 255-v whatever the
    range, lut's `negval` still by the format's name, and both still take the formats
    `effects/invert.py` names (a test asks):
    `python3 .agents/skills/vfx-invert/scripts/measure.py` measures them; gblur still
    one sigma for all planes; zscale still resizes floats, evenly from the centre, its
    `bicubic` still Catmull-Rom's, and blend still keeps its first input's SAR and frames, and a plane's own opacity and
    expression: `python3 .agents/skills/vfx-chromatic-aberration/scripts/measure.py` and `vfx-halation`'s,
    with gblur's `planes`, measure it; -enc_time_base demux still
    fails on split-and-merged graphs.
18. noise's uniform mode still adds RAND_N(s) - s/2 (odd s unbiased), chromashift still reads
    y - offset (positive: down), and swscale still dithers when it reduces bit depth.
19. geq's float output is still not clamped (an HDR mosaic's light goes past 1; this list said it
    was, to [0, 1]: no release since 5.1, the first with floats, does), its `psum` still a sum in doubles that goes on mirrored past the edge, and
    pixelize still takes no floats, a block of 1024 at most, `mode=max`:
    `python3 .agents/skills/vfx-pixelate/scripts/measure.py` measures them.
20. MAX_AUTO_THREADS still 16 in libavcodec and libavutil (else `media/run.py`'s threshold
    moves); ffv1enc still starts at 2x2 slices; vp9_set_row_mt still needs GOOD in one pass.
21. gblur's steps still 1-6 (6 the most accurate); gblur's vector code still breaks on
    small pictures (`outpaced`: else drop it; `.agents/skills/vfx-blur/scripts/measure.py` shows it); ffmpeg's
    pixel formats, a test's (`graph/source.py`); color_transfer still 'iec61966-2-1' for sRGB in ffprobe.
22. the dependency groups' pins and uv's `required-version` (`pyproject.toml`) set to the new
    nixpkgs' versions, then `uv lock`: the `pins` check names each one left behind. A new
    pytest's strictness options are on (`strict = true`): a new failure, even before
    collection, may be one.
23. the images, which no check builds: `nix build .#image.stream && ./result | docker load` (the
    FDK ffmpeg, from source), then a conversion in it (ffman's README); `.#image-free`, by
    `image.yml` run by hand (built and run on both architectures, nothing pushed).
24. ffmpeg's or FLAC's version moved: the conftests hold both (their pin checks); the `ffmpeg`
    marker's text and the documents name them (`git grep -niE '9\.0\.2|ffmpeg 9|flac 1\.5'`); the
    skills' tables were measured on them, and ffmeta's tests read them as oracles -- re-measure
    each (`.agents/skills/*/scripts/`), the old ffmpeg's output beside the new. Its generic keys'
    Vorbis names (`fields.RENAMED`) are held to the pin by `test_metaflac.py`.
25. ffmpeg's `whisper` filter's `format=json` still one `av_asprintf` a segment,
    `{"start":S,"end":E,"text":"T"}` and an LF, `S` and `E` by `PRId64`, the text unescaped -- 9.1's `,"language":"L"` after it, its successor's text escaped too, both read
    (`af_whisper.c`): subverter reads it by that form (`readers/whisper_filter.py`). Since 9,
    `max_len` splits a segment at words alone (`split_on_word`).
26. OpenAI whisper's JSON still holds the result's top-level `text`, and WhisperX's none: subverter
    names each by it (`readers/whisper.py`). OpenAI whisper is not pinned either: when its
    writers change, write the `openai*` fixtures' results again with them.
27. WhisperX's `utils.py` still joins a `ja` or `zh` cue of a gap between words by nothing and a
    highlighted one by spaces, its `[speaker]: ` before both, its line breaks between words alone
    (`--max_line_width`), and OpenAI whisper's `--max_words_per_line 1` still writes no gap's cue:
    subverter reads highlighted cues by them (`readers/cues.py`).
28. whisper-cli's SubRip still writes `(speaker 0)` before its text and WhisperX's `[SPEAKER_00]: `,
    and WhisperX's no cue of no word: subverter reads a JSON's or CSV's speaker so
    (`readers/whisper.py`, `readers/table.py`).
29. WhisperX's `utils.py` still writes a word it left untimed (no `start`) in each highlighted cue's
    text, its words joined by spaces, underlined in none: subverter reads it as an untimed word
    (`readers/cues.py`, `_words`).
30. ffmpeg's subtitle decoder check (`libavcodec/decode.c`, `utf8_check`) still rejects `U+FFFE`
    (`0xFFFE`), dropping the cue or failing the job: ffman replaces `U+FFFE` with `U+FFFD`, noted
    (`subs/ingest.py`, `_noncharacters` and `passed`).
31. nixpkgs' `python3` reached 3.15: the default Python, named by hand while it is ahead of it, is
    `python3Packages` again (`nix/packages.nix`, `nix/shell.nix`; `nix/checks.nix`: `pins`, and
    `py315` without `untested315`).
32. ffmpeg's subrip decoder still writes the blocks `subverter.markup.overridden` does
    (`htmlsubtitles.c`: a `<font>`'s attributes, its stack), and libass still reads tags and styles
    as `subverter/styled/ass.py` (`ass_parse.c`: the tags' order, `\b`'s weights, `\fs+N`, an SSA's
    alignments): `test_subverter_drawn.py` draws both by the pins, and fails where they part.
33. ffmpeg's image2 demuxer still takes a name's `%d`, or `%` before a glob's mark, for a pattern
    (`img2dec.c`, `is_glob`; `utils.c`, `av_get_frame_filename2`), and `concat:file:NAME|` still
    opens it by its content (`media/paths.py`).
34. what ffman steps around in ffmpeg 9.0.2, dropped once it is mended: swscale still loses rows
    from a deep `gbrap` to the `gbrp` of its depth and back (`ff_copyPlane`: `graph/source.py`'s
    `PACKED`); what codec holds an alpha (`plan/encode.py`, `holds_alpha`); mergeplanes still drops
    the primaries' and transfer's names (`tagged`); the `ass` filter's `alpha` still thins an opaque picture's; `unpremultiply` still lets a
    frame through that is called straight, and gives its two inputs one mode (`graph/script.py`, `_SEEN`: ffmpeg
    puts an `auto_premultiply_dynamic` in where two modes meet, `-v verbose` tells); swscale's
    RGB to a deep grey is still a 256th too light, and dithers (`grey`).
35. the MPEG-4 encoder still takes a `-g` past 600 only with `-strict experimental`, scdet still
    scores of 100, 10 a cut, the `noise` bitstream filter still drops by `n`, and ffmpeg's
    expressions still nest 100 deep (`libavutil/eval.c`, `MAX_DEPTH`):
    `python3 .agents/skills/vfx-datamosh/scripts/measure.py` measures them.
36. ffprobe still tells 25 frames a second of a raw H.264 at any rate, and twice its own as
    `r_frame_rate` (a raw HEVC's: its own) (`jobs/convert/passes.py`, `_length`), and gives an iPhone's date as
    `com.apple.quicktime.creationdate` (`mov.c`):
    `python3 .agents/skills/vfx-camcorder/scripts/measure.py` measures them.
37. for `--vfx vhs` (`effects/vhs.py`): gblur's response is still `(1 + s^2/n (1 - cos w))^-n` for `n`
    steps, by which its sigmas and its noise's strength are solved; `noise` still draws each row from one
    table of 5120 a component and takes 8 and 16 bits alone (`vf_noise.c`); chromashift still leaves an
    alpha unwritten (`vf_chromashift.c`: `_softened` steps around it), and `vstack`
    still drops the profile and the primaries' and transfer's names:
    `python3 .agents/skills/vfx-vhs/scripts/measure.py` measures the first and the third, and
    `test_tapes.py` the outcome of each. swscale still makes a full range's 8 bits limited ones of
    16 a 256th dark: else `build` could be of one range.
38. for `--vfx dither` (`effects/dither.py`, `graph/palette.py`): paletteuse still takes the nearest colour in
    Oklab, its codes read as sRGB, and leaves pixels undithered with `dither=none`; palettegen still counts a
    clear pixel, else `seen` could go; geq's `alphasum` still fails from a colour's plane; metadata's `less`
    is still at most; `lutrgb` still gives a planar RGB of
    16 bits no more than 65280 (`vf_lut.c`: else `lut2` would be a choice, not a need): `python3 .agents/skills/vfx-dither/scripts/measure.py`
    measures the clear pixels, `alphasum` and the white; `test_dithers.py`
    holds the `less`, and palettegen's rounding of a colour (`_OFF`).
39. what a script over a transparent picture holds to (`graph/script.py`): `ass` still covers a halved colour by the
    mean of its pixels' cover (`drawutils.c`, `ff_blend_mask`), swscale still makes of two pixels by `area` their
    mean, but of a side's only two not (`_paired`), and `unpremultiply` still leaves as it is what it is to
    divide by 0 or by all (`vf_premultiply.c`): `test_scripts.py` measures each. libjxl's
    and exr's are still the only decoders that say `AVALPHA_MODE_PREMULTIPLIED` (`graph/source.py`, `_MULTIPLIED`).
40. for `--vfx crt` (`effects/crt.py`): zimg's 1 is still 100 nits of PQ's and HLG's light, its white 2.03
    (`graph/light.py`, `white`, `most`); `blend`'s `addition` still gives floats no more than 1 (`blend_modes.c`: else
    the peak's gain could go), exposure still at most 3 stops, swscale still makes a float 8 bits through 16, taking its
    256th (`_placed`), a second input of one frame is still held under the first's, and `geq` still takes the format of
    what follows: `python3 .agents/skills/vfx-crt/scripts/measure.py` measures the zscale, `blend`, swscale and `geq`,
    and `test_crt.py` the outcome.
41. what an AVIF or a HEIC put together holds to (`media/heif.py`, `graph/still.py`): ffmpeg still gives each item a
    stream and a grid a group, their ids the items' numbers, the items before a sequence's tracks (`mov.c`), and
    ffprobe a tile's `stream_index` within its group; says nothing of `auxl`, `prem` or `clap`'s order, else the boxes
    need not be read; still turns a grid's tiles and the grid, and loses its profile (`ffmpeg_demux.c`,
    `istg_parse_tile_grid`), else `0:g:0` would do; passes over a grid's `nclx` and gives its
    EXIF to the group alone; swscale still leaves a limited grey's codes as they are; xstack still drops a frame's profile and colours; there is still no
    `yuva420p12`; and `pad` still takes no big-endian format, nor `rgba64` (`drawutils.c`: `graph/source.py`,
    `padded`): `test_heif.py` and `test_images.py` measure the outcome.
42. `overlay` over an alpha (`graph/resize.py`, `_weighed`): still reads one of 10 bits into a byte (`uint8_t alpha_d`),
    still composes a slice's alpha while its neighbour's 4:2:0 colours read it, and still holds no RGB past 8 bits
    (`vf_overlay.c`); else it would do for every picture. `maskedmerge` still weighs its inputs whatever their alpha
    mode, once they are called alike.
43. what swscale widens short of white, or halves off (`graph/source.py`, `widened`; `graph/resize.py`, `_widening`): a
    deep grey straight to `gbrp16le`, an 8-bit YUV's alpha to `gbrap16le` or to 4:4:4 of 16 bits at once; a chroma
    repeated (`neighbor`) and averaged (`area+accurate_rnd`) is still what it was; `gbrap10le` to `gbrap16le` still
    needs `rgba64le` between; `gbrp16le` to `gray16le` a 256th too light. `test_images.py` (as it was between blurred bars,
    a deep grey's codes, each alpha) measures them.
44. the matrices `ass` cannot draw in, and swscale not scale (`graph/source.py`, `_UNDRAWN`, `_UNSCALED`): `ass` still
    refuses those without weights (`drawutils.c`, `ff_draw_init2`; `csp.c`), and still
    draws `bt2020c` as `bt2020nc`; swscale still refuses them and `ycgco` whatever it is asked (`format.c`,
    `sws_test_colorspace`): one it learns leaves its list, and one with true RGB the refusal of the effects.
    `mergeplanes` still drops a frame's side data, and `pad` the last column of an odd side whose colours are halved,
    else `_repeated` could be a pad: `test_undrawn.py` measures the outcome.
