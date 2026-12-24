---
name: vfx-blur
description: A Gaussian blur of a picture or a video done right with ffmpeg and ffman (--vfx blur, --bblur) - what sigma means, why it averages light (sRGB, BT.1886, PQ, HLG) in floats, premultiplied alpha, a blur round on non-square pixels, and ffmpeg's gblur filter by its source - steps, sigmaV, its edges, the sigma its floats overflow at (a white or black picture), its one-pixel crash. Use this whenever blurring video or images with ffmpeg, writing or fixing a gblur, boxblur or avgblur filtergraph, making blurred bars behind a vertical or square video, explaining a blur that darkens fine detail, leaves dark fringes around a transparent logo, bands in the shadows or turns the frame white or black, choosing a sigma for a size, or working on ffman's blur - even when the request only says "soften" or "out of focus".
---

# A Gaussian blur

Each pixel becomes the mean of those around it, weighed by a bell curve of standard deviation
`sigma`, in pixels. It is two passes, across and down, and its variances add: a blur of 3 then
one of 4 is a blur of 5. Everything here is read in ffmpeg n9.0.2's sources or measured on it;
[scripts/measure.py](scripts/measure.py) measures each figure again and fails on a difference
(`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter that imports ffman; it
needs numpy).

## What it must average

**Light, not codes.** A picture's samples are coded by a transfer curve. A mean of codes is darker
than the light it stands for: a one-pixel black and white chequerboard kept 38% of it. The W3C's
filters blur in `linearRGB` by default (Filter Effects 1, section 10); GPU Gems 3, chapter 24,
shows the same. Undo the curve, blur, redo it:

| The stream's transfer                   | The curve to undo                                                             |
| --------------------------------------- | ----------------------------------------------------------------------------- |
| `iec61966-2-1`, or an image untagged    | sRGB (IEC 61966-2-1)                                                          |
| `bt709`, `smpte170m`, `bt2020-10`, none | a display's 2.4 (ITU-R BT.1886): the tag's own formula is the camera's        |
| `bt470m`, `bt470bg`                     | a display's 2.2, 2.8 (H.273, table 3)                                         |
| `smpte2084`, `arib-std-b67`             | PQ, HLG: light past 1.0 (100 nits), so in floats, and by no filter that clips |

`zscale=transferin=X:transfer=linear` does each: for `bt709` zimg takes BT.1886's 2.4
(`gamma.cpp`).

**In floats.** 16 bits of light have too few values for the dark: at 2.4, the first ten codes of 10
bits after black are all black (`lutrgb` truncates). In `gbrpf32le` every code is
kept.

**Premultiplied.** Where a picture is transparent, its colour is weighed by its alpha and the alpha
blurred too (Filter Effects 1, section 9.1: filters work on premultiplied RGBA). Blurred apart, the
colour hidden under the clear parts, often black, comes out as a dark fringe; blurred without its
alpha, the outline stays sharp. `premultiply=inplace=1` before, `unpremultiply=inplace=1` after.
Where the output holds no alpha (a JPEG, H.264), blur the opaque picture instead: weighed colours
spread solid past the shape.

**Round on screen.** On pixels of another shape (`SAR`), sigma across is sigma down over the SAR.

## ffmpeg's gblur

`gblur=sigma=S:sigmaV=V:steps=N` is Alvarez and Mazorra's recursion (`vf_gblur.c`; Getreuer, "A
Survey of Gaussian Convolution Algorithms", IPOL 2013, section 3.5): N passes of a two-sided
exponential, its cost the same at any sigma.

- **steps**, 1 to 6, 1 the default. The standard deviation is sigma at each; the shape is a
  Gaussian's only in the limit. An edge's worst error, of its height: 0.062 at 1, 0.023 at 3, 0.012
  at 6. Getreuer's wider sigma (his equation 42: 1.054 times it at 6) brings 0.008, for a standard
  deviation no longer the one asked: a gain of one code of 8 bits at the hardest edge, so ffman does without.
- **It overflows.** Each step multiplies by about sigma^2 / (2 x steps), across and down, and one
  scale at the end undoes them all, in 32-bit floats. At 6 steps a plain grey is white from sigma 90
  in 16 bits and lost at 150 in floats, past which it is white or black; no warning. Two filters of 3
  steps, each of sigma / sqrt(2), are the same kernel (worst difference 4e-7) and hold any sigma it
  takes, 1024 each.
- **Its edges** go on as if mirrored, near enough: a plain picture stays plain to its border.
- **One sigma for every plane**: on 4:2:0 the colours blur twice as far. Convert first.
- On a picture of one pixel it writes outside its memory, and ffmpeg aborts.

By hand, an SDR video at sigma 10:

```sh
ffmpeg -i in.mp4 -vf "format=gbrp16le,zscale=transferin=bt709:transfer=linear,format=gbrpf32le,gblur=sigma=10:steps=6,zscale=transferin=linear:transfer=bt709,format=gbrp16le,format=yuv420p" out.mp4
```

## ffman's

`--vfx blur[:SIGMA]` (`effects/blur.py`), sigma above 0 to 1024, in pixels down the frame; `--bblur
[SIGMA]` the same behind a picture fitted into another shape (`graph/resize.py`). Both are
`graph/light.py`'s: the curve, the floats, the alpha, and one gblur of 6 steps to sigma 100, past it
several of 3.

- `blur`'s auto is 1% of the shorter side as displayed: 10.8 at 1080 lines, the same look at any
  size. It is taste, not an optimum. A Gaussian halves the contrast (-3 dB, 0.707) at 0.1325 / sigma
  cycles a pixel, so 1% leaves about 13 cycles across the shorter side: shapes, not letters.
- `--bblur`'s is a 34.6th of the shorter side of the picture as scaled to cover the frame: the
  common recipe's `boxblur` of a 20th, a box of radius r being a deviation of r / sqrt(3).
- Every effect after it is sized by the frame, not by the blur; a source's depth, tags and alpha
  come back at the end.

## To check a blur

A chequerboard's light must stay 0.5; a plain grey must stay the same code at the largest sigma; the
darkest codes must stay apart; a white square on clear black must show no grey; a spot must be round
on screen. `measure.py` does each through ffman.
