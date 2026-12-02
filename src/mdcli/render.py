"""Render a parsed Markdown document to (optionally ANSI-colored) terminal text."""

import re

from . import parser as P
from .inline import InlineParser
from .text import (
    hard_wrap,
    render_spans,
    spans_width,
    split_lines,
    str_width,
    style_text,
    wrap,
)

DEFAULT_THEME = {
    "h1": ("1", "35"),
    "h2": ("1", "36"),
    "h3": ("1", "33"),
    "h4": ("1", "32"),
    "h5": ("1",),
    "h6": ("1", "2"),
    "heading_mark": ("2",),
    "bold": ("1",),
    "italic": ("3",),
    "strike": ("9",),
    "code": ("36",),
    "link": ("4", "34"),
    "url": ("2",),
    "image": ("35",),
    "bullet": ("33",),
    "task_done": ("32",),
    "task_open": ("2",),
    "quote": ("90",),
    "border": ("2",),
    "code_label": ("2", "3"),
    "table_header": ("1",),
    "html": ("2",),
}

ALERTS = {
    "NOTE": ("Note", ("1", "34")),
    "TIP": ("Tip", ("1", "32")),
    "IMPORTANT": ("Important", ("1", "35")),
    "WARNING": ("Warning", ("1", "33")),
    "CAUTION": ("Caution", ("1", "31")),
}
ALERT_RE = re.compile(r"^\[!(%s)\][ \t]*\n?" % "|".join(ALERTS), re.IGNORECASE)

BULLETS = "•◦▪"


def _token_styles():
    try:
        from pygments.token import (
            Comment,
            Generic,
            Keyword,
            Name,
            Number,
            Operator,
            String,
        )
    except ImportError:
        return None
    return [
        (Comment, ("2", "3")),
        (Keyword, ("35",)),
        (Operator.Word, ("35",)),
        (Name.Builtin, ("36",)),
        (Name.Function, ("34",)),
        (Name.Class, ("33",)),
        (Name.Decorator, ("33",)),
        (Name.Tag, ("34",)),
        (Name.Attribute, ("33",)),
        (String, ("32",)),
        (Number, ("36",)),
        (Generic.Deleted, ("31",)),
        (Generic.Inserted, ("32",)),
        (Generic.Heading, ("1",)),
        (Generic.Subheading, ("35",)),
    ]


