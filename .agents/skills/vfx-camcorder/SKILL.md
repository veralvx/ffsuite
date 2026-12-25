---
name: vfx-camcorder
description: The camcorder or VCR look's on-screen display (a home video's date and time stamp, a running clock, PLAY, the tape counter, SP) made over any video with ffmpeg (drawtext or an ASS script) and ffman (--vfx camcorder) - what real Sony, Panasonic, JVC, RCA, GE and Canon camcorders showed, in what format, order and corner, what was recorded on the tape and what the player drew, how to run a clock from a given second past midnight, and where a file says it was recorded (creation_time in UTC, an iPhone's com.apple.quicktime.creationdate in its own zone, Android's written at the end). Use this whenever making, tuning, checking or explaining a camcorder, VHS or 90s home-video timestamp, date stamp, PLAY overlay, tape counter or burned-in clock, when the stamp shows the wrong hour or day, overlaps on a vertical video, is stretched, or disappears before the end, or when working on ffman's camcorder - even when the request only says "add a retro date", "make it look like an old home video" or "burn the time in".
---

# Camcorder

Two displays, seen together when a tape is played:

- **The stamp**, recorded in the picture for good: the date, the time, a title. "Only the Date and/or
  Time are recorded" (Panasonic PV-L751, p. 47); "no indicator in the viewfinder is recorded" but them
  (Sony CCD-TR42, p. 20).
- **The player's own**, drawn over it: the mode, the tape speed, the counter.

So a stamp with PLAY is a tape played back; REC and a battery are a viewfinder, never on a tape.

The manuals are read as page images, on archive.org but where said. What is said of ffmpeg and ffman is
measured on ffmpeg 9.0.2: [scripts/measure.py](scripts/measure.py) runs the commands below as written,
measures ffprobe's rates and ffman's stamp, and fails on a difference (`python3 scripts/measure.py [FFMPEG [PYTHON]]`, `PYTHON` an
interpreter that imports ffman; it needs numpy).

## What they showed

| Camcorder (its example's year)                | Stamp                           | Where            |
| --------------------------------------------- | ------------------------------- | ---------------- |
| Sony CCD-TRV16 to 46 (1999), CCD-TR517 (2000) | `JUL  4 1999` over `5:30:00 PM` | bottom right     |
| Sony CCD-TR83 (1995)                          | `JUL. 4 1995` or `5:30:00 PM`   | bottom right     |
| Panasonic PV-A228 (1998), PV-L751 (2001)      | `12:00:00AM` over `JAN  1 1998` | bottom left      |
| Panasonic PV-400 (1988)                       | `JAN. 1 1988`                   | bottom left      |
| GE CG709 (1995)                               | `10:30AM` over `NOV.18 1995`    | bottom left      |
| RCA Pro 807 (1992)                            | `AM 12:00:00` over `1. 1.1992`  | bottom right     |
| JVC GR-AXM220 (1999)                          | `DEC 25.99  AM 10:25:00`        | bottom, one line |
| Canon E77 (1988)                              | `16. JUN. 1988`, `12:55 AM`     | bottom left      |

- **No zero before a day or an hour**, in any of them: the day's place is blank. `JUL 04` and `05:30`
  are a computer's.
- **The period** after a month comes and goes, even in one manual. None shows May's, which is whole.
- **Of the player's**: the speed is `SP`, `LP` or `EP` (Panasonic's `SLP`); the counter `0:00:00`, older
  ones `0000`; the mode the word `PLAY` (Panasonic, RCA) or a triangle alone (Sony CCD-FX310), top
  right (JVC, Sony) or top left (Panasonic PV-4611), and gone after 4 or 5 seconds (the PV-4611, JVC
  HR-VP434U). The word and the
  triangle together were in no manual read: that is how the look is remembered, not how one was.
- **The letters** came from a character generator: 24 columns by 12 rows of 12 by 18 dots, white, framed
  in black a dot wide (NEC µPD6464A, µPD6466, the second "camera-contained"). A row is 18 of a field's
  240 lines: 7.5% of the height.
