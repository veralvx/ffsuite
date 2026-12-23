"""The subtitle file flow (spec 3.16): a subtitle file read, written as another (``subverter``)."""

from dataclasses import replace

import subverter

from ffman.errors import refuse
from ffman.jobs.text import tell, write_text
from ffman.media.paths import ext_of, read_file, resolve_output
from ffman.media.run import Runner
from ffman.plan.request import JSON_FORMATS, ConvertOptions


def run(o: ConvertOptions, runner: Runner) -> None:
    """Read the input's cues, write them in the output's format, each loss a note."""
    target = resolve_output(o.input, o.output, in_place=o.in_place, overwrite=o.overwrite)
    reading = subverter.read(ext_of(o.input), read_file(o.input), o.input)
    ext = ext_of(o.input if o.output is None else o.output)  # as named, not a link's target
    fmt = JSON_FORMATS[o.json_preset or "whisper-cli"] if ext == "json" else ext
    try:
        written = subverter.write(fmt, reading, o.subs_by)
    except subverter.Error as error:  # what was read may say why: a line of words dropped
        refuse(str(error), reading.notes)
    notes = (*reading.notes, *written.notes)
    # a file's head alone -- a WebVTT's signature, a CSV's columns -- is no subtitles
    if written.text == subverter.write(fmt, replace(reading, cues=()), o.subs_by).text:
        refuse(f"no timed text found in: {o.input}", notes)
    tell(notes)
    write_text(written.text, target, runner)
