---
name: vfx-datamosh
description: Datamoshing (a scene cut whose new scene moves the old one's pixels, the melting or smearing transition of glitch art) made from any video with ffmpeg and ffman (--vfx datamosh) - why a dropped keyframe does it, why MPEG-4 without B-frames, how to find the cuts with scdet, force a keyframe on each and drop it with the noise bitstream filter, how to let a mosh heal, how to put the frames back in time with their sound, at a constant or a varying rate, and what the codec costs in depth, colour and size. Use this whenever making, tuning, timing, mending or explaining a datamosh, an I-frame removal, a P-frame duplication or "bloom", a pixel-melt transition, when a cut will not melt, a mosh stutters every 600 frames, heals too soon, drifts from its sound or comes out in 8 bits, or when working on ffman's datamosh - even when the request only says "glitch transition", "remove the keyframes" or "make the clips bleed into each other".
---

# Datamosh

A video codec stores a whole picture now and then (an I-frame, a keyframe) and between them only what
moved and what changed (P-frames). Take the keyframe of a new scene away, and its P-frames move and
correct the picture that is still there, the old scene's: the old pixels swim with the new motion, and
the new scene comes in where its own blocks were stored whole. It is a decoder's fault made on
purpose: Bertrand Planes and Christian Jacquemin's DivXPrime (2006; Wikipedia, "Compression
artifact"), Takeshi Murata's "Monster Movie" (2005; Electronic Arts Intermix).

What is said of ffmpeg is read in its source (n9.0.2) or measured on ffmpeg 9.0.2;
[scripts/measure.py](scripts/measure.py) runs the commands below as written, then the mistakes, then
ffman's, and fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an
interpreter that imports ffman; it needs numpy).

## The two kinds

- **The keyframe removed**, at a cut: one scene melts into the next. This skill's, and ffman's.
- **A P-frame repeated**: one motion again and again, so the picture runs or blooms. ffmpeg's
  filters cannot repeat a packet; moshy's `pdupe` does ("Duplicates a P-frame at a given frame a
  certain amount"), on an AVI.

## The codec

A pass of its own, made to be broken, then read back and encoded as usual:

- **MPEG-4 part 2** (`mpeg4`, DivX's and Xvid's): its decoder goes on without the keyframe, and shows
  every frame that is left. ffmpeg's H.264 one melts too, but frames after the cut are lost.
- **No B-frames** (`-bf 0`): "they're not good for moshing" (moshy). They are stored out of order and
  refer to both sides of the cut.
- **No keyframe but one a cut.** `-sc_threshold 1000000000` stops the encoder's own at a change, and
  `-g 2147483647 -strict experimental` those at a distance: without `-strict`, ffmpeg takes any `-g`
  past 600 for 600 (`mpegvideo_enc.c`).
- **High quality** (`-q:v 2`): the smear is to be the motion's, not the blocks'.

It holds 8 bits at 4:2:0 and no alpha, 8191 pixels a side (13 bits), a pixel aspect of terms to 255.

## Building it

Melt, every cut `scdet` finds; then the sound put back:

```sh
ffmpeg -i in.mp4 -an -vf scdet -c:v mpeg4 -q:v 2 -bf 0 \
  -g 2147483647 -strict experimental -sc_threshold 1000000000 \
  -fps_mode passthrough -enc_time_base:v 1/60000 \
  -force_key_frames scd_metadata -bsf:v "noise=drop='key*gt(n\,0)'" mosh.mkv
```

```sh
# 30000/1001: the source's own rate
ffmpeg -i mosh.mkv -i in.mp4 -map 0:v -map "1:a?" -vf fps=30000/1001 -c:a copy out.mp4
```

- `scdet` marks a frame of a score of 10 or more: the lesser of its mean change from the frame before,
  of 100, and of how far that is from the last one's. A long fade is not marked, for each step is small
  and like the one before; one of a few frames is, and so is a flash, at both its ends. `scd_metadata` forces a keyframe on each so marked.
- The `noise` bitstream filter drops every keyframe but the first. The scene's first picture is lost
  with it: `fps` holds the frame before in its place. At a varying rate put
  `-fps_mode passthrough -enc_time_base:v 1/90000` in place of `-vf fps=...`: the frame before is shown
  for longer, and every other keeps its time.
- `-enc_time_base:v 1/60000`: MPEG-4 counts at most 65535 to a second, and its encoder otherwise takes
  a frame rate's own steps, onto which frames of a varying rate are rounded.
- ffmpeg takes a file's start off as it reads it: for a picture that began 0.52 s after its sound, put it
  back after `fps`: `-vf fps=30000/1001,settb=AVTB,setpts=PTS+0.52/TB`, with those two options too, for
  `setpts` leaves no rate to encode at. `-itsoffset`, before `fps`, is moved onto the rate's steps.

**By frame numbers**, to choose the cuts or to let one heal, `n` from 0: `-force_key_frames
"expr:not((n-37)*(n-52))"` and `noise=drop='not(n-37)'` melt the cut at frame 37 and heal 15 frames on,
where a kept keyframe brings the new scene whole.

## How it looks

What is seen after the cut is the new scene's motion and what the encoder could not say by motion:
blocks stored whole, and corrections. So a slow new scene melts for long, a busy one shows itself in
patches at once, and one all noise is stored whole and does not melt. Let the camera move after the cut
for more smear: what the new scene moves and corrects does not depend on the old one. With no motion
at all, nothing melts: the old picture stays, but for its corrections.

## Mistakes

- **Cuts by time.** `-force_key_frames 1.234567` on a rate as 30000/1001: where the text is rounded
  up, the frame falls before it, and the next one is made the keyframe. The new scene was then stored whole
  in a P-frame, and the cut does not melt. At 23.976, 29.97 and 60 frames a second, 6 of 12 did not.
- **`-g 9999`**: a keyframe each 600 frames all the same, dropped: a stutter amid a scene.
- **A long expression.** ffmpeg's nest at most 100 deep: a sum or a product of 101 terms is refused, "Cannot
  allocate memory". Halve it: `if(lt(n,900),...,...)`. Past 128 KiB Linux takes no argument: give a file,
  `-/force_key_frames keys.txt -/bsf:v drop.txt`.
- **Two frames at one time**, or within one 60000th of a second: the MPEG-4 encoder fails. First
  `settb=1/60000,select='isnan(prev_selected_pts)+gt(pts,prev_selected_pts)'`.
- **A mosh that heals the next one**: a heal past the next cut belongs to a scene already gone.
- **`-r` or `-fps_mode cfr` at an average rate**, on a phone's or a screen's video: frames lost where
  they came fast, repeated where slow.
- **`select` to remove keyframes.** A filter sees pictures, not packets: nothing is left to break.

## ffman's

`--vfx datamosh` (`effects/datamosh.py`), `datamosh:0.5` to heal half a second after each cut. After
the blur, the mosaic, the inversion, the lens and the halation, which are melted with the picture;
before the camcorder, the tape, the subtitles, the dither and the CRT, which are not. It scores every frame
first and counts the cuts in frames; keeps the source's rate, or its frames' own times where the rate
varies; does not put a picture that has no cut through MPEG-4, and says so (its transparency is left out all
the same); says when the depth, the colours or
the transparency are lost. A cut on the last frame is left: nothing follows to melt it.

## To check one

Compare frames with the source's: at the cut the frame before is repeated; the one after must be far
from the new scene's (if near, the keyframe was on the wrong frame, or the new scene too busy to melt); at a heal, near. The frames must
be as many. `measure.py` does it.
