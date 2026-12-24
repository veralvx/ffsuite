---
name: vfx-invert
description: Inverting the colours (negative, negate) of a picture or a video right with ffmpeg and ffman (--vfx invert) - what an inversion is in CSS, GIMP and Photoshop, why it takes the code and not the light, the exact inverse on Y'CbCr in limited and full range, HDR (PQ, HLG) about white instead of 10,000 nits, alpha, and ffmpeg's negate, lut, lutyuv and negval by their source - the range each assumes, the washed-out black, the chroma off by one, the loss through RGB and 4:2:0. Also why it does not develop a scanned film negative, and what a "smart" inversion or dark mode is. Use this whenever inverting or negating video or images with ffmpeg, writing or fixing a negate or lut filtergraph, explaining an inversion that is grey, tinted, blinding or not undone by a second one, turning film negatives to positives, or working on ffman's invert - even when the request only says "negative", "x-ray look" or "dark mode this recording".
---

# An inversion

Each colour's code becomes white's less it: `1 - v`, on red, green and blue. What is said here of a
filter or a program is read in its source (ffmpeg n9.0.2, GEGL, Chromium, KWin) or measured on
ffmpeg 9.0.2; [scripts/measure.py](scripts/measure.py) measures the figures of ffmpeg and ffman
again and fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an
interpreter that imports ffman; it needs numpy).

## Of the code, not of the light

CSS's `invert()` "inverts the samples in the input image", in sRGB as coded (Filter Effects 1);
Chromium computes `1 - v`, Photoshop 255 less the value, GIMP's Invert `1.0 - x` on perceptual
values. The alpha is left alone by all. A middle grey, 128, then stays one: 127. In linear light it
would be 229, near white: GIMP has that too, as Linear Invert, for the light's own arithmetic. For a
look, take the code.

A second inversion gives the picture back. One that does not has lost something on the way: a wrong
range, or a trip through RGB.

## On Y'CbCr: no RGB needed

The luma's weights sum to 1, so `1 - R`, `1 - G`, `1 - B` are exactly `1 - Y`, `-Cb`, `-Cr`: the
luma mirrored between black and white, the chroma about its centre. Of `n` bits, by H.273's codes:

| Range   | Luma              | Chroma            |
| ------- | ----------------- | ----------------- |
| limited | `251·2^(n-8) - Y` | `256·2^(n-8) - C` |
| full    | `2^n - 1 - Y`     | `2^n - C`         |

251 is 16 + 235. A full chroma of 0 has no opposite (256 is no code): it takes 255. It holds for any
matrix of constant weights (BT.601, BT.709, BT.2020, YCgCo), not for BT.2020's constant luminance.

Through RGB and back, 4:2:0's colours are spread, clipped and averaged again: on `testsrc2` at
1280x720 in 10 bits, limited, codes came back up to 208 of 1023 from the exact ones, in 8 bits 22.

## ffmpeg's filters

- **`negate` knows no range** (`vf_negate.c`): 255 less the code, whatever the stream says. Right on
  RGB and on a full grey. On limited video, which most is, black (16) becomes 239 and white (235)
  becomes 20: a black that is grey. On a full one a neutral chroma, 128, becomes 127. It leaves the
  alpha unless `negate_alpha=1`.
- **`negval` in `lut`, `lutyuv` goes by the format's name** (`vf_lut.c`), not the stream's range:
  right on limited video in `yuv420p`; on `yuv420p` said full, black (0) becomes 235, not 255.
- So write the codes: `lut=c0=251-val:c1=256-val:c2=256-val`. `lut` takes grey too, `lutyuv` does
  not. Neither takes `nv12` or `pal8`; name a planar format before it.

Look at the source first: `ffprobe -v error -select_streams v:0 -show_entries
stream=pix_fmt,color_range,color_transfer -of default=nw=1 in.mp4`. Said nothing, YUV video is
limited, a `yuvj` format or a JPEG full.

```sh
# limited, 8 bits: most video
ffmpeg -i in.mp4 -vf "format=yuv420p,lut=c0=251-val:c1=256-val:c2=256-val" -c:a copy out.mp4
# limited, 10 bits
ffmpeg -i in.mkv -vf "format=yuv420p10le,lut=c0=1004-val:c1=1024-val:c2=1024-val" -c:v ffv1 out.mkv
# an image in RGB, its alpha kept
ffmpeg -i in.png -vf "format=rgba,negate" out.png
```

A part of the time: `:enable='between(t,2,4)'` on either filter. Flashing between a picture and its
inverse can bring on a seizure: at most three flashes in any second (WCAG 2.3.1).

## HDR: about white

On PQ the code's top is 10,000 nits, so `negate` makes black a screen of 10,000 nits, and the whole
picture blinding. No standard says what to do: CSS's filters are restricted to sRGB and clamped, and
what they do to HDR is an open question of its working group (csswg-drafts 11752). KDE's KWin
inverts about the reference white, in a display's gamma, and what is brighter is black. ffman does
so, by BT.2408's white of 203 nits and BT.1886's 2.4:

    v = (L / 203)^(1 / 2.4)      L' = 203 · max(1 - v, 0)^2.4

An SDR picture mapped into HDR so inverts as it did. A highlight's detail is lost, and a second
inversion does not bring it back. Per channel, in RGB of 16 bits, by the curve's own formula.

## What it is not

- **A film negative developed.** A colour negative has an orange mask, and each layer its own
  contrast: inverted it is blue and flat. Photoshop's manual says that Invert cannot make a positive
  of one. RawTherapee's Film Negative takes a power law, an exponent a channel, from the raw's
  light, its base measured on the film's edge. Use such a tool; for black and white film an
  inversion, then the levels, is a start.
- **A smart inversion, or a dark mode.** Apple's Smart Invert leaves pictures and video as they are.
  CSS's `invert(1) hue-rotate(180deg)` brings back the hues, roughly, not a photograph.
- **An X-ray or thermal look.** That is an inverted grey (`hue=s=0` first), or a palette
  (`pseudocolor`).

## ffman's

`--vfx invert` (`effects/invert.py`), no value. By the source's format and range: `negate` or `lut`
in that format, so the output is exact and nothing else is touched, not the alpha, the depth, the
range or a profile. After a blur or a mosaic, which leave RGB, it is `negate` there, as for a format
neither filter takes. HDR as above. It comes after the blur and the mosaic and before every other
effect, so subtitles and the camcorder's stamp keep their colours.

## To check one

Inverted twice, a lossless SDR file must give its own samples back (`-f framemd5`); a limited black
must be 235; the output must be said of the source's range (`ffprobe`); on PQ, black must be near a
signal of 0.58. `measure.py` does each through ffman.
