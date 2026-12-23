"""A transcript's markup -- tags, references, escapes, word stamps -- its words read without."""

import html
import re
from enum import Enum, auto
from typing import Final, NamedTuple

from subverter.colours import rgb

__all__ = [
    "LRC_LAST",
    "LRC_TIME",
    "REFERENCES",
    "STYLE",
    "TAG_OPENER",
    "WJ",
    "Drawn",
    "Markup",
    "decoded",
    "drawn",
    "literal",
    "lrc_time",
    "overridden",
    "unclosed",
    "unstamped",
    "untagged",
]

# a word joiner, drawn as nothing: what breaks characters a reader would read together, where its
# format has no escape
WJ: Final = "\u2060"
_OPENING: Final = re.compile(r"\\(?=[Nnh{}])")  # a backslash libass reads an escape at
# WebVTT's characters no text holds as they are (W3C, "WebVTT cue text span"), as references
REFERENCES: Final = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})
_TAG: Final = re.compile(r"<[^>]*>")  # <u>, <i>, <font ...>: SubRip's and WebVTT's, closed
_DECIMAL: Final = re.compile(r"&#([0-9]+);?")  # a decimal reference
_DIGITS_MAX: Final = 7  # a decimal reference's: 10**7 is past U+10FFFF
# ffmpeg 8.1's subrip decoder (htmlsubtitles.c, ff_htmlmarkup_to_ass), left to right: at a "{"
# (handle_open_brace), MicroDVD's style, {y:i}, dropped; and ASS's tags, but while one {\anN}
# alone has been met (scanbraces, exactly). At a "<" a tag follows (``_tag``): a "/" or not,
# then to the first ">", 127 characters at most, no "<" among them (scantag) -- any other "<",
# a character
TAG_OPENER: Final = r"<(?=(/?)([^<>]{0,127})>)"
_OPENER: Final = re.compile(rf"\{{|{TAG_OPENER}")
_TAG_OPENERS: Final = re.compile(TAG_OPENER)  # past the last "}", no "{" drops anything
STYLE: Final = r"[CcFfoPSsYy]:"
_STYLE: Final = re.compile(STYLE)
_ALIGNMENT: Final = re.compile(r"\{\\an[0-9]\}")
_LIKELY: Final = re.compile(r"[0-9A-Za-z_/]*")  # "likely a tag": each character of its name
_KNOWN: Final = frozenset(("font", "b", "i", "s", "u"))  # its tags: ASS's style, no text
_BREAKS: Final = frozenset(("br", "br/"))  # a line break: \N
_FONTS: Final = 16  # its stack of them, the text's own first
# a <font>'s attribute, after a space: a size, sscanf's %u; a colour, to a quote or a space; a face,
# to its quote, or bare to a space
_ATTRIBUTE: Final = re.compile(
    r' (?:size="?\+?([0-9]{1,9})|color="?([^" ]*)|face=(?:"([^"]*)|([^ ]*)))', re.IGNORECASE
)
# a colour of digits as ffmpeg takes one: after any "#"s, or a "0x", or of six or eight, bare
_HEXED: Final = re.compile(r"\A(?:#+|0x|(?=[0-9a-f]{6}(?:[0-9a-f]{2})?\Z))", re.IGNORECASE)
# libass 0.17.1's reading of an event's text, left to right: a "{" with a "}" after it opens a
# block, to the first "}" (ass_render.c); \N \n \h \{ \} its escapes (ass_get_next_char) --
# \n a space, as ffmpeg's script sets no WrapStyle (a break under 2); else a character, a
# backslash too (\t). Past the last "}" no block opens: there, the escapes alone, so no "{" is
# scanned to the end
_BLOCK_OR_ESCAPE: Final = re.compile(r"\{([^}]*)\}|\\([Nnh{}])")
_ESCAPE: Final = re.compile(r"\\([Nnh{}])")
_ESCAPES: Final = {"N": "\n", "n": " ", "h": "\u00a0", "{": "{", "}": "}"}
# an LRC stamp's time, ``mm:ss.xx`` -- minutes, then seconds, a decimal -- its lines' in brackets
# (``readers.lrc``), Enhanced LRC's words' in angle brackets (``unstamped``)
LRC_TIME: Final = r"([0-9]+):([0-9]+(?:[.][0-9]+)?)"
# an LRC's last line's length, ms, past its start or its last word stamp, where no empty line ends
# it: ffman's own (docs/decisions.md)
LRC_LAST: Final = 3000
_WORD_STAMP: Final = re.compile(rf"<{LRC_TIME}>")


