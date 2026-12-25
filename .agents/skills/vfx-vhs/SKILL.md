---
name: vfx-vhs
description: The VHS look (a home video played back from an NTSC tape and digitised) made with ffmpeg (gblur, chromashift, noise, blend) and ffman (--vfx vhs) - the tape's bandwidth in lines and MHz turned into blur sigmas for any resolution and pixel shape, why colour is softer than detail and lags right and down, how strong and how fine tape noise is (43 dB, 40 dB) and how to add it without washing out blacks and full colours, what head switching at the foot of the picture is, and which popular VHS effects (scanlines, RGB split, rolling static, tracking bars) are not a good tape's. Use this whenever making, tuning, checking or explaining a VHS, videotape, camcorder-footage, analog, retro 80s or 90s home-video filter, when such a filter looks different at 1080p and 4K, is too blurry, too noisy, has pale colours, a green or black fringe around transparent parts, or loses 10-bit depth, or when working on ffman's vhs - even when the request only says "make it look like an old tape".
---

# VHS

What a tape does to a picture, NTSC at standard play: it loses detail, far more of the colour than of
the light; it adds noise; its two heads change over near the foot of the picture. Everything else is
the camera's, the television's or a fault's.

What is said of ffmpeg and ffman is measured on ffmpeg 9.0.2:
[scripts/measure.py](scripts/measure.py) runs the command below as written, measures it and ffman's, and
fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter that
imports ffman; it needs numpy).

## The figures

| What                  | Figure                                | From                                                                                                                                                                                                    |
| --------------------- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Light, across         | -3 dB at 2 MHz, chosen                | Beeching, *Domestic Videocassette Recorders*, p. 32, of PAL's: a recorder's 2 MHz at -3 dB, its edges then sharpened to look like 3 MHz (-10 dB); and see below                                         |
| Colour, across        | -3 dB at 0.4 MHz, chosen              | between the 0.5 MHz either side of its carrier that is recorded (SMPTE 32M-1998, p. 11) and the 0.35 a patent gives the band of home S-VHS (US 5,465,158)                                               |
| Colour, down          | the mean of two lines of a field      | the comb filter that cancels the next track's colour: soft, and half a line of the field lower. Worked from PAL's, of twice the delay and a line lower (US 4,510,530)                                   |
| Noise under the light | 43 dB                                 | makers' data sheets, 40 to 45 dB: NTSC's Panasonic PV-1200 (40), JVC HR-S4700U and Hitachi VT-M281A (45), PAL's Panasonic AG-500 and Aiwa HV-GX910 (43); only JVC's names its meter, none its weighting |
| Head switching        | 5 to 8 lines before the vertical sync | IEC 774-1:1994, 5.5.2; 6.5 is the middle, and the last 3 are blank (Sencore, Tech Tip 108): 3.5 lines of each field, 7 of 480                                                                           |
| A line's picture      | 52.856 µs                             | SMPTE 170M-2004, table 2: 63.556 less 1.5 and 9.2                                                                                                                                                       |

**"240 lines" and "3 MHz"** are the same claim (2 × 52.856 × 3 × 3/4 = 238 lines a picture height), and
lines are counted to the last still told apart, where little is left: the -3 dB point lies below. How
far, the sources differ: Beeching's 2 MHz is the one figure found; Matthewson (*An Introduction to
Video*) has most home machines "pushed to resolve 3MHz"; Goodman's textbook shows a well-set
NTSC one flat to 3 MHz on a scope. So 2 is a choice, of a plain machine unsharpened: raise it for a good one.

**Chosen, no source found**: the colour's noise (40 dB; US 5,465,158 tells some 45, of S-VHS), and its
lag of a 240th of a line to the right (0.22 µs; a machine's own, by its delay line's setting).

**From one capture** (AV Artifact Atlas, *Head switching noise*, a Sony SLV-779HF), measured on its image:
below the switch the picture jumps right by 76, 50, then 34 samples of 13.5 MHz, about a third less each
line of the field. Other machines jump otherwise.

## Into pixels

A line plays in 52.856 µs across four thirds of the picture's height, so 1 MHz is 39.64 cycles a picture
height, at any resolution. A Gaussian is at -3 dB at `f` cycles a height with `sigma = 0.1325 × height / f`:

