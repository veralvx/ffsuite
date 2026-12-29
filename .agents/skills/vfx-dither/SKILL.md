---
name: vfx-dither
description: Reducing a picture or a video to a few colours with ordered (Bayer) dithering in ffmpeg (palettegen, paletteuse) and ffman (--vfx dither) - what the filters really do (median cut and nearest colour in Oklab, a fixed offset in codes), how strong the threshold should be for 2, 4, 16 or 256 colours and why it belongs on a perceptual scale, why dark areas speckle, why a transparent logo turns into one muddy colour or a GIF wastes its palette on hidden pixels, why error diffusion swims in video, and which 16-colour machines (EGA, Amiga, Atari ST, VGA) the look comes from. Use this whenever making, tuning, checking or explaining a dither, palette, posterised, retro 16-colour, 1-bit, pixel-art, EGA or Amiga look, a GIF's palette or bayer_scale, when banding or speckles show after reducing colours, or when working on ffman's dither - even when the request only says "make it look like an old computer".
---

# Dither

Few colours, and the ones between them made of dots: the eye averages the dots' light. Two choices make
it: the palette, and the threshold that decides which pixel takes which colour.

What is said of ffmpeg and ffman is measured on ffmpeg 9.0.2:
[scripts/measure.py](scripts/measure.py) runs the commands below, the last kept lossless, measures them and ffman's, and
fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON [PHOTOS]]]`, `PYTHON` an interpreter that
imports ffman, `PHOTOS` a directory of pictures for the table; it needs numpy).

## What ffmpeg does

- `palettegen` cuts the colours by the median (Heckbert, *Color image quantization for frame buffer
  display*, 1982) in Oklab, each box given its mean. `stats_mode=full`: one palette for the whole video.
  `reserve_transparent=0`, or one of the colours is kept for a transparency.
- **It counts every pixel, a clear one's hidden colour as any other.** A red and white logo on a clear
  ground, in 2 colours, comes out one pink. See below.
- `paletteuse` takes the nearest colour in Oklab, reading the codes as sRGB whatever they are.
- `dither=bayer` adds one offset to red, green and blue alike, **in codes, whatever the palette**: from -32
  to 31 at `bayer_scale=0`, -8 to 7 at 2, -1 to 0 at 5.
- Only `none` and `bayer` hold still. Error diffusion (`floyd_steinberg`, `sierra2_4a`, the default) passes each
  pixel's error on: something moving changes dots of the still picture past it, "swarming" (Bœsch,
  *High quality GIF with FFmpeg*). For one picture it is the more exact.

## The threshold

The closer the palette's colours, the less of it: too little leaves bands, too much is noise. Orchard and Bouman
(*Color quantization of images*, 1991, III.A) scale it by the distance of the two nearest colours, and
say that for an uneven palette no one reach suits every area. A fixed offset in codes suits least: 8 codes are a
small step in the light, and most of the way from black to a dark grey.

So on a scale like the one the nearest colour is taken by: the cube root of the light, for a grey Oklab's own. For each of red, green and
blue:

```
root = cbrt(sRGB to light(code));  root += 0.32 / N^(2/3) * ((bayer + 0.5) / 64 - 0.5);  back to a code
```

`N` the palette's colours, `bayer` 0 to 63. The 0.32 and the power are fitted, not derived, and loosely: from
0.23 to 0.45 the error is within 5 in a hundred of the best at 4, 16 and 64 colours. It is short of the
palette's gaps, so the middle of a wide one is dithered and its ends are flat. How far the result is from its
source, both blurred by 2 pixels in light: the mean of eleven photographs of scikit-image 0.25.2 (named in the
script), 256 pixels wide.

| Colours | Reach | CIELAB: none | `bayer_scale=2` | This  | Oklab x 100: none | `bayer_scale=2` | This |
| ------- | ----- | ------------ | --------------- | ----- | ----------------- | --------------- | ---- |
| 2       | 0.202 | 10.91        | 10.77           | 10.59 | 6.35              | 6.17            | 5.89 |
| 4       | 0.127 | 6.63         | 6.50            | 6.45  | 2.99              | 2.84            | 2.78 |
| 8       | 0.080 | 4.56         | 4.48            | 4.44  | 1.60              | 1.59            | 1.47 |
| 16      | 0.050 | 2.86         | 2.81            | 2.79  | 0.92              | 0.95            | 0.85 |
| 32      | 0.032 | 1.85         | 1.82            | 1.80  | 0.57              | 0.63            | 0.53 |
| 64      | 0.020 | 1.23         | 1.27            | 1.22  | 0.37              | 0.48            | 0.35 |
| 256     | 0.008 | 0.59         | 0.67            | 0.58  | 0.17              | 0.34            | 0.17 |

A small gain on `bayer_scale=2` in the mean, and **not for every picture**: at 16 colours it is closer in 6 of the
eleven by CIELAB and 5 by Oklab, at 2 in 8 and 10, at 64 in 10 and 10, at 256 in all. By Oklab from 16 colours, by
CIELAB from 64, `bayer_scale=2` is worse than no dither at all. What shows is the shading kept at 2 and 4
colours, and black beside dark greys, which no longer speckles.

A picture of dark greys alone, 0 to 60, is further from its source than by `bayer_scale=2`, in CIELAB: 0.93 to 0.44 at
4 colours, 0.17 to 0.15 at 16. Its colours lie closer together than the size of its palette says, and the
reach goes by the size alone.

**Flat art**: a threshold moves a colour that needs no dots. Where a pixel's colour is one the palette has, leave
it: compare the picture with its own undithered nearest, and take the threshold only where they
differ. Not by any difference: `palettegen`'s Oklab gives one colour in 48 back a code off, in one or two of its
planes, never in three.

## Building it

At 16 colours (`0.0504`; 0.2016 for 2, 0.127 for 4, 0.08 for 8):

```sh
ffmpeg -i in.mp4 -vf "palettegen=max_colors=16:reserve_transparent=0" -frames:v 1 -update 1 palette.png
C="val/65535"
ROOT="65280*pow(if(lte($C,0.04045),$C/12.92,pow(($C+0.055)/1.055,2.4)),1/3)+0.5"
R="min(val/65280,1)"
CODE="256*round(255*if(lte($R,0.1463),12.92*pow($R,3),1.055*pow($R,3/2.4)-0.055))"
BITS="st(0,bitor(X,Y)-bitand(X,Y))*0+bitand(ld(0),1)*32+bitand(Y,1)*16+bitand(ld(0),2)*4"
TILE="32768+65280*0.0504*(($BITS+bitand(Y,2)*2+bitand(ld(0),4)/2+bitand(Y,4)/4+0.5)/64-0.5)"
ffmpeg -i in.mp4 -i palette.png -filter_complex "
[0:v]format=gbrp,zscale,format=gbrp16le,split[picture][first];
[first]trim=end_frame=1,geq=r='$TILE':g='$TILE':b='$TILE'[tile];
[picture]lutrgb=r='$ROOT':g='$ROOT':b='$ROOT'[root];
[root][tile]blend=all_mode=grainmerge,lutrgb=r='$CODE':g='$CODE':b='$CODE'[in];
[in][1:v]paletteuse=dither=none,format=yuv420p" -c:a copy out.mp4
```

This is ffman's pixel for pixel but for flat art's colours, which ffman leaves.

- The tile is drawn once: `blend` holds its one frame. `geq` on every frame would be far slower.
- **swscale makes 8-bit white 65280 of 65535**: `zscale` widens it whole. Back, whole codes times 256: swscale would
  dither what is between.
- **`lutrgb` gives a planar RGB of 16 bits no more than 65280** (`vf_lut.c`: `255 << 8`), so that is white
  between: read as 65535, white and the lightest codes came out up to two dark.
- A video of 4:2:0 halves the colours again after it, and its codec smooths the dots: `-crf` low, or
  `yuv444p`. A PNG or a GIF keeps the palette exactly.
- One pixel a dot is the finest, the least seen. For large dots, make the picture small first, dither, then enlarge it
  with `flags=neighbor`.

## Transparent pictures

Give `palettegen` the colours seen alone, and no frame that is wholly clear. ffman leaves each pixel of half its
alpha and more as it is, and of the fainter as many as their alpha weighs (alpha over a Bayer threshold of 0 to 126); in place of the others,
a sample of the picture by its alpha: pixel `k` where the alpha's running sum passes `k` golden ratios, modulo 1, of the whole. (`geq`'s `psum` on the alpha, a binary search, two maps for `remap`; the
few rows stretched over the picture, `maskedmerge`.) Not the sample alone: it misses a small detail. `alphasum` read from a colour's plane crashes ffmpeg. For a logo by hand, crop to what is
seen, or lay it over one of its own colours.

`paletteuse` makes every pixel under `alpha_threshold` one colour: dither the colours without their alpha, and give
it back.

A GIF has the same fault, a frame at a time: hidden pixels took over half of the 255. It draws a pixel of half its alpha and more, whole, and
no other: count those alone, in a dither for it too.

## The look

Sixteen colours chosen for the picture is what these showed at once, so ffman's `auto`:

| Machine  | Colours       | At               | From                                                             |
| -------- | ------------- | ---------------- | ---------------------------------------------------------------- |
| IBM EGA  | 16 of 64      | 640x350          | IBM, *Enhanced Graphics Adapter* manual, 1984                    |
| Amiga    | 16 of 4096    | 640x200, 640x400 | *Amiga Hardware Reference Manual*; 32 at 320 wide                |
| Atari ST | 16 of 512     | 320x200          | COMPUTE!, issue 65                                               |
| VGA      | 16 of 262,144 | 640x480          | mode 12h; its DAC: Abrash, *Graphics Programming Black Book*, 33 |

For their look, their size too: `--vfx dither` on a picture 320 or 640 wide.

## Not done, and why

- **Knoll's pattern dither** (US 6,606,166, expired) is closer still: in Oklab, 16 colours, the eleven photographs,
  0.81 to this one's 0.85 (4x4, its error in light). It needs 16 nearest colours and a sort for each
  pixel; ffmpeg has no filter of it, and 16 `paletteuse` in a row are too slow for a video.
- **A threshold even in light**, not in its root: 1.12 at the best of five reaches, worse than none (0.92).
- **A palette pushed outwards**, for dots reach no colour outside it (Heckbert left it open): flat colours
  come out wrong.

## ffman's

`--vfx dither`, or `dither:N`, 2 to 256 colours, `auto` 16: a palette for the whole of what is dithered, after the
picture's effects and the subtitles, before the CRT.