class Markup(Enum):
    r"""How a reading's texts are marked up, and so what reads them.

    ``PLAIN``: not at all -- CSV's, TSV's and JSON's, as their writers write them.

    ``SUBRIP``: SubRip's, which ffmpeg's subrip decoder passes to ASS, its tags and ASS's off -- a
    ``{...}`` block hidden, ``\N`` a line break, ``\n`` a space, ``\h`` a no-break space, ``\{``
    ``\}`` braces -- read as ffmpeg and libass do by ``drawn``.

    ``WEBVTT``: WebVTT's, its tags off by ``untagged(..., webvtt=True)``, where ``&`` begins an
    HTML character reference (W3C WebVTT, the cue text tokenizer: "HTML character reference in
    data state") -- each run between tags ``decoded``, so a decoded ``<`` stays text.

    ``LRC``: plain but for Enhanced LRC's word stamps (``<mm:ss.xx>``), taken off by ``unstamped``.

    ``ASS``: an ASS's or SSA's, its override blocks and escapes as ``script.pieces`` reads them; how
    it is drawn, its style's too (``styled.ass``).
    """

    PLAIN = auto()
    SUBRIP = auto()
    WEBVTT = auto()
    LRC = auto()
    ASS = auto()


def decoded(text: str) -> str:
    """A WebVTT text run's HTML character references decoded: ``html.unescape``, bounded.

    A run between tags (WebVTT's tokenizer decodes none across one). ``html.unescape``
    follows HTML's table and numeric rules but drops C0 controls (tab, LF, FF and CR aside),
    DEL and noncharacters, which HTML keeps. A decimal one of more than 7 significant
    digits (past U+10FFFF) is U+FFFD unread: Python's int refuses past 4300 digits.
    """
    return html.unescape(_DECIMAL.sub(_bounded, text))


def _bounded(match: re.Match[str]) -> str:
    digits = match[1].lstrip("0") or "0"
    return "\ufffd" if len(digits) > _DIGITS_MAX else f"&#{digits};"


class Drawn(NamedTuple):
    """A SubRip text as ffmpeg and libass draw it; the override blocks libass hides, unbraced."""

    text: str
    blocks: tuple[str, ...]


def drawn(text: str) -> Drawn:
    r"""A SubRip text as mpv and an ffmpeg burn draw it: its tags and blocks off, its escapes read.

    ffmpeg's subrip decoder writes it as ASS (``overridden``): ASS's own tags off, its tags
    blocks, a ``<br>`` a line break. Then libass reads it: a block, ``{...}``, hidden -- tags, or
    its comment form, ``{text}``, which a tag's own ``}`` closes too (``{a<b>``); ``\N`` a line
    break, ``\n`` a space, ``\h`` U+00A0, ``\{`` and ``\}`` braces; any other backslash a character
    of its own (``_BLOCK_OR_ESCAPE``).
    VLC's subsdec reads ``\N``, ``\n`` and ``\h`` alike, but shows ``\{`` and a ``{text}``.
    """
    blocks: list[str] = []

    def read(found: re.Match[str]) -> str:
        block, escape = found.group(1, 2)
        if block is not None:
            blocks.append(block)
            return ""
        return _ESCAPES[escape]

    text = overridden(text)
    cut = text.rfind("}") + 1
    tail = _ESCAPE.sub(lambda found: _ESCAPES[found[1]], text[cut:])
    return Drawn(_BLOCK_OR_ESCAPE.sub(read, text[:cut]) + tail, tuple(blocks))


def literal(text: str) -> str:
    r"""``text``, its backslashes characters to libass: a word joiner after one it would read on."""
    return _OPENING.sub(r"\\" + WJ, text)


def overridden(text: str) -> str:
    r"""A SubRip text as the ASS ffmpeg's subrip decoder writes, read left to right as it reads it.

    At a ``{`` (``_STYLE``, ``_ALIGNMENT``), dropped to the first ``}`` after it, a backslash before
    the ``{`` or not: libass never reads that ``\{``. A ``{`` with no ``}`` after it drops nothing,
    nor does any after it. At a ``<`` a tag follows, its tag a block (``_tag``): ``<b>``
    ``{\b1}``, ``</b>`` ``{\b0}``; a ``<font>``'s size, colour and face ``{\fs}``, ``{\c}`` and
    ``{\fn}`` (``_Fonts``), a colour any of CSS's (``colours.rgb``), ``#f00`` and ``grey``, which
    ffmpeg refuses, too. Past the last ``}`` no ``{`` is sought, past the last ``>`` no ``<``;
    each read once, a tag's scan bounded.
    """
    fonts = _Fonts()
    kept: list[str] = []
    k = alignments = 0
    braces = text.rfind("}")
    end = max(braces, text.rfind(">") + 1)
    found = _OPENER.search(text, 0, end)
    while found is not None:
        start = found.start()
        if found[0] == "<":
            written, after = _tag(text, found, fonts)
            kept += [text[k:start], written]
            k = after
        elif start < braces:
            alignments += _ALIGNMENT.match(text, start) is not None
            tags = alignments != 1 and text.startswith("\\", start + 1)
            if tags or _STYLE.match(text, start + 1):
                kept.append(text[k:start])
                k = text.find("}", start + 2) + 1  # one there: neither "\\" nor ":" is a "}"
        at = max(k, start + 1)
        found = (_OPENER if at < braces else _TAG_OPENERS).search(text, at, end)
    return "".join(kept) + text[k:]


