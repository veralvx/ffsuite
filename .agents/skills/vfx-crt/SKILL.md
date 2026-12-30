---
name: vfx-crt
description: The CRT television look (240-line scanlines drawn by the electron beam) made with ffmpeg (zscale, lut2, geq, blend) and ffman (--vfx crt) - what a scanline is, the beam's spot (its width and shape against the light, from measured tubes), how to draw lines at any resolution without darkening the picture or making moire, why it is done in linear light, why a white has no gaps, how soft the picture is across, and why the shadow mask, curvature and glow are left out at 1080p. Use this whenever making, tuning, checking or explaining a CRT, scanline, retro TV, arcade, old television or retro game filter, when scanlines make a picture too dark, look like a flat black grid, beat or shimmer at 1080p, clip highlights, or show a hidden colour around transparent parts, when judging crt-royale, crt-lottes or crt-geom defaults, or when working on ffman's crt - even when the request only says "make it look like an old TV" or "add scanlines".
---

# CRT

A console or a home computer sends a television the same field each time, so its lines fall on the same
places and between them the screen stays dark: scanlines. They are not black stripes laid over a picture. Each
is what the beam draws: a spot moving across, wider and flatter the more light it carries. In the dark there
are thin lines and wide gaps; in white the lines meet.

What is said of ffmpeg and ffman is measured on ffmpeg 9.0.2: [scripts/measure.py](scripts/measure.py)
runs the command below as written, measures it and ffman's, and fails on a difference
(`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an interpreter that imports ffman; it needs numpy).

## The figures

| What               | Figure                                                                             | From                                                                                                                                                                                                                                               |
| ------------------ | ---------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Lines              | 240 of 262 (PAL's 288 of 312)                                                      | [NESdev](https://www.nesdev.org/wiki/NTSC_video): 262 a frame, the fields "on top of each other"; a television's edges hide some, to about 224                                                                                                     |
| Spot's width       | even with the current: at half its height 1.15, 1.62 and 2.5 mm at 0.5, 1 and 2 mA | [Morrell and others](https://worldradiohistory.com/BOOKSHELF-ARH/Color-Television-Picture-Tubes-Supplement-1-Morrell-1974.pdf), 1974, fig. 5.30: a 25V tube, whose 240 lines lie 1.75 mm apart (Table I, p. 51: 525 lie 0.877)                     |
| Its shape          | `exp(-\|d/a\|^p)`, `p` 1.7, 2.6 and 3.4 at the same                                | worked from that figure's widths at 5% and 50% (a fit to all of it: 1.8, 2.4, 2.9); 2 and 4, the ends, are chosen: a Gaussian (2) in the dark, a flat top in the light; a patent calls a Gaussian right for "moderate drive levels" (US 4,410,841) |
| A later gun's      | 0.9 mm at 0.5 mA, 1.9 at 3                                                         | US 6,605,898 (2001): a 76 cm tube's smallest, at the best voltage for each current; what counts as its width not said                                                                                                                              |
| Most current       | 3 to 4 mA a gun                                                                    | Morrell, p. 95                                                                                                                                                                                                                                     |
| Light              | even with the current                                                              | US 6,605,898; the curve is the gun's ([Poynton](https://cgvr.informatik.uni-bremen.de/teaching/cg_literatur/Rehabilitation_of_gamma.pdf)), so spots add as light, not as codes                                                                     |
| A receiver, across | 3 MHz, 240 lines                                                                   | US 4,622,578                                                                                                                                                                                                                                       |

**Read off a scan**: Morrell's widths, to about 5%.

## The spot

With `v` a line's light, 0 to 1, each colour's its own, and `d` in line pitches:

`a = 0.13 + 0.42 v`, `p = 2 + 2 v`, light `v exp(-|d/a|^p) / (2 a Γ(1 + 1/p))`

- The ratio of 0.13 to 0.55 is Morrell's by figure 5.30, for a full light of 3.5 mA, **chosen** of the 3 to 4 (figure 5.29's straight line gives 0.28). The size is **chosen**: the one at which a full line is
  just white (1.003), a sigma of 0.09 to 0.32 of the pitch. Morrell's own is over twice that: his lines ran together.
- So white keeps 99.7% of its light, undimmed: its lines meet. A gap in white can only be had by
  losing light, for no row is brighter than white.

| Light (grey) | Gap, of the line's middle |
| ------------ | ------------------------- |
| 0.2 (130)    | 0.001                     |
| 0.5 (191)    | 0.08                      |
| 0.7 (220)    | 0.35                      |
| 0.9 (244)    | 0.78                      |
| 1 (255)      | 1                         |

- Across, a Gaussian of 0.25 of the pitch (height / 960, 1.1 pixels at 1080): **chosen**, between the spot's own
  sigma and a 3 MHz receiver's 0.27.

## Building it

For a still, exactly, at 1080 rows (some seconds; its codes read as sRGB):

```sh
ffmpeg -i in.png -vf "format=gbrp16le,zscale=transferin=iec61966-2-1:transfer=linear,format=gbrpf32le,
gblur=1.125:6:7:0.01,zscale=h=240:filter=bilinear,zscale=h=1080:filter=point,
geq=interpolation=nearest:
r='st(0,floor((Y+0.5)*240/H));st(1,0);st(2,0);while(lt(ld(1),24),st(3,ld(0)+floor(ld(1)/8)-1);st(4,between(ld(3),0,239)*r(X,(ld(3)+0.5)*H/240));st(5,0.13+0.42*ld(4));st(6,(Y+(mod(ld(1),8)+0.5)/8)*240/H-ld(3)-0.5);st(2,ld(2)+ld(4)*exp(-pow(abs(ld(6))/ld(5),2+2*ld(4)))/ld(5)/(1.7725+0.0137*ld(4)+0.0266*ld(4)*ld(4)));st(1,ld(1)+1));ld(2)/8':
g='st(0,floor((Y+0.5)*240/H));st(1,0);st(2,0);while(lt(ld(1),24),st(3,ld(0)+floor(ld(1)/8)-1);st(4,between(ld(3),0,239)*g(X,(ld(3)+0.5)*H/240));st(5,0.13+0.42*ld(4));st(6,(Y+(mod(ld(1),8)+0.5)/8)*240/H-ld(3)-0.5);st(2,ld(2)+ld(4)*exp(-pow(abs(ld(6))/ld(5),2+2*ld(4)))/ld(5)/(1.7725+0.0137*ld(4)+0.0266*ld(4)*ld(4)));st(1,ld(1)+1));ld(2)/8':
b='st(0,floor((Y+0.5)*240/H));st(1,0);st(2,0);while(lt(ld(1),24),st(3,ld(0)+floor(ld(1)/8)-1);st(4,between(ld(3),0,239)*b(X,(ld(3)+0.5)*H/240));st(5,0.13+0.42*ld(4));st(6,(Y+(mod(ld(1),8)+0.5)/8)*240/H-ld(3)-0.5);st(2,ld(2)+ld(4)*exp(-pow(abs(ld(6))/ld(5),2+2*ld(4)))/ld(5)/(1.7725+0.0137*ld(4)+0.0266*ld(4)*ld(4)));st(1,ld(1)+1));ld(2)/8',
format=gbrpf32le,zscale=transferin=linear:transfer=iec61966-2-1,format=rgb48le" out.png
```

- **For a video, tables**: a row's share of a line turns on two things, the line's light and the row's place in
  it. So `lut2` holds it, the light's code across and the place down, once for the row's own line and
  once for each beside it; `blend` multiplies the light by it and adds the three. ffman's does so.
- **In light** (`zscale` to `linear`, in floats): codes averaged down to 240 lines, or lines added as codes, are too
  dark. A video's curve is 2.4 (BT.1886, zimg's `bt709`), an image's sRGB.
- **A row holds the mean of the light on it**, not the light at its middle: 1080 rows are 4.5 a line, and a
  thin line sampled at the middle beats down the picture. Summed in parts, each line keeps its light.
- **State the format after `geq`** (`format=gbrpf32le`): ffmpeg settles one format for it and what follows,
  and one that asks for 8 bits has it work in them, silently: the dark lines vanish.
- `blend`'s `addition` gives 1 at most, in floats too: an HDR light, whose white is 2.03 in zscale's, is first
  divided by its peak, 100, and multiplied back after: `exposure`, a gain of `2^n`, `n` 3 at most, so three of them.
- swscale makes a float 8 bits through 16, whose 256th it takes, rounded: a code `n` said as `n/255` comes out
  one more from 126. Say `n*256/65535`.
- `lutrgb` gives a planar RGB of 16 bits 65280 for white: a white a code dark.
- Under 240 rows no line can be told: soften across alone. Under 480, lines and rows beat; at 240 and 480 itself
  a line's rows are alike, so a flat colour stays flat: only the softness shows.

## Transparent pictures

Weigh the colours by the alpha (`premultiply=inplace=1`) before the lines are sampled, and divide after
(`unpremultiply`): else what is hidden under a clear part shows at the edge, for a line is the mean of several rows.
Shape the spot by the colour's own light, the alpha divided out again: by the weighed light a white at an alpha of a half
gets a dim line's narrow spot, past its alpha, and is clipped (77% of its light left at 1080, 53% at a tenth). zscale
weighs straight colours itself before its curve: tell it they are weighed (`setparams=alpha_mode=premultiplied`).

## Mistakes

- **Black stripes at half strength**: a fixed grid over the picture. It darkens it, and its lines do not widen.
- **CRT-Royale's figures taken for a tube's**: its sigma of 0.02 to 0.3 and power of 1/3 are its author's taste (`user-settings.h`:
  "low min sigmas can alias"), and 0.02 is a third of a typical gun's finest spot (US 5,343,113: 0.5 mm at 5%, some 0.06). Its spot is not a
  Gaussian by default either: its shape goes from 2 to 4.
- **A shadow mask at 1080p**: a 27-inch set of a 0.75 mm pitch
  ([Sony's KV-27S46](https://crtdatabase.com/crts/sony/sony-kv-27s46)), 549 mm wide at 4:3, has some 730 triads
  across, two pixels each: too few for three stripes, and a mask that lights a third of the screen takes two thirds of
  the light. At 2160 and more it can be tried.
- **A curved screen, dark corners**: a set corrected its picture's shape as far as it could.
- **Interlaced lines**: a broadcast's 480, two fields that fall between each other: hardly any gap.

## ffman's

`--vfx crt` (`effects/crt.py`), no value: the spot above, 240 lines at any size, pixel shape and depth, HDR's light kept. After
everything, the dither and the subtitles too: it is the screen they are shown on.

Left out: the glow around bright parts (no figure sought), the mask, the screen's shape, PAL's 288 lines.