- **From the edges**: no sheet gives a margin. Titles were kept 10% in (SMPTE RP 27.3), today's graphics
  5% (EBU R 95).

## When it was recorded

- `creation_time` is meant in UTC (QuickTime File Format), and ffprobe prints it with a `Z` whatever it is:
  "digital cameras often store local time values instead" (ExifTool). Nothing in the value tells.
- **Android's is the end**, not the start: its `MPEG4Writer` writes the time as it closes the file.
- **`com.apple.quicktime.creationdate`** is an iPhone's own time where it was, its offset after it
  (an iPhone 15 Pro's, in the documentation of the Rust library nom-exif: `2023-11-02T19:58:34+08:00`;
  others have no colon): the hour the person filming saw. ffprobe gives it under that name.
  Prefer it, and take its clock as it stands. A copy by ffmpeg (`-c copy`) drops it, unless told
  `-movflags use_metadata_tags`.
- Matroska's is when the file was muxed (RFC 9559).

So a stamp made from a file's times is a guess worth checking: give the date and time where you know them.

## Building it

A clock from a second, `946684790` the 31st of December 1999, 11:59:50 PM (`date -u -d '1999-12-31
23:59:50' +%s`), which turns the date at midnight. The texts are in files, for two levels of escaping
fewer:

```sh
printf '%s' '%{pts:gmtime:946684790:%-I\:%M\:%S %p}' > time.txt
printf '%s' '%{pts:gmtime:946684790:%^b %e %Y}' > date.txt
ffmpeg -i in.mp4 -vf "drawtext=textfile=time.txt:font=monospace:fontsize=h/18:fontcolor=white:borderw=3:x=w-tw-h/18:y=h*17/18-h/15-lh,drawtext=textfile=date.txt:font=monospace:fontsize=h/18:fontcolor=white:borderw=3:x=w-tw-h/18:y=h*17/18-lh" -c:a copy out.mp4
```

- `gmtime`, not `localtime`: the second is a wall's clock counted as UTC's, and no zone then moves it.
- `%e` (a blank for a zero) is standard; the `-` of `%-I` (no zero) and the `^` of `%^b` (capitals) are
  glibc's.
- The counter: `'%{pts:gmtime:0:%-H\:%M\:%S}'`, to a day.
- On an upright picture the size, the margins and the step between the lines are the width's:
  `fontsize=w/18:x=w-tw-w/18:y=h-w/18-w/15-lh`, the date's `y=h-w/18-lh`.

**An ASS script** does it with one filter (`ass`), a line a second: ffman's way. libass draws what is on
at a time and passes over the rest: 36,000 seconds of it cost some tenths of a millisecond a frame.

## Mistakes

- **Sized by the height** on an upright video: at 9:20 the counter covered PLAY's triangle, and the date SP.
- **Sized by the stored pixels** where they are not square: the margins, and a drawn triangle, twice as
  wide at 2:1.
- **A clock to the length ffprobe tells**: of a raw H.264 it tells 25 frames a second at any rate, and
  one of 15 lost its stamp after three fifths.
- **A script that names no matrix**: on RGB its white is drawn 235. `YCbCr Matrix: None`.
- **A zone applied twice**, or a viewer's zone given to a phone's own time.

## ffman's

`--vfx camcorder`, `camcorder:date=1999-12-31,time=23:59:50` (`effects/camcorder.py`): PLAY and a
triangle top left, the counter top right, SP bottom left, the time over the date bottom right (`5:30:00
PM`, `JUL  4 1999`), for the whole clip. IBM Plex Mono Bold, which it carries, white with a black edge and
a light shadow. The words and the corner are Sony's, which put the date above; the time above is
Panasonic's and RCA's: no one camcorder's stamp. Sizes are of the shorter side as shown: letters 64 of 1080 lines, a little under a character
generator's 81, so that a modern picture is less covered; margins 60, 5.6% of that side.

It starts at the iPhone's date, else at `creation_time` in this machine's zone, else now; `date` and `time`
each replace their part. After the blur, the lens, the halation and the mosh, which do not touch it; before
the tape (`vhs`), the subtitles, the dither and the CRT, which draw it with the picture.