def _tag(text: str, found: re.Match[str], fonts: "_Fonts") -> tuple[str, int]:
    r"""What ffmpeg's subrip decoder writes for a ``<`` a tag follows, and where it goes on.

    Its name, after spaces, to the first space. A name it knows (``_KNOWN``): a block (``fonts``);
    ``br`` or ``br/``: a line break, ``\N``; else one "likely a tag", dropped: no space before its
    name, its name of ``_LIKELY``'s characters alone, and no ``<`` before the ``<`` (the last of a
    run, guillemets) unless it closes, ``</`` (``<v Bob>``, ``x<3 and y>2``'s ``3``). Else the
    ``<`` is a character (``1 < 2 and 3 > 2``, ``<<quote>>``, ``<c.yellow>``).
    """
    at, closing, tag = found.start(), found[1], found[2]
    after = at + 1 + len(closing) + len(tag) + 1  # past its ">"
    name = tag.lstrip(" ").partition(" ")[0]
    lower = name.lower()  # K, the Kelvin sign, alone lowers to ASCII from outside it: none of these
    alone = text[at - 1 : at] != "<" or closing != ""
    likely = alone and tag[:1] != " " and _LIKELY.fullmatch(name) is not None
    if lower in _BREAKS:
        return "\\N", after
    if lower in _KNOWN:
        return fonts.written(lower, tag, closing=closing != ""), after
    if likely:
        return "", after
    return "<", at + 1


class _Fonts:
    r"""The ``<font>``s open in a text, as the decoder keeps them (``ff_htmlmarkup_to_ass``).

    Each within the one before it, its size, colour and face by the tags they are written as
    (``fs``, ``c``, ``fn``). A tag of one letter is on or off, whatever is open.
    """

    def __init__(self) -> None:
        self._open: list[dict[str, str]] = [{}]  # the text's own first: no attribute

    def written(self, name: str, tag: str, *, closing: bool) -> str:
        """The blocks a known tag is written as: ``name``, lower-cased, of ``tag``, whole."""
        if name != "font":
            return f"{{\\{name}{int(not closing)}}}"
        blocks: list[tuple[str, str]] = []
        if closing and len(self._open) > 1:
            ended = self._open.pop()
            before = self._open[-1]
            blocks = [
                (key, before.get(key, ""))
                for key in ("fs", "c", "fn")
                if ended.get(key) and ended[key] != before.get(key)
            ]
        elif not closing and len(self._open) < _FONTS:
            blocks = _attributes(tag)
            self._open.append(self._open[-1] | dict(blocks))
        return "".join(f"{{\\{key}{value}}}" for key, value in blocks)


def _attributes(tag: str) -> list[tuple[str, str]]:
    """A ``<font>``'s attributes as the tags they are written as, in turn; one not read, none.

    A colour's alpha, after a ``@``, is dropped, as ffmpeg drops it.
    """
    found: list[tuple[str, str]] = []
    for match in _ATTRIBUTE.finditer(tag):
        size, colour, quoted, face = match.groups()
        if size:
            found.append(("fs", size))
        elif colour is not None:
            if read := rgb(_HEXED.sub("#", colour.partition("@")[0])):
                found.append(("c", f"&H{int(read[5:] + read[3:5] + read[1:3], 16):X}&"))
        else:
            found.append(("fn", quoted or face or ""))
    return found


def untagged(text: str, *, into: str = "", webvtt: bool = False) -> str:
    """``text`` without its tags: each ``into``.

    ``webvtt``: its tags as the W3C's cue text tokenizer reads them -- one no ``>`` closes runs
    to the text's end (``unclosed``), as Chromium 141 and ffmpeg 8.1.2 show it; else that
    ``<`` is text, as ffmpeg's subrip decoder shows it. Past the last ``>`` no tag is sought:
    ``_TAG`` would scan to the end from each ``<`` there, its steps the square of their count.
    """
    end = text.rfind(">") + 1
    rest = unclosed(text) if webvtt else ""
    return _TAG.sub(into, text[:end]) + text[end : len(text) - len(rest)] + (into if rest else "")


def lrc_time(ms: int) -> str:
    """``ms``, from 0, as an LRC stamp's time: hundredths, or its ms where not whole ones."""
    fraction = f"{ms % 1000:03d}".removesuffix("0")
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}.{fraction}"


def unstamped(text: str) -> str:
    """An LRC text without its Enhanced LRC word stamps, ``<mm:ss.xx>``, each word's start.

    As Jellyfin 12.2 (LrcParser 2025.623.0) shows it, reading them as word times -- on a line of one
    stamp alone, else text -- and Navidrome 0.64.2, but for the text before a line's first, which it
    drops; ffmpeg 8.1.2 shows them as text. Their grammar the line stamps' (``LRC_TIME``). Every
    other character as written -- a tag, a brace, a backslash, a reference -- as ffmpeg's,
    Jellyfin's and, but for the HTML it takes off, Navidrome's.
    """
    return _WORD_STAMP.sub("", text)


def unclosed(text: str) -> str:
    """A WebVTT text's tag no ``>`` closes, to the text's end (``untagged``); else empty.

    It opens at the first ``<`` after the last ``>``.
    """
    start = text.find("<", text.rfind(">") + 1)
    return text[start:] if start >= 0 else ""
