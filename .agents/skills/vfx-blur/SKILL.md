---
name: vfx-blur
description: A Gaussian blur of a picture or a video done right with ffmpeg and ffman (--vfx blur, --bblur) - what sigma means, why it averages light (sRGB, BT.1886, PQ, HLG) in floats, premultiplied alpha, a blur round on non-square pixels, and ffmpeg's gblur filter by its source - steps, sigmaV, its edges, the sigma its floats overflow at (a white, black, pink or green picture), its garbage and crashes on narrow or low pictures. Use this whenever blurring video or images with ffmpeg, writing or fixing a gblur, boxblur or avgblur filtergraph, making blurred bars behind a vertical or square video, explaining a blur that darkens fine detail, leaves dark fringes around a transparent logo, bands in the shadows or turns the frame white, black, pink or green, choosing a sigma for a size, or working on ffman's blur - even when the request only says "soften" or "out of focus".
---

# A Gaussian blur

Each pixel becomes the mean of those around it, weighed by a bell curve of standard deviation
`sigma`, in pixels. It is two passes, across and down, and its variances add: a blur of 3 then one
of 4 is a blur of 5. A lens out of focus spreads a point into a disc, not a bell: a Gaussian only
suggests it. Everything here is read in ffmpeg n9.0.2's sources or measured on it;
[scripts/measure.py](scripts/measure.py) measures gblur's and ffman's figures again and fails on a
difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter that imports
ffman; it needs numpy).

## What it must average

**Light, not codes.** A picture's samples are coded by a transfer curve. A mean of codes is darker
than the light it stands for: a one-pixel black and white chequerboard kept 38% of it (at 2.4).
SVG's `feGaussianBlur` works in `linearRGB` by default (Filter Effects 1, section 10; CSS's `blur()`
does not); GPU Gems 3, chapter 24, shows the same of averaging texels. Undo the curve, blur, redo
it:

| The stream's transfer                           | The curve to undo                                                             |
| ----------------------------------------------- | ----------------------------------------------------------------------------- |
| `iec61966-2-1`, or an image untagged            | sRGB (IEC 61966-2-1)                                                          |
| `bt709`, `smpte170m`, `bt2020-10`, others, none | a display's 2.4 (ITU-R BT.1886): the tag's own formula is the camera's        |
| `bt470m`, `bt470bg`                             | a display's 2.2, 2.8 (H.273, table 3)                                         |
| `smpte2084`, `arib-std-b67`                     | PQ, HLG: light past 1.0 (100 nits), so in floats, and by no filter that clips |

`zscale=transferin=X:transfer=linear` does each: for `bt709` zimg takes BT.1886's 2.4 (`gamma.cpp`),
so give it for that whole row.

**In floats.** 16 bits of light have too few values for the dark: at 2.4, the first ten codes of 10
bits after black are all black (truncated, as `lutrgb` does; seven if rounded). In `gbrpf32le` every
code is kept.

**Premultiplied.** Where a picture is transparent, its colour is weighed by its alpha and the alpha
blurred too (Filter Effects 1, section 9.1: filters work on premultiplied RGBA). Blurred apart, the
colour hidden under the clear parts, often black, comes out as a dark fringe; blurred without its
alpha, the outline stays sharp. `premultiply=inplace=1` before, `unpremultiply=inplace=1` after.
`zscale` weighs colours tagged straight by their alpha itself, around its own curve, which turns a
grey's soft edge white: tag them `setparams=alpha_mode=premultiplied` through each `zscale`, and
`straight` after. Where the output holds no alpha (a JPEG, H.264), blur the opaque picture instead:
weighed colours spread solid past the shape.

**Its colours, profile and all.** `zscale` drops an ICC profile with the curve it undoes, and
`lutrgb` too: a wide-gamut photo changes colour. `blend=all_mode=normal:all_opacity=0`, its first
input the picture as it was, gives the second's pixels with the first's profile.

**Round on screen.** On pixels of another shape (`SAR`), sigma across is sigma down over the SAR.

## ffmpeg's gblur

`gblur=sigma=S:sigmaV=V:steps=N` is Alvarez and Mazorra's recursion (`vf_gblur.c`; Getreuer, "A
Survey of Gaussian Convolution Algorithms", IPOL 2013, section 3.5): N passes of a two-sided
exponential, its cost the same at any sigma.

