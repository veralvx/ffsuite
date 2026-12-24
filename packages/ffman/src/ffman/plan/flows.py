"""Which job a convert command is: its flow, from its options alone (spec 3.8).

What a bash command did -- resize, overlay, attach or convert (YouTube) -- is
chosen here; what no bash command did is refused, for now.
"""

from enum import Enum, auto

from ffmeta.files import check_output, is_metadata
from subverter import FORMATS

from ffman.errors import refuse
from ffman.media.paths import ext_of
from ffman.plan.request import ConvertOptions


class Flow(Enum):
    """Which bash command a job does; or a subtitle or metadata file's (New, spec 3.16, 3.9)."""

    SUBTITLES = auto()  # a subtitle file into another, or into plain text
    METADATA = auto()  # a metadata file in or out
    PICTURE = auto()  # resize; overlay with --burn-subs
    TRACKS = auto()  # attach
    REMUX = auto()  # another container, a codec, --metadata: the rest copied (New, spec 3.11)
    YOUTUBE = auto()  # convert --preset youtube


def _picture_options(o: ConvertOptions) -> list[str]:
    """The options only the picture flow reads (its GIF's loop too), as named to the user."""
    given = [
        ("-w", o.width is not None),
        ("-H", o.height is not None),
        ("-a", o.aspect is not None),
        ("-b", o.bblur_on),
        ("-r", o.resize_mode != "fit"),
        ("--vfx", bool(o.effects)),
        ("--burn-subs", o.burn_subs is not None),
        ("--loop", o.loop == "loop"),
        ("--loop-reverse", o.loop == "reverse"),
    ]
    return [name for name, on in given if on]


def _codec_options(o: ConvertOptions) -> list[str]:
    given = [
        ("--video-codec", o.video_codec is not None),
        ("--audio-codec", o.audio_codec != "copy"),
        ("--lossless", o.lossless),
    ]
    return [name for name, on in given if on]


def _alone(o: ConvertOptions, kind: str) -> None:
    """Refuse a media file's options in a job of text files, a ``kind`` file's."""
    given = [
        *_picture_options(o),
        *_codec_options(o),
        *(["--metadata"] if o.metadata is not None else []),
        *(["--add-subs"] if o.add_subs else []),
        *(["--preset youtube"] if o.preset == "youtube" else []),
    ]
    if given:
        refuse(f"a {kind} file is a job of its own: {given[0]} cannot be added")


def _makes_subtitles(o: ConvertOptions, output_ext: str) -> bool:
    """Whether a subtitle file is made into one, or into a .txt -- its words, no preset asked.

    A .txt into one too: its reader's to refuse, saying why.
    """
    source = ext_of(o.input)
    if output_ext == "txt":
        return source in FORMATS and o.text_preset is None
    return output_ext in FORMATS and source in (*FORMATS, "txt")


def _metadata_only(o: ConvertOptions, output_ext: str) -> None:
    """A metadata job: its output a metadata file, no other option, a preset a .txt's alone."""
    if not is_metadata(output_ext):
        refuse(f"a metadata file makes a metadata file: {o.output}")
    _alone(o, "metadata")
    check_output(output_ext, o.text_preset)


def _text_flow(o: ConvertOptions, output_ext: str) -> Flow | None:
    """The job of a subtitle or a metadata file (spec 3.16, 3.9), its options its own; or none."""
    subtitles = _makes_subtitles(o, output_ext)
    if o.subs_by is not None and not subtitles:
        refuse("--subs-by needs subtitles converted to subtitles")
    if o.json_preset is not None and not (subtitles and output_ext == "json"):
        refuse(f"--preset {o.json_preset} needs subtitles converted to a .json")
    if not subtitles and (is_metadata(ext_of(o.input)) or is_metadata(output_ext)):
        _metadata_only(o, output_ext)
        return Flow.METADATA
    if o.text_preset is not None:
        refuse(f"--preset {o.text_preset} is for a .txt output")
    if not subtitles:
        return None
    _alone(o, "subtitle")
    if output_ext == "ssa":
        refuse("an .ssa is read, never written: give an .ass output")
    return Flow.SUBTITLES


def select_flow(o: ConvertOptions) -> Flow:
    """The job's flow, from its options alone (before the file is probed)."""
    # the default output, and --in-place's, keep the input's extension
    output_ext = ext_of(o.input if o.in_place or o.output is None else o.output)
    text = _text_flow(o, output_ext)
    if text is not None:
        return text
    picture = _picture_options(o)
    if o.preset is not None:
        extra = [*picture, *(["--add-subs"] if o.add_subs else [])]
        if extra:
            refuse(f"--preset youtube is a job of its own: {extra[0]} cannot be added, for now")
        return Flow.YOUTUBE
    if o.add_subs:
        extra = [*picture, *_codec_options(o)]
        if extra:
            refuse(
                f"--add-subs copies the picture and the sound: {extra[0]} cannot be added, for now"
            )
        return Flow.TRACKS
    sized = o.width is not None or o.height is not None or o.aspect is not None
    if not sized and (o.bblur_on or o.resize_mode != "fit"):
        refuse("--bblur and --resize-mode need a size or a ratio to resize to (-w, -H or -a)")
    if not (sized or o.effects or o.burn_subs is not None):
        if output_ext != ext_of(o.input) or _codec_options(o) or o.metadata is not None:
            return Flow.REMUX
        if o.loop != "once" and output_ext != "gif":
            refuse("--loop and --loop-reverse need a .gif output")
        asks = "a size (-w, -H, -a), an effect (--vfx), subtitles (--burn-subs, --add-subs)"
        refuse(f"convert: nothing to do: give {asks}, another container, a codec or --preset")
    return Flow.PICTURE
