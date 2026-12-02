"""Terminal text helpers: display width, styled spans, and wrapping.

Inline content is represented as a list of *spans*: ``(text, style)`` tuples,
where ``style`` is a tuple of SGR codes such as ``("1", "35")``.  Keeping text
and styling separate lets us measure and wrap text before any escape codes are
emitted, so wrapping never breaks inside an escape sequence and every output
line carries its own complete styling.
"""

import re
import unicodedata

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_ZERO_WIDTH = {"​", "‌", "‍", "⁠", "﻿"}


def char_width(ch):
    """Number of terminal columns a single character occupies."""
    if ch in _ZERO_WIDTH or unicodedata.combining(ch):
        return 0
    code = ord(ch)
    if code < 32 or 0x7F <= code < 0xA0:
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def str_width(text):
    """Display width of ``text``, ignoring ANSI escape sequences."""
    return sum(char_width(ch) for ch in ANSI_RE.sub("", text))


def spans_width(spans):
    return sum(str_width(text) for text, _ in spans)


def spans_text(spans):
    return "".join(text for text, _ in spans)


def style_text(text, style, color=True):
    """Wrap ``text`` in SGR codes for ``style`` (no-op without color)."""
    if not color or not style or not text:
        return text
    return "\x1b[%sm%s\x1b[0m" % (";".join(style), text)


def render_spans(spans, color=True):
    """Turn a list of spans into a single (possibly ANSI-styled) string."""
    out = []
    buf = []
    current = None
    for text, style in spans:
        if style != current:
            if buf:
                out.append(style_text("".join(buf), current, color))
                buf = []
            current = style
        buf.append(text)
    if buf:
        out.append(style_text("".join(buf), current, color))
    return "".join(out)


def split_lines(spans):
    """Split spans on ``\\n`` into a list of lines (each a list of spans)."""
    lines = [[]]
    for text, style in spans:
        for k, part in enumerate(text.split("\n")):
            if k:
                lines.append([])
            if part:
                lines[-1].append((part, style))
    return lines


def hard_wrap(spans, width):
    """Split one line of spans into chunks no wider than ``width`` columns."""
    width = max(width, 1)
    lines = [[]]
    used = 0
    for text, style in spans:
        piece = []
        for ch in text:
            w = char_width(ch)
            if used + w > width and used > 0:
                if piece:
                    lines[-1].append(("".join(piece), style))
                    piece = []
                lines.append([])
                used = 0
            piece.append(ch)
            used += w
        if piece:
            lines[-1].append(("".join(piece), style))
    return lines


_WS_SPLIT = re.compile(r"(\n|[ \t]+)")


def wrap(spans, width):
    """Word-wrap spans to ``width`` columns.

    Runs of whitespace collapse to a single space, ``\\n`` forces a line
    break, and words longer than the width are split hard.  Returns a list of
    lines, each a list of spans.
    """
    width = max(width, 1)

    # Tokenise into words (lists of adjacent non-space spans), spaces, breaks.
    units = []
    word = []
    for text, style in spans:
        for part in _WS_SPLIT.split(text):
            if not part:
                continue
            if part == "\n" or part.isspace():
                if word:
                    units.append(("word", word))
                    word = []
                if part == "\n":
                    units.append(("break", None))
                else:
                    units.append(("space", (" ", style)))
            else:
                word.append((part, style))
    if word:
        units.append(("word", word))

    lines = []
    line = []
    used = 0
    space = None
    for kind, value in units:
        if kind == "break":
            lines.append(line)
            line, used, space = [], 0, None
            continue
        if kind == "space":
            if line:
                space = value
            continue
        w = spans_width(value)
        gap = 1 if space else 0
        if line and used + gap + w <= width:
            if space:
                line.append(space)
            line.extend(value)
            used += gap + w
        else:
            if line:
                lines.append(line)
                line, used = [], 0
            if w <= width:
                line = list(value)
                used = w
            else:
                chunks = hard_wrap(value, width)
                lines.extend(chunks[:-1])
                line = chunks[-1]
                used = spans_width(line)
        space = None
    if line or not lines:
        lines.append(line)
    return lines