class Renderer:
    def __init__(self, width=80, color=True, theme=None, highlight=True):
        self.width = max(int(width), 10)
        self.color = color
        self.theme = dict(DEFAULT_THEME, **(theme or {}))
        self.highlight = highlight
        self.inline = InlineParser(self.theme)
        self._depth = 0

    def render(self, doc):
        self.inline = InlineParser(self.theme, doc.refs)
        lines = self._blocks(doc.children, self.width)
        return "\n".join(line.rstrip() for line in lines) + "\n" if lines else ""

    # -- helpers ------------------------------------------------------------

    def _st(self, text, key):
        return style_text(text, self.theme[key], self.color)

    def _spans(self, spans):
        return render_spans(spans, self.color)

    def _blocks(self, blocks, width, loose=True):
        out = []
        for block in blocks:
            lines = self._block(block, width)
            if not lines:
                continue
            if out and loose:
                out.append("")
            out.extend(lines)
        return out

    def _block(self, block, width):
        if isinstance(block, P.Paragraph):
            return self._paragraph(block.text, width)
        if isinstance(block, P.Heading):
            return self._heading(block, width)
        if isinstance(block, P.CodeBlock):
            return self._code(block, width)
        if isinstance(block, P.BlockQuote):
            return self._quote(block, width)
        if isinstance(block, P.ListBlock):
            return self._list(block, width)
        if isinstance(block, P.Table):
            return self._table(block, width)
        if isinstance(block, P.Rule):
            return [self._st("─" * width, "border")]
        if isinstance(block, P.HtmlBlock):
            return self._html(block, width)
        raise TypeError("unknown block: %r" % (block,))

    # -- block renderers -----------------------------------------------------

    def _paragraph(self, text, width, style=()):
        spans = self.inline.parse(text, style)
        return [self._spans(line) for line in wrap(spans, width)]

    def _heading(self, block, width):
        style = self.theme["h%d" % block.level]
        prefix = ""
        if block.level >= 3:
            prefix = "#" * block.level + " "
        spans = self.inline.parse(block.text, style)
        lines = wrap(spans, width - len(prefix))
        out = []
        for k, line in enumerate(lines):
            lead = self._st(prefix, "heading_mark") if k == 0 else " " * len(prefix)
            out.append(lead + self._spans(line))
        if block.level <= 2:
            rule_width = max([spans_width(l) for l in lines] + [1])
            out.append(self._st(("═" if block.level == 1 else "─") * rule_width, "border"))
        return out

    def _code(self, block, width):
        label = " %s " % block.lang if block.lang else ""
        top = (
            self._st("╭─", "border")
            + self._st(label, "code_label")
            + self._st("─" * max(0, width - 2 - str_width(label)), "border")
        )
        out = [top]
        gutter = self._st("│ ", "border")
        continued = self._st("┆ ", "border")  # marks a wrapped continuation line
        inner = max(width - 2, 1)
        for line in self._highlight(block.code, block.lang):
            chunks = hard_wrap(line, inner) if line else [[]]
            for k, chunk in enumerate(chunks):
                out.append((continued if k else gutter) + self._spans(chunk))
        out.append(self._st("╰" + "─" * (width - 1), "border"))
        return out

    def _highlight(self, code, lang):
        """Return the code as a list of lines, each a list of spans."""
        if self.color and self.highlight and lang:
            lines = self._pygments(code, lang)
            if lines is not None:
                return lines
        plain = code.split("\n")
        if self.color and lang.lower() in ("diff", "patch"):
            styles = {"+": ("32",), "-": ("31",), "@": ("36",)}
            return [[(l, styles.get(l[:1], ()))] if l else [] for l in plain]
        return [[(l, ())] if l else [] for l in plain]

    def _pygments(self, code, lang):
        table = _token_styles()
        if table is None:
            return None
        from pygments.lexers import get_lexer_by_name
        from pygments.util import ClassNotFound

        try:
            lexer = get_lexer_by_name(lang, stripnl=False, ensurenl=False)
        except ClassNotFound:
            return None
        spans = []
        # Lexers match line-by-line on "\n"; add one so the last line lexes too.
        for ttype, value in lexer.get_tokens(code + "\n"):
            style = ()
            for parent, codes in table:
                if ttype in parent:
                    style = codes
                    break
            spans.append((value, style))
        lines = split_lines(spans)
        return lines[:-1] if len(lines) > 1 and not lines[-1] else lines

    def _quote(self, block, width):
        children = list(block.children)
        bar_style = self.theme["quote"]
        header = []
        first = children[0] if children else None
        if isinstance(first, P.Paragraph):
            m = ALERT_RE.match(first.text)
            if m:
                title, style = ALERTS[m.group(1).upper()]
                rest = first.text[m.end():].strip()
                children = ([P.Paragraph(rest)] if rest else []) + children[1:]
                header = [style_text(title, style, self.color)]
                bar_style = style[1:]  # alert color without bold
        inner = header + self._blocks(children, max(width - 2, 1))
        bar = style_text("│", bar_style, self.color)
        return [bar + " " + line if line else bar for line in inner]

    def _list(self, block, width):
        depth = self._depth
        self._depth += 1
        try:
            markers = []
            for k, item in enumerate(block.items):
                if item.checked is not None:
                    markers.append(("[✓]", "task_done") if item.checked else ("[ ]", "task_open"))
                elif block.ordered:
                    markers.append(("%d." % (block.start + k), "bullet"))
                else:
                    markers.append((BULLETS[depth % len(BULLETS)], "bullet"))
            # Ordered lists right-align their numbers; bullets/tasks size per item.
            widest = max(str_width(m) for m, _ in markers) + 1

            out = []
            for k, (item, (mark, key)) in enumerate(zip(block.items, markers)):
                if k and block.loose:
                    out.append("")
                mark_width = widest if block.ordered else str_width(mark) + 1
                inner_width = max(width - mark_width, 1)
                inner = self._blocks(item.children, inner_width, loose=block.loose) or [""]
                pad = mark_width - str_width(mark)
                if block.ordered and item.checked is None:
                    head = " " * (pad - 1) + self._st(mark, key) + " "
                else:
                    head = self._st(mark, key) + " " * pad
                out.append(head + inner[0])
                out.extend(" " * mark_width + line if line else "" for line in inner[1:])
            return out
        finally:
            self._depth -= 1

    def _table(self, block, width):
        ncol = len(block.header)
        header = [self.inline.parse(c, self.theme["table_header"]) for c in block.header]
        rows = [[self.inline.parse(c) for c in row] for row in block.rows]

        widths = [
            max([spans_width(header[c])] + [spans_width(r[c]) for r in rows] + [1])
            for c in range(ncol)
        ]
        available = width - (3 * ncol + 1)
        while sum(widths) > available:
            widest = max(range(ncol), key=lambda c: widths[c])
            if widths[widest] <= 3:
                break
            widths[widest] -= 1

        def border(left, mid, right):
            return self._st(left + mid.join("─" * (w + 2) for w in widths) + right, "border")

        vbar = self._st("│", "border")

        def row_lines(cells):
            wrapped = [wrap(cells[c], widths[c]) for c in range(ncol)]
            height = max(len(w) for w in wrapped)
            lines = []
            for r in range(height):
                parts = []
                for c in range(ncol):
                    line = wrapped[c][r] if r < len(wrapped[c]) else []
                    gap = max(widths[c] - spans_width(line), 0)
                    align = block.aligns[c] if c < len(block.aligns) else "left"
                    if align == "right":
                        left = gap
                    elif align == "center":
                        left = gap // 2
                    else:
                        left = 0
                    parts.append(" " * (left + 1) + self._spans(line) + " " * (gap - left + 1))
                lines.append(vbar + vbar.join(parts) + vbar)
            return lines

        out = [border("┌", "┬", "┐")]
        out.extend(row_lines(header))
        out.append(border("├", "┼", "┤"))
        for row in rows:
            out.extend(row_lines(row))
        out.append(border("└", "┴", "┘"))
        return out

    def _html(self, block, width):
        text = block.text.strip()
        if text.startswith("<!--") and text.endswith("-->"):
            return []
        style = self.theme["html"]
        out = []
        for line in block.text.split("\n"):
            for chunk in hard_wrap([(line, style)], width) if line else [[]]:
                out.append(self._spans(chunk))
        return out


def render(text, width=80, color=True, theme=None, highlight=True):
    """Render Markdown ``text`` for a terminal ``width`` columns wide."""
    return Renderer(width, color, theme, highlight).render(P.parse(text))
