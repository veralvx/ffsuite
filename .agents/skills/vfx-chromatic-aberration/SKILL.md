---
name: vfx-chromatic-aberration
description: Lateral chromatic aberration (colour fringing, RGB split, dispersion) added to a picture or a video right with ffmpeg and ffman (--vfx chromatic-aberration) - what a lens does, why it is a magnification for each colour and not a shift, how strong real lenses are, which colour goes outwards, why it is resampled in linear light, what a transparent picture's alpha must do, and ffmpeg's rgbashift, chromashift, chromaber_vulkan and lensfun by their source - with the errors of scaling planes to whole pixels. Also how removing it differs. Use this whenever adding, tuning, measuring or removing colour fringes or an RGB split with ffmpeg, writing an extractplanes, scale and mergeplanes graph, explaining fringes at the centre, a red cast on thin lines or a fringe cut at a transparent edge, or working on ffman's chromatic-aberration - even when the request only says "RGB split", "lens fringing", "glitchy colour edges" or "cheap lens look".
---

# Lateral chromatic aberration

A lens bends each colour a little differently. Two faults come of it, and this is about the second:

- **longitudinal**: each colour focuses at its own distance, a haze anywhere in the picture;
- **lateral**: each colour is imaged at its own size, a fringe on edges, none at the centre.

"Each color has a different lateral magnification", and the smear "increases linearly with image
height" (Greivenkamp, OPTI-502, section 20). So: scale each colour's plane about the centre. A shift
that is the same everywhere is another look, a misregistered print or a glitch.

What is said of a filter is read in its source (ffmpeg n9.0.2) or measured on ffmpeg 9.0.2;
[scripts/measure.py](scripts/measure.py) measures the strengths, the graph below, `rgbashift`, the
lines' light and the alpha again, and fails on a difference (`python3 scripts/measure.py [FFMPEG
[PYTHON]]`, `PYTHON` an interpreter that imports ffman; it needs numpy).
[scripts/lensfun.py](scripts/lensfun.py) counts lensfun's database (`python3 scripts/lensfun.py
FOLDER`, its `data/db`); the figures are of its revision 4305b30, 3825 entries, each a lens at a
focal length.

## How strong, and which colour

| What                                   | Red to blue, of the distance from the centre                 |
| -------------------------------------- | ------------------------------------------------------------ |
| lensfun's database, at the corner      | 0.02% (median), 0.07% (95 in 100 under it), 0.25% (the most) |
| Imatest: hard to see, moderate, strong | from 0.04%, from 0.08%, over 0.15%                           |
| `chromatic-aberration:1` on 1920x1080  | 0.10%                                                        |
| `chromatic-aberration`, auto, any 16:9 | 0.83%                                                        |

Imatest's bands are of the area between the colours' edges, which is near their distance, not equal
to it. The default is then a look, some three times the worst lens recorded: a real one needs far
less. At 1920x1080, 1 px at the sides is a poor lens (one entry in 65 is as strong), 2 px about the
worst, and the median, 0.15 px, under what `px` can say; at 2160 lines, twice those.

**No colour is always the outer one.** Even for a single lens it turns on where the stop is: in
front of it red falls outside (Greivenkamp, 20-10), at the lens none does (Sasian, OPTI 518, lecture
6). "For photographic lenses the actual chromatic order of the dispersed rays depends on the design"
(Kaufmann and Ladstädter, 2005): the three they measured put red outside. In lensfun's database red
is the larger in 59 entries of 100. Nor is green in the middle: in 60 of 100 red and blue are both
larger than it, or both smaller. Red still, green one step, blue two is a convention, Unity's URP
too.

**Nor quite linear.** The straight line is the first order; lensfun's and Adobe's models add terms
of the radius, and about half of lensfun's entries use them. Unity's effect grows with the radius
cubed, so its middle is cleaner and its corners stronger.

## Building it

1. **Magnify, never shrink**, from the centre: every sample then falls inside the picture.
2. **To a fraction of a pixel.** A plane scaled to a whole, even size is off by up to half a pixel
   at the edge: at 320x180, 1 px asked of the sides, green moves not at all down the picture. Either
   pad the picture until the size wanted is whole (ffman), or accept it on a large frame.
3. **In linear light.** A lens mixes light. A white line of one pixel moved by half a pixel is two
   pixels of half its light; of half its code, each has about a fifth. On lines a pixel wide, 640 px
   across at 3 px, green and blue lose a fifth of their light as codes, and the lines go reddish.
4. **With a filter that leaves an unmoved picture alone**: Catmull-Rom, which `zscale`'s `bicubic`
   is unless told otherwise, not Mitchell's (`param_a=1/3:param_b=1/3`), which softens. Else the
   centre, where nothing moves, is fringed by green and blue softer than red. It rings: beside a
   white line on black what falls under black is clipped, and the line gains a tenth.
5. **On pixels that are not square**, one scale for both sides: the fringe is as wide as it should
   be on screen.

## Transparency

Each colour's coverage moves with it. Weigh the colours by the alpha first, or the colour hidden
under a clear part comes in at the edge. Magnify the alpha three times too, once a colour, and give
the picture the largest of the three: a picture has one alpha, and less than a colour's own could
not hold it. Then divide the colours by that alpha. In ffmpeg: `premultiply`, `blend` with the
alpha's own `c3_expr='min(max(A,B),1)'`, `unpremultiply`, in floats. Left where it was, as Unity's
and `chromaber_vulkan`'s do, it cuts the fringes that fall outside.

## ffmpeg's filters

- **`rgbashift`, `chromashift`**: a shift of whole pixels, the same everywhere. Fringed at the
  centre.
- **`chromaber_vulkan`**: the right shape (red out, blue in, by a percentage), but broken in 9.0.2:
  its shader gives each pixel of an RGB picture the same sample (`distort_rgba(pos, pos)`), and of a
  planar one draws the first plane alone. It needs a Vulkan GPU.
- **`lensfun`**: removes a known lens's own (`mode=subpixel`); it needs `make`, `model`,
  `lens_model` and the `focal_length`, and an ffmpeg built with it (nixpkgs' `ffmpeg-full` is not).

By hand, in light: repeat the edges until the picture is a square of its longer side, so that a
whole pixel of growth is the same share both ways. For green `g` px out at the farther edges and
blue `2g`, on a longer side of `n`: a square of `n`, green to `n + 2g`, blue to `n + 4g`, each
cropped to the picture.

```sh
# 1920x1080, SDR: green 1 px out at the sides, blue 2: the worst of real lenses
ffmpeg -i in.mp4 -filter_complex "[0:v]format=gbrp16le,\
pad=1920:1920:0:420,fillborders=top=420:bottom=420:mode=smear,\
zscale=transferin=bt709:transfer=linear,format=gbrpf32le,split=3[r][g][b];\
[r]crop=1920:1080[r2];[g]zscale=1922:1922:filter=bicubic,crop=1920:1080[g2];\
[b]zscale=1924:1924:filter=bicubic,crop=1920:1080[b2];\
[g2][b2]blend=c0_opacity=1:c1_opacity=0:c2_opacity=0[gb];\
[r2][gb]blend=c0_opacity=0:c1_opacity=0:c2_opacity=1,\
zscale=transferin=linear:transfer=bt709,format=gbrp16le,format=yuv420p[v]" \
  -map "[v]" -map "0:a?" -c:a copy out.mp4