|                | Cycles a height                  | sigma                                                                                                                                                                 | At 1080 |
| -------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| Light, across  | -3 dB at 2 MHz, chosen           | Beeching, *Domestic Videocassette Recorders*, p. 32, of PAL's: a recorder's 2 MHz at -3 dB, its edges then sharpened to look like 3 MHz (-10 dB); and see below       |         |
| Light, down    | 240                              | height / 1811                                                                                                                                                         | 0.60    |
| Colour, across | -3 dB at 0.4 MHz, chosen         | between the 0.5 MHz either side of its carrier that is recorded (SMPTE 32M-1998, p. 11) and the 0.35 a patent gives the band of home S-VHS (US 5,465,158)             |         |
| Colour, down   | the mean of two lines of a field | the comb filter that cancels the next track's colour: soft, and half a line of the field lower. Worked from PAL's, of twice the delay and a line lower (US 4,510,530) |         |

- **By the height, never the width**: a 16:9 picture is a wider tape's, not a finer one's.
- Pixels that are not square: divide the sigma across, and every shift, by their shape (`sar`).
- gblur takes `steps=6`: its default of 1 is no Gaussian. Even so its response is `(1 + s²/6 (1 - cos
  w))^-6` at `w` radians a pixel, a little weaker than a Gaussian's for a small sigma: solved for -3 dB, 1.85
  and 0.66 in place of 1.81 and 0.60.

## Building it

At 1080 lines, square pixels:

```sh
ffmpeg -i in.mp4 -filter_complex "scale=out_range=tv,format=yuv444p16le,split[p][n];
[n]format=yuv444p,lutyuv=y=128:u=128:v=128,noise=alls=99:allf=t+u,format=yuv444p16le,
gblur=1.14:6:1:0.66,gblur=9.16:6:6:2.43,
lutyuv=y='32768+(val-32768)*0.144':u='32768+(val-32768)*1.26':v='32768+(val-32768)*1.26'[noise];
[p]gblur=1.85:6:1:0.66,gblur=9.16:6:6:2.43,chromashift=cbh=6:crh=6:cbv=2:crv=2[tape];
[tape][noise]blend=all_mode=grainmerge,format=yuv420p" -c:a copy out.mp4
```

- **The noise is made apart**, on a grey, then added. Drawn on the picture it is cut off at the ends of the
  scale, and what is left is all on one side: with the strength the colour needs at 2160 lines, a full
  red (`Cr` 240) comes out at about 197.
- **It is softened as the tape softens**, or it is digital snow. Demodulated noise rises with frequency; past
  the tape's de-emphasis and its 2 MHz it is as fine as an even noise to 3.3 MHz: the light's `1.14`.
- **Then made as strong as it should be**: 43 dB under 219 steps is 1.55 of them, 40 dB under 224 is 2.24. A
  blur leaves less of it the wider it is: a noise tuned at one size is wrong at another. 1.14 and 9.16
  leave 0.38 and 0.062.
- 16 bits for the picture; `noise` takes 8 or 16, not 10.
- `noise` draws each row from one table of 5120 numbers, whose mean is not quite none: a tint of up to
  a step at 1080. ffman takes four, less themselves a quarter of the picture away.

## Transparent pictures

- Weigh the colours by the alpha first (`premultiply=inplace=1`), and blur the alpha with them, then
  `unpremultiply`: else what is hidden under a clear part bleeds into the edge.
- Twice over: the light with an alpha blurred as it is (`planes=9`), the colour with one blurred as it is
  (`planes=14`), then joined (`mergeplanes`), the alpha the light's. By the light's alone the colour is
  grey for some 20 pixels within an edge, at 1080 lines.
- `chromashift` leaves the alpha unwritten: the picture comes out wholly clear. Shift the colours without
  it, and set the alpha back.
- `vstack` and `mergeplanes` drop an image's ICC profile and a video's primaries' and transfer's names; `blend` keeps
  its first input's.

## Mistakes

- **Scanlines, a curved screen, a glow**: the television's (`crt`).
- **Red and blue split apart**: a lens's, or a misaligned projector's. A tape has no red and blue to split: it
  keeps the light and one colour signal, which moves as one.
- **White bars rolling through, a picture torn across**: a tape played off its track, or damaged. A short
  loss (5 to 25 µs, US 5,089,916) is filled with the line above by the machine.
- **A new jump of the foot each frame**: only a bad tape's "bounces up and down" (AV Artifact Atlas).
- **Interlaced combing**: a capture's, left undone.

## ffman's

`--vfx vhs` (`effects/vhs.py`), no value: the tape above, with the head switching, at any size, pixel
shape, depth and range. After the camcorder's stamp, which was recorded with the picture; before
the subtitles, the dither and the CRT.

Left out: the flutter of the lines (no source found gives it), dropouts, and the overshoot at an edge
that a machine's sharpening makes. PAL's figures are others.