- **steps**, 1 to 6, 1 the default. The standard deviation is sigma at each; the shape is a
  Gaussian's only in the limit. An edge's worst error, of its height in light: 0.062 at 1, 0.023 at
  3, 0.012 at 6. Getreuer's wider sigma (his equation 42: 1.054 times it at 6) brings 0.008, for a
  standard deviation no longer the one asked: a code of 8 bits nearer in light at a black and white
  edge, and farther once coded (9 codes off, not 6), so ffman does without.
- **It overflows.** Each step multiplies by about sigma^2 / (2 x steps), across and down, and one
  scale at the end undoes them all, in 32-bit floats. At 6 steps a plain picture is lost from sigma
  90 in 16 bits, 113 in 8, 145 in floats (120 for PQ's 10,000 nits): white in RGB or grey and pink
  in YUV, at 400 black or green; no warning. Two filters of 3 steps, each of sigma / sqrt(2), are
  the same kernel (worst difference 4e-7) and hold any sigma it takes, 1024 each.
- **Its edges** go on as if mirrored: exactly at the right and bottom, nearly at the left and top. A
  plain picture stays plain to its border. Past about half a side they are neither: the light leans
  to the left and top (a line half white, sigma its width: 0.60 of its light, or 0.40, not 0.5).
- **One sigma for every plane**: on 4:2:0 the colours blur twice as far. Convert first.
- **sigmaV** is `sigma` unless given. Under 0.01 either loses light (0.001 a tenth, 0.0001 all).
- **On x86 its vector code breaks on small pictures** (`x86/vf_gblur.asm`): 16 columns or fewer (8
  on AVX2) where a thread has as many rows, or fewer rows than threads. The pixels are garbage, past
  white; one column wide, it writes outside its memory and ffmpeg may abort. `-cpuflags 0` before
  `-i` keeps to its C, which is right at every size.

By hand, an SDR video at sigma 10:

```sh
ffmpeg -i in.mp4 -vf "format=gbrp16le,zscale=transferin=bt709:transfer=linear,format=gbrpf32le,gblur=sigma=10:steps=6,zscale=transferin=linear:transfer=bt709,format=gbrp16le,format=yuv420p" out.mp4
```

`gbrp16le` first: `zscale` then finds RGB, whatever the source. Past sigma 100, the `gblur` twice,
for 200: `gblur=sigma=141.42:steps=3,gblur=sigma=141.42:steps=3`. A transparent image:

```sh
ffmpeg -i in.png -vf "format=gbrap16le,setparams=alpha_mode=premultiplied,zscale=transferin=iec61966-2-1:transfer=linear,format=gbrapf32le,setparams=alpha_mode=straight,premultiply=inplace=1,gblur=sigma=10:steps=6,unpremultiply=inplace=1,setparams=alpha_mode=premultiplied,zscale=transferin=linear:transfer=iec61966-2-1,format=gbrap16le,setparams=alpha_mode=straight,format=rgba" -frames:v 1 -update 1 out.png
```

## ffman's

`--vfx blur[:SIGMA]` (`effects/blur.py`), sigma above 0 to 1024, in pixels down the frame; `--bblur
[SIGMA]` the same behind a picture fitted into another shape (`graph/resize.py`). Both are
`graph/light.py`'s: the curve, the floats, the alpha, the profile, and one gblur of 6 steps to sigma
100, past it several of 3; a small picture's by `-cpuflags 0`.

- `blur`'s auto is 1% of the shorter side as displayed: 10.8 at 1080 lines, the same look at any
  size. It is taste, not an optimum. A Gaussian lowers the contrast to 0.707 (-3 dB) at 0.1325 /
  sigma cycles a pixel, so 1% leaves about 13 cycles across the shorter side: shapes, not letters.
- `--bblur`'s is a 34.6th of the shorter side of the picture as scaled to cover the frame: the
  common recipe's `boxblur` of a 20th, a box of radius r, passed once, being a deviation of sqrt(r
  (r + 1) / 3), r / sqrt(3) for a large one.
- Every effect after it is sized by the frame, not by the blur; a source's depth, tags and alpha
  come back at the end.

## To check a blur

A chequerboard's light must stay 0.5; a plain grey must stay the same code at the largest sigma; the
darkest codes must stay apart; a white square and a grey one on clear black must stay white and
grey; a spot must be round on screen. `measure.py` does each through ffman.
