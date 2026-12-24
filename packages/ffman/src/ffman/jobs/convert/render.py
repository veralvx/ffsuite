"""The render: the picture's graph, the streams kept, the output's encoding."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from ffman.effects.stages import Effects
from ffman.graph import Open
from ffman.graph.gif import FASTEST, gif_tail
from ffman.graph.source import opaque_format, transparent, without_alpha
from ffman.jobs.convert import covers, output, subtitles, tagging
from ffman.media.paths import ext_of, file_url
from ffman.media.probe import Media, Video
from ffman.media.run import Runner, note
from ffman.plan.encode import (
    alpha_notes,
    attachment_args,
    audio_args,
    container_flags,
    ffv1_slices,
    gif_args,
    holds_alpha,
    image_args,
    lossless_args,
    lost_notes,
)
from ffman.plan.outputs import Output, image_encoder
from ffman.plan.request import ConvertOptions
from ffman.plan.streams import (
    Attachments,
    Sound,
    attachments,
    kept_metadata,
    lossless,
    sound,
)

ONE_FRAME: Final = ("-frames:v", "1", "-update", "1")  # one picture, written over each time


@dataclass(frozen=True, slots=True)
class Passes:
    """What the effects' own passes give the render: its inputs, its picture, its output options."""

    plain: list[str]  # before the source: ffmpeg's C alone, for a small picture's blur
    inputs: list[str]  # after the source: the mosh pass's file, the palette
    graph: Open
    output: list[str]  # after the mosh: a constant frame rate


@dataclass(frozen=True, slots=True)
class GifEncoding:
    """A GIF: its frames alone, no other stream (bash's gif_encoder)."""


@dataclass(frozen=True, slots=True)
class ImageEncoding:
    """One picture, by its format's encoder (bash's image_encoder)."""

    encoder: str


@dataclass(frozen=True, slots=True)
class VideoEncoding:
    """The picture losslessly, the sound, the subtitles kept, the attachments carried."""

    codec: str
    audio: Sound
    subtitles: output.Kept
    attached: Attachments
    streams: tuple[str, ...]  # the picture's and the sound's, as the trial held them


type Encoding = GifEncoding | ImageEncoding | VideoEncoding


def encoding(
    o: ConvertOptions, runner: Runner, media: Media, kind: Output, out_ext: str
) -> Encoding:
    """How the render encodes ``kind``: decided -- and refused -- before any work."""
    if kind is Output.GIF:
        return GifEncoding()
    if kind is Output.IMAGE:
        return ImageEncoding(image_encoder(out_ext))
    found = output.encoders(runner)
    codec = lossless(o, media, found)
    audio = sound(o, media, found)
    kept_subtitles = subtitles.kept(runner, media, file_url(o.input), out_ext)
    attached = attachments(media, ext_of(o.input), out_ext)
    held = (  # the encoder into the container: asked of ffmpeg before any pass (spec 3.11)
        output.Held(
            "video",
            output.lossless_picture(runner, media, codec, out_ext),
            codec,
            o.video_codec is not None,
        ),
        output.Held(
            "audio",
            ["-map", "0:a?", *audio_args(audio.codec, audio.encoder, audio.channels)],
            output.named(o.audio_codec, media.audio),
            o.audio_codec != "copy",
        ),
    )
    inputs = ["-i", file_url(o.input)]
    output.check_held(runner, out_ext, inputs, held, container_flags(out_ext))
    streams = tuple(arg for kind in held for arg in kind.args)  # held: the tags' trial's too
    return VideoEncoding(codec, audio, kept_subtitles, attached, streams)


def clear(o: ConvertOptions, encoded: Encoding, video: Video, out_ext: str) -> bool:
    """Whether the output keeps a transparency of the source's (a GIF's pixel: clear or opaque)."""
    if not transparent(video) or _moshed(o):
        return False
    if isinstance(encoded, GifEncoding):
        return True
    codec = encoded.encoder if isinstance(encoded, ImageEncoding) else encoded.codec
    return holds_alpha(codec, out_ext, video.pixels)


@dataclass(frozen=True, slots=True)
class Render:
    """What the last pass needs: where, its encoding, the source's streams, the picture's graph."""

    target: Path
    encoding: Encoding
    media: Media
    video: Video
    fx: Effects
    passes: Passes
    applied: tagging.Applied  # --metadata's or an attached one (3.10, 3.14)


