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
[scripts/measure.py](scripts/measure.py) measures those figures again and fails on a difference
(`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter that imports ffman; it
needs numpy).

## How strong, and which colour

| What                                   | Red to blue, of the distance from the centre                 |
| -------------------------------------- | ------------------------------------------------------------ |
| lensfun's database, at the corner      | 0.02% (median), 0.07% (95 in 100 under it), 0.25% (the most) |
| Imatest: hard to see, moderate, strong | 0.04%, 0.08%, 0.15%                                          |
| `chromatic-aberration:1` on 1920x1080  | 0.10%                                                        |
| `chromatic-aberration`, auto, any 16:9 | 0.83%                                                        |

Imatest's bands are of the area between the colours' edges, which is near their distance, not equal
to it. The default is then a look, some three times the worst lens recorded: for a lens one could
own, give 1 or 2 px at 1080 lines, twice that at 2160.

**No colour is always the outer one.** A simple lens magnifies blue the most, but "for photographic
lenses the actual chromatic order of the dispersed rays depends on the design" (Kaufmann and
Ladstädter, 2005): the three they measured put red outside. In lensfun's database red is the larger
in more entries than blue. Nor are the steps from red to green and green to blue equal. Red still,
green one step, blue two is a convention, Unity's URP too.

**Nor quite linear.** The straight line is the first order; lensfun's and Adobe's models add terms
of the radius, and about half of lensfun's entries use them. Unity's effect grows with the radius
cubed, so its middle is cleaner and its corners stronger.

## Building it

1. **Magnify, never shrink**, from the centre: every sample then falls inside the picture.
2. **To a fraction of a pixel.** A plane scaled to a whole, even size is off by up to half a pixel
   at the edge: at 320x180, 1 px asked of the sides, green moves not at all down the picture. Either
   pad the picture until the size wanted is whole (ffman), or accept it on a large frame.
3. **In linear light.** A lens mixes light. A white line of one pixel moved by half a pixel is two
   pixels of half its light; of half its code, each has a quarter. On lines a pixel wide, 640 px
   across at 3 px, green and blue lose a fifth of their light as codes, and the lines go reddish.
4. **With a filter that leaves an unmoved picture alone** (Catmull-Rom, `param_a=0:param_b=0.5` of
   `zscale`'s `bicubic`, whose own default, Mitchell's, softens): else the centre, where nothing
   moves, is fringed by green and blue softer than red. It rings: beside a white line on black what
   falls under black is clipped, and the line gains a tenth.
5. **On pixels that are not square**, one scale for both sides: the fringe is as wide as it should
   be on screen.

## Transparency

Each colour's coverage moves with it. Weigh the colours by the alpha first, or the colour hidden
under a clear part comes in at the edge. Magnify the alpha three times too, once a colour, and give
the picture the largest of the three: a picture has one alpha, and less than a colour's own could
not hold it. Left where it was, as most shaders do, it cuts the fringes that fall outside.

## ffmpeg's filters

- **`rgbashift`, `chromashift`**: a shift of whole pixels, the same everywhere. Fringed at the
  centre.
- **`chromaber_vulkan`**: the right shape (red out, blue in, by a percentage), but broken in 9.0.2:
  its shader gives each pixel of an RGB picture the same sample (`distort_rgba(pos, pos)`), and of a
  planar one draws the first plane alone. It needs a Vulkan GPU.
- **`lensfun`**: removes a known lens's own (`mode=tca`); it needs the camera's and the lens's
  names.
- By hand, on codes, to whole pixels: enough for a look on a large frame.

```sh
# 1920x1080: green 4 px out at the sides, blue 8
ffmpeg -i in.mp4 -filter_complex "[0:v]format=gbrp,extractplanes=r+g+b[r][g][b];\
[g]scale=1928:1084:flags=bicubic,crop=1920:1080,setsar=1[g2];\
[b]scale=1936:1090:flags=bicubic,crop=1920:1080,setsar=1[b2];[r]setsar=1[r2];\
[g2][b2][r2]mergeplanes=map0s=0:map0p=0:map1s=1:map1p=0:map2s=2:map2p=0:format=gbrp,format=yuv420p[v]" \
  -map "[v]" -map "0:a?" -c:a copy out.mp4
```

`extractplanes` gives r, g, b in that order however its flags are written, planar RGB is stored g,
b, r, and `mergeplanes` refuses planes of unlike SARs, which `scale` makes: hence each `setsar`. It
drops the colour tags and an image's ICC profile.

## ffman's

`--vfx chromatic-aberration[:PX]` (`effects/chromatic_aberration.py`): blue `PX` past red at the
farther edges (the left and right of a wide picture), green half; 1 to 255, counted in the picture's
height where its pixels are not square. Auto is a 135th of the shorter side as shown, at least 1: 8
at 1080 lines, the same look at any size, turned or not. To each colour's asked magnification within
a hundredth of a pixel at auto; where a padded side would pass 4096, within half a pixel. In light,
in floats, HDR's too; the alpha as above; an ICC profile kept. It comes after the blur, the mosaic
and the inversion, before the halation, the camcorder and the subtitles, which stay sharp.

At 4:2:0 the fringes, being colour, are stored at half the size: a shift of 1 px mostly blurs away.
Keep 4:4:4 (`gbrp`, `yuv444p`) to see it.

## Removing it

The same, undone: each plane scaled by the inverse, green kept as the reference (lensfun, Hugin,
Adobe's profiles). `hugin`'s `tca_correct` finds the scales from the picture; a scale alone "is good
enough for nearly all purposes" by its manual. Do it before any crop, whose centre is not the
lens's, and before a resize or a sharpening. Not every fringe is lateral: one at the centre, or
purple around highlights, is not mended by a scale.

## To check one

Draw a soft white spot off the centre and take each colour's centroid, in light: its distance from
the centre, over red's, is that colour's magnification, whatever the angle. At the centre, nothing
may move. `measure.py` does it through ffman.
