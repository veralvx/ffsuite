"""The attach flow: bash's convert --add-subs -- the track added, every other stream copied."""

from pathlib import Path

from ffman.errors import refuse
from ffman.jobs.convert import covers, output, subtitles, tagging
from ffman.media.paths import ext_of, file_url, read_file, resolve_output
from ffman.media.probe import read
from ffman.media.run import Runner, note
from ffman.plan.encode import container_flags
from ffman.plan.request import ConvertOptions
from ffman.plan.streams import attach_streams, attachments, kept_metadata, subtitle_codec
from ffman.subs import script
from ffman.subs.ingest import PASSED_THROUGH, ingest, passed
from ffman.subs.srt import srt


def run(o: ConvertOptions, runner: Runner) -> None:
    """A soft subtitle track added, nothing re-encoded (bash's attach)."""
    subs, language = o.add_subs[0], (o.languages[0] if o.languages else None)
    media = read(o.input, runner)
    if media.video is not None and media.video.still is not None:
        parts = len(media.video.still.streams)
        refuse(f"--add-subs copies the picture, but this one is put together of {parts}: {o.input}")
    target = resolve_output(o.input, o.output, in_place=o.in_place, overwrite=o.overwrite)
    out_ext = ext_of(str(target))
    _ = subtitle_codec(out_ext, "srt")  # the container takes text subtitles: before reading them
    data = read_file(subs)
    transcript = ingest(subs, data)
    for line in transcript.notes:
        note(line)
    tags = tagging.metadata_file(
        o, runner, media, out_ext
    )  # after the flow's refusals, before any pass (F6)
    codec = subtitle_codec(out_ext, transcript.fmt)  # an ASS stays styled where it can (Matroska)
    if transcript.fmt in PASSED_THROUGH:
        track = str(runner.workdir / f"subs.{transcript.fmt}")
        copy = passed(data, subs).data
        if codec in PASSED_THROUGH:
            copy = script.attached(copy, media.duration)
        else:
            copy, left = script.converted(copy, media.duration, codec, muxed=False)
            note(f"{subs}: converted to {codec}, which holds no layout or effect of it: left out")
            if left:
                note(script.crowded(left))
        _ = Path(track).write_bytes(copy)
        empty = not script.shows(copy)
    else:
        track = str(runner.workdir / "subs.srt")
        # each text for the track's codec; UTF-8: ffmpeg drops a cue that is not (decode.c)
        written = srt(transcript.chunks, media.duration, codec=codec)
        _ = Path(track).write_bytes(written.encode())
        empty = not written
    if empty:
        note(f"{subs}: no text of it before the media's end: its track is empty")
    n = len(media.subtitles)  # the new track's index among the subtitles
    tagged = [f"-metadata:s:s:{n}", f"language={language}"] if language else []
    maps, copied = attach_streams(ext_of(o.input), out_ext, codec, media.subtitles)
    # an ASS's demuxer named: ffmpeg's probe reads a file's first MiB alone (PROBE_BUF_MAX), a
    # script after blank lines past it misread or none (measured, 8.1.2)
    named = ["-f", "ass"] if transcript.fmt in PASSED_THROUGH else []
    inputs = ["-i", file_url(o.input), *named, "-i", file_url(track)]
    extra, kept = kept_metadata(inputs, tags.path)
    data = output.data(runner, media, file_url(o.input), out_ext)
    whole = [*maps, "-map", "1:s:0", *data.args, *kept, "-c", "copy"]
    args = [*inputs, *extra, *whole, *copied, *tagged, *container_flags(out_ext)]
    labelled = tagging.tagging(runner, tagging.Given(media, o.input, tags.path), args, out_ext)
    attached = attachments(media, ext_of(o.input), out_ext)  # carried by the maps, within a family
    job = covers.Job(
        file_url(o.input),
        tuple(args),
        len(media.pictures),
        len(media.attachments) if attached.carry else 0,
    )
    cover = covers.kept(runner, media, out_ext, job)  # as every flow (3.15)
    for line in (
        *tags.notes,
        *data.notes,
        *cover.notes,
        *([attached.note] if attached.note else []),
        *labelled.notes,
    ):
        note(line)
    args = [*args, *cover.args, *labelled.args]
    output.write(runner, target, subtitles.read_first(runner, media, file_url(o.input), args))
