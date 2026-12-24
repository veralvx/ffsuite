---
name: vfx-pixelate
description: A mosaic (pixelation, censor blocks, 8-bit or retro look) of a picture or a video done right with ffmpeg and ffman (--vfx pixelate) - what the block size means and how to choose it, why a block must average light (sRGB, BT.1886, PQ, HLG) and weigh by alpha, blocks square on non-square pixels, partial blocks at the edges, and ffmpeg's pixelize filter by its source - the odd size it cuts on 4:2:0, its truncated means, its 1024 limit, its modes, and the scale down and up recipe. Also why a mosaic is not a redaction. Use this whenever pixelating, mosaicing or censoring video or images with ffmpeg, writing or fixing a pixelize or neighbor-scale filtergraph, explaining blocks of the wrong size, dark or fringed blocks, hiding a face, a plate or text, or working on ffman's pixelate - even when the request only says "blocky", "censor this" or "retro pixels".
---

# A mosaic

The picture is cut in blocks and each becomes one colour, the mean of its pixels. Everything here is
read in the sources of ffmpeg n9.0.2 or GEGL, or measured on ffmpeg 9.0.2;
[scripts/measure.py](scripts/measure.py) measures the figures of `pixelize`, `geq` and ffman again
and fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter
that imports ffman; it needs numpy).

## It does not hide

A mosaic is a look. Do not offer it, or a blur, to protect a face, a plate or a text:

- **Text**: every candidate can be drawn, given the same mosaic and compared. Hill et al. (PoPETs
  2016) do better, with hidden Markov models, at any length: mosaics and blurs "are not viable
  approaches for text redaction".
- **Faces**: McPherson et al. (2016, arXiv 1609.00408, table 2) trained classifiers that named the
  right one of 530 people in 57.6% of pictures of 224x224 in blocks of 16, where chance is 0.19%.
- **Video** is worse: as the subject moves under the still grid, each frame gives new sums, and
  enough of them can give the picture back (Cavedon et al., WOOT 2011).

To hide, draw an opaque box, `drawbox=X:Y:W:H:black:fill`, over it in every frame. **`drawbox` does
not move**: its `x` and `y` are read once, and its `t` is the thickness, not the time, so
`x=t*5` is taken without a word and the box stays still. For what moves, a box as large as its whole
path, or one a span of time, each with `enable='between(t,A,B)'` (there `t` is the time). Then look
at every frame, and leave out the original's metadata and thumbnail.

## What a block must be

**The mean of its light, not of its codes.** Samples are coded by a transfer curve, and a mean of
codes is darker than the light it stands for: a one-pixel black and white chequerboard kept 43% of
it in sRGB (42% by `pixelize`, which truncates), 38% at a display's 2.4. GPU Gems 3, chapter 24, says so of averaged texels, and GEGL
(GIMP's Pixelize, `operations/common/pixelize.c`) averages in linear light. The curve to undo is the
stream's: `iec61966-2-1` (sRGB) for an image untagged, `bt709` for SDR video (zimg takes a
display's 2.4 for it), `smpte2084` or `arib-std-b67` for HDR. In floats: in 16 bits of light the
first seven codes of 10 bits after black are black (at 2.4, as `zscale` rounds), and HDR's light
passes 1.0.

**Weighed by its alpha**, and the alpha averaged too: premultiplied, as GEGL does. Otherwise the
colour hidden under a clear part, often black, darkens every block at the outline.

**Square on screen.** On pixels of another shape (`SAR`), a block's columns are its rows over the
SAR.

**The last blocks** hold what is left of the picture: the mean of the pixels they have, not of
padding.

## Its size

Count blocks, not pixels: how much is left is the number across the subject. Harmon ("The
Recognition of Faces", Scientific American, 1973) put 16 x 16 for a whole portrait very near the
least that still names a face, and found that a squint, a distance or a movement brings it back.
Bachmann (1991) found naming to fall abruptly from 18 blocks across the face to 15. So a big face
stays known at 16 px blocks of 1080 lines, and a small one does not.

ffman's auto is a 64th of the shorter side as displayed (16 at 1080 lines): the scene still reads
and its texture is gone, at any size of picture. It is taste, not an optimum.

## ffmpeg's pixelize

`pixelize=w=W:h=H:mode=avg` (`vf_pixelize.c`), 1 to 1024 each, 16 the default; the grid starts at the
top left, and a last block averages its own pixels.

- **It cuts odd blocks on halved colours.** A block is halved for the colours, then doubled again for
  the luma: on `yuv420p`, which most video is, 3 gives 2 and 9 gives 8. Name a format of whole colours
  before it, `format=yuv444p` or RGB, and the video's own after it, `format=yuv420p`: many players
  open no H.264 of 4:4:4.
- **It averages codes**, each plane apart, the alpha not weighed in.
- **It truncates**: a mean of 127.9 is 127.
- **It takes no floats**, so light can only pass it in 16 bits, the darkest codes lost.
- `mode=min` and `mode=max` give a block its least or greatest sample of each plane: `max` spreads one
  pixel over a block whose others are 0.

`scale=W/N:H/N:flags=area` then `scale=W:H:flags=neighbor` is the other recipe: codes again, and
where N does not divide a side, blocks of two sizes.

## By hand, right

`geq`'s `psum(x,y)` is the sum of a plane from its corner, in doubles, so four of them give any
block's. Past the edge it goes on as if mirrored, so end the last block at `W-1` and `H-1`. Written
at each block's first pixel alone it is quick enough; `pixelize` spreads it. An SDR video in blocks
of 16:

```sh
M='if(mod(Y,16),0,if(mod(X,16),0,st(0,X-1);st(1,min(X+16,W)-1);st(2,Y-1);st(3,min(Y+16,H)-1);(psum(ld(1),ld(3))-psum(ld(0),ld(3))-psum(ld(1),ld(2))+psum(ld(0),ld(2)))/((ld(1)-ld(0))*(ld(3)-ld(2)))))'
ffmpeg -i in.mp4 -vf "format=gbrp16le,zscale=transferin=bt709:transfer=linear,format=gbrpf32le,geq=r='$M':g='$M':b='$M',zscale=transferin=linear:transfer=bt709,format=gbrp,pixelize=w=16:h=16:mode=max,scale=flags=neighbor,format=yuv420p" out.mp4
```

`format=gbrp` stands before the fill (`gbrp16le` for a source past 8 bits): converted after it, the
scaler's dither would give a block two codes. `scale=flags=neighbor` after it makes the conversion to
4:2:0 take one block's colour: the scaler's own filter blends two at a block's edges, by a tenth of their
range on a test picture of 10 bits. A quick one, its light off: `pixelize=w=16:h=16`, or for an odd
size `format=yuv444p,pixelize=w=9:h=9,scale=flags=neighbor,format=yuv420p`.

## ffman's

`--vfx pixelate[:SIZE]` (`effects/pixelate.py`), an integer from 2 to 1024, the block's rows; its
columns are `SIZE` / SAR rounded, 1 at least. It is the graph above by the source's own curve, with
the blur's steps around it (`graph/light.py`: the alpha weighed, an image's ICC profile kept). It
follows the blur and precedes every other effect. A block past 1024 across is filled in equal parts.
Timed once by hand (1080p, 4 cores, encoded): 11 frames a second at the auto size, half that at 2 px, the blur 19.

## To check a mosaic

Each block must be one code; a chequerboard's light must stay 0.5; the darkest codes must stay apart;
a grey square on clear must stay grey, its edge blocks' alpha the share they hold; a block must be
square on screen, and as large as asked on 4:2:0 at an odd size. `measure.py` does each through
ffman.