```

Planar RGB is stored g, b, r, so `c0` is green; `blend` keeps its first input's plane where the
opacity is 1, the second's where it is 0, and the first's SAR. `zscale`'s `bt709` is a display's 2.4
(BT.1886); for an image give `iec61966-2-1`, for HDR10 `smpte2084`, for HLG `arib-std-b67`, and end
in the source's own format (an image's `rgb24`), after `gbrp16le`: without that, `zscale` is asked
for Y'CbCr itself and refuses a picture of no matrix ("no path between colorspaces"). For less than
a pixel of green at the sides, a larger square: of `2n`, one pixel is half of one.

The usual graph, `extractplanes`, `scale` and `mergeplanes`, works on codes. It must keep the
planes' order (`extractplanes` gives r, g, b however its flags are written) and give each plane one
SAR (`setsar`), which `scale` changes and `mergeplanes` refuses unlike; and it drops the primaries'
and the transfer's tags and an image's ICC profile.

## ffman's

`--vfx chromatic-aberration[:PX]` (`effects/chromatic_aberration.py`): blue `PX` past red at the
farther edges (the left and right of a wide picture), green half; 1 to 255, counted in the picture's
height where its pixels are not square. Auto is a 135th of the shorter side as shown, at least 1: 8
at 1080 lines, the same look at any size, turned or not. To each colour's asked magnification within
a hundredth of a pixel at auto; where a padded side would pass 4096, within half a pixel. In light,
in floats, HDR's too; the alpha as above; an ICC profile kept. It comes after the blur, the mosaic
and the inversion, before the halation and all that follows: the camcorder's stamp and the subtitles
are not fringed.

At 4:2:0 the fringes, being colour, are stored at half the size, and a narrow one comes out weaker:
keep 4:4:4 (`gbrp`, `yuv444p`) to judge one.

## Removing it

The same, undone: each plane scaled by the inverse, green kept as the reference (lensfun, Hugin,
Adobe's profiles). `hugin`'s `tca_correct` finds them from the picture. Do it before any crop, whose
centre is not the lens's, and before a resize or a sharpening. Not every fringe is lateral: one at
the centre, or purple around highlights, is not mended by a scale.

## To check one

Draw a soft white spot off the centre and take each colour's centroid, in light: its distance from
the centre, over red's, is that colour's magnification, whatever the angle. At the centre, nothing
may move. `measure.py` does it through ffman.
