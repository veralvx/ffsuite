---
name: vfx-halation
description: Film halation (the red-orange glow around lights on film, the CineStill look) added to a picture or a video right with ffmpeg and ffman (--vfx halation) - how light comes back from the film's base, why it is red, how wide and how strong it is for a film's gauge, why it is each colour's own light with no threshold and in linear light, what an SDR or HDR source and a transparent picture's alpha change, and the graph with gblur and blend. Also how it differs from bloom, a diffusion filter and redscale. Use this whenever adding, tuning, measuring or explaining halation or a red glow around highlights with ffmpeg, writing a split, gblur and blend=screen graph for a glow, mending a pink cast on bright areas, a red halo around a blue lamp, or black that a 16-bit screen turned grey, or working on ffman's halation - even when the request only says "CineStill look", "film glow", "red halos" or "remjet removed".
---

# Halation

Light that passes a film's emulsion meets the base behind it, comes back from its far side, and
exposes the emulsion again around where it fell: "a secondary exposure around images of bright
objects" (Kodak, Essential Reference Guide for Filmmakers). A dark layer on the film, remjet or
another antihalation layer, is there to absorb it; film sold without one glows.

So, of each colour's light E, with a its share that comes back and K how it spreads:

    exposed = (E + a K*E) / (1 + a)

divided by 1 + a as a print is balanced, so that an even area is as it was (spektrafilm does so).

What is said of a filter is read in its source (ffmpeg n9.0.2) or measured on ffmpeg 9.0.2;
[scripts/measure.py](scripts/measure.py) works out the spread and measures the graph below, ffman's
glow and the mistakes again, and fails on a difference (`python3 scripts/measure.py [FFMPEG
[PYTHON]]`, `PYTHON` an interpreter that imports ffman; it needs numpy).

## Its colour

A film's layers are, from the light, blue-sensitive, green-sensitive, red-sensitive, then the
antihalation layer and the base (US 5,998,114). What comes back meets the red layer first, so the
glow is red, and where it is strong enough to reach the green layer, orange (Dehancer, "Halation").

**Each layer by its own colour.** The red layer hardly sees blue light: Kodak's 5219 plots none
under about 510 nm. So a white or a warm light glows red-orange, a red one red, a green one faintly
green, and a blue one not: around LED lamps "halos may not be visible at all, because the red
component in their spectrum is usually insignificant" (Dehancer). A mask of the luminance tinted red
gives a blue lamp a red halo, which film does not.

## Its size

Past the critical angle the base's far side reflects all: with a base of thickness d and index n, a
ring of radius 2d / sqrt(n^2 - 1), then a tail. The law, for light scattered evenly (Coatings 2021,
11(12), 1465, equation 8, R being Fresnel's reflectance):

    h(r) = 4 d^2 R(atan(r / 2d)) / (pi (r^2 + 4 d^2)^2)

For 35 mm film (0.125 mm, HP5 Plus's data sheet; n = 1.48, acetate) the ring is 0.23 mm out. It is
seen around a point; along an edge it is smooth, and a Gaussian of 0.385 mm is within 0.022 of it
(of an edge from 1 to 0), its far tail too short.

| Film, its picture's height        | That Gaussian, of the height |
| --------------------------------- | ---------------------------- |
| Super 35 cropped to 16:9, 14.0 mm | 1/36                         |
| Academy, 16.0 mm                  | 1/42                         |
| Super 16 cropped to 16:9, 7.0 mm  | 1/18                         |

ffman takes a 40th of the shorter side as shown: 27 px at 1080 lines.

## Its strength

**No film's is published.** These are a simulator's own (spektrafilm 3bb2c2d, `params_builder.py`),
whose author gives no source for them:

| Film                          | Red  | Green | Blue |
| ----------------------------- | ---- | ----- | ---- |
| strong antihalation (Vision3) | 1.5% | 0.5%  | 0    |
| weak (ffman's)                | 8%   | 2%    | 0    |
| none (remjet removed)         | 30%  | 10%   | 1.5% |

About 58% of the light scattered in the base comes back from its far side, a ceiling before the
layers absorb any.

**No threshold.** It is only seen beside highlights, where a few hundredths of much light is much
beside the dark. A threshold, as in many recipes, is taste, and past it an even area is tinted.

**An SDR picture's lights are cut at white**, and glow less than film's would: a lamp ten times
white glows ten times as much. An HDR source holds more of it. To imitate it in SDR, strengthen the
shares.

## Building it

In linear light, in floats, at full colour (`gbrpf32le`):

```sh
# 1920x1080, SDR, a weak antihalation layer
ffmpeg -i in.mp4 -filter_complex "[0:v]format=gbrp16le,\
zscale=transferin=bt709:transfer=linear,format=gbrpf32le,split[own][back];\
[back]gblur=sigma=27:steps=6:planes=5[glow];\
[own][glow]blend=c0_opacity=0.980392157:c1_opacity=1:c2_opacity=0.925925926,\
zscale=transferin=linear:transfer=bt709,format=yuv420p[v]" \
  -map "[v]" -map "0:a?" -c:a copy out.mp4
```

- Planar RGB is stored g, b, r: `planes=5` blurs green and red, `c0` is green's and `c2` red's.
- `blend`'s opacity is its first input's share, 1 / (1 + a): 1 / 1.02 and 1 / 1.08. With no
  antihalation layer, 0.909090909, 0.985221675 and 0.769230769, and `planes=7`.
- `zscale`'s `bt709` is a display's 2.4 (BT.1886); for an image give `iec61966-2-1`, for HDR10
  `smpte2084`, for HLG `arib-std-b67`, and keep the source's depth at the end.
- On pixels that are not square, `sigma` is across and `sigmaV` down: divide `sigma` by the pixels'
  aspect.
- Of 16 columns or fewer, or of no more rows than threads, `gblur`'s vector code is wrong:
  `-cpuflags 0`.

## Transparency

Weigh the colours by the alpha first, or a light hidden under a clear part glows. The glow falls
outside the shape, so the alpha must grow by it: by the red's, the widest, and never less than it
was (`c3_expr='A+(1-0.925925926)*max(B-A,0)'`, `planes=13`); then divide by it. Over black in a
viewer that mixes codes, not light, that thin alpha looks weaker than the same glow on an opaque
black.

## Mistakes

- **`blend=all_mode=screen` on codes.** Two lights add; screen of codes is neither light nor film.
  In 16 bits it also overflows: at an opacity of 0.6, black came out a grey of 153 of 255.
- **A threshold.** With one at 70% of white and a tint, a flat grey of 216 came out 227, 220, 217.
- **Red added and not balanced.** The whole picture goes red, not its lights' surroundings.
- **A sigma in pixels, the same for every size.** It is a share of the picture.

## Not halation

- **Bloom**, a lens's or a diffusion filter's: before the film, so of the light's own colour, all of
  it, and wider. Real footage has both; add bloom apart, with one share for the three colours.
- **Redscale**: film exposed through its base. The whole picture is red-orange.
- **Chromatic aberration**: fringes that grow from the centre, red on one side of a thing alone.

## ffman's

`--vfx halation` (`effects/halation.py`): the graph above, sized by the picture, in the stream's own
curve, HDR's too; round on screen; an image's ICC profile kept; the alpha as above. After the blur,
the mosaic, the inversion and the lens, before the camcorder and the tape. It has no parameter.

## To check one

A white box on black: just outside, red is near half its share of the light, 0.036 of white (a code of 53 in sRGB), green a quarter of that (24), blue nothing. A flat grey
must be as it was, to the code. `measure.py` does it through ffman.