def run(o: ConvertOptions, runner: Runner, r: Render) -> None:
    """The last pass, as bash's resize and overlay both ended: GIF, image, or the video."""
    inputs = [*r.passes.plain, "-i", file_url(o.input), *r.passes.inputs]
    extra, kept = kept_metadata(inputs, r.applied.path)  # a GIF, an image: none (3.10)
    match r.encoding:
        case GifEncoding():
            rate = r.video.base_rate()
            clear = transparent(r.video)
            for line in () if _moshed(o) else alpha_notes(r.video, "gif", "gif"):
                note(line)
            frames = gif_tail(r.passes.graph, o.loop, r.fx.labels, rate=rate, clear=clear)
            constant = r.passes.output if rate is None or rate <= FASTEST else []
            args = [*_filtered(inputs, frames), *gif_args(o.loop), *constant]
        case ImageEncoding(encoder):
            for line in lost_notes(r.video, encoder, ext_of(str(r.target))):
                note(line)
            one = [*ONE_FRAME, *image_args(encoder)]
            args = [*_filtered(inputs, r.passes.graph), *one]
        case _:  # the union's last, a VideoEncoding: the checker narrows it, nothing falls through
            codec, audio = r.encoding.codec, r.encoding.audio
            clear = transparent(r.video)
            seen = (
                replace(r.video, pix_fmt=opaque_format(r.video))
                if clear and _moshed(o)
                else r.video
            )
            told, attached = r.encoding.subtitles, r.encoding.attached
            source = ["-i", file_url(o.input)]
            flags = container_flags(ext_of(str(r.target)))
            whole = [*source, *extra, *r.encoding.streams, *kept, *flags]
            given = tagging.Given(r.media, o.input, r.applied.path)
            tagged = tagging.tagging(runner, given, whole, ext_of(str(r.target)))
            carried_t = len(r.media.attachments) if attached.carry else 0
            job = covers.Job(
                file_url(o.input), tuple(whole), 1, carried_t
            )  # one picture: the graph's
            cover = covers.kept(runner, r.media, ext_of(str(r.target)), job)
            for line in (
                *r.applied.notes,
                *lost_notes(seen, codec, ext_of(str(r.target))),
                *output.unrendered(r.media),
                *told.notes,
                *cover.notes,
                *([attached.note] if attached.note else []),
                *tagged.notes,
            ):
                note(line)
            # the effects' frame: bash's ${TW:-$FW}
            slices = ffv1_slices(runner.cores, r.fx.frame.width, r.fx.frame.height)
            bared = output.opaque(r.video, codec, ext_of(str(r.target)))
            if seen != r.video:  # else an alpha all opaque, for which HEVC halves the colours
                bared = without_alpha(r.video)
            args = [
                *_filtered([*inputs, *extra], r.passes.graph.then(*bared)),
                *_own(r.video),
                *["-map", "0:a?"],
                *told.args,
                *attachment_args(carry=attached.carry),
                *kept,
                *tagged.args,  # after kept: its chapters, theirs
                *lossless_args(
                    codec,
                    time_base=r.video.time_base,
                    slices=slices,
                    full=r.video.color_range == "pc",
                ),
                *audio_args(audio.codec, audio.encoder, audio.channels),
                *cover.args,  # after the encoder: its -c:v:1 copy the cover's alone
                *container_flags(ext_of(str(r.target))),
                *r.passes.output,
            ]
            args = subtitles.read_first(runner, r.media, file_url(o.input), args)
    output.write(runner, r.target, args)


def _moshed(o: ConvertOptions) -> bool:
    """Whether a mosh ran, whose MPEG-4 holds no transparency: told where it ran."""
    return any(asked.effect.name == "datamosh" for asked in o.effects)


def _own(video: Video) -> list[str]:
    """The picture's own tags and marks: from a filtergraph ffmpeg knows no stream to copy."""
    marks = ["-disposition:v:0", "+".join(video.marks)] if video.marks else []
    return [*tagging.metadata(video.tags, ":s:v:0"), *marks]


def _filtered(inputs: list[str], graph: Open) -> list[str]:
    """The inputs, the picture through ``graph``, mapped (bash: ``[$VSRC]$vf[v]``, ``-map [v]``)."""
    return [*inputs, *mapped(graph)]


def mapped(graph: Open) -> list[str]:
    """``graph`` closed into [v], and [v] mapped."""
    return ["-filter_complex", graph.close("v").render(), "-map", "[v]"]
