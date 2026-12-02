"""Block-level Markdown parser (CommonMark-ish, with GFM tables and task lists).

The parser turns source text into a small tree of block nodes.  Inline content
(emphasis, links, code spans...) is left as raw text on the nodes and handled
by :mod:`mdcli.inline` at render time.
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class Paragraph:
    text: str


@dataclass
class CodeBlock:
    lang: str
    code: str


@dataclass
class BlockQuote:
    children: list


@dataclass
class ListItem:
    children: list
    checked: Optional[bool] = None  # None = not a task item


@dataclass
class ListBlock:
    ordered: bool
    start: int
    items: List[ListItem]
    loose: bool = False


@dataclass
class Table:
    header: List[str]
    aligns: List[str]  # "left" | "center" | "right"
    rows: List[List[str]]


@dataclass
class Rule:
    pass


@dataclass
class HtmlBlock:
    text: str


@dataclass
class Document:
    children: list
    refs: dict = field(default_factory=dict)


FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
ATX_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?)|[ \t]*)$")
HR_RE = re.compile(r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
QUOTE_RE = re.compile(r"^ {0,3}> ?(.*)$")
LIST_RE = re.compile(r"^( {0,3})([-+*]|\d{1,9}[.)])(?=[ \t]|$)( *)(.*)$")
SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
TABLE_DELIM_RE = re.compile(
    r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$"
)
HTML_RE = re.compile(r"^ {0,3}<(?:/?[A-Za-z][A-Za-z0-9-]*(?:[\s/>]|$)|!--|\?|![A-Z])")
REF_RE = re.compile(
    r"^ {0,3}\[([^\]^][^\]]*)\]:[ \t]*<?([^\s>]+)>?"
    r"(?:[ \t]+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?[ \t]*$"
)
TASK_RE = re.compile(r"^\[([ xX])\](?:[ \t]+|$)")


def normalize_label(label):
    return " ".join(label.split()).lower()


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def split_row(line):
    """Split a GFM table row into cell strings."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, cur = [], []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur.append("|")
            i += 2
            continue
        if s[i] == "|":
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(s[i])
        i += 1
    cells.append("".join(cur).strip())
    return cells


class BlockParser:
    def __init__(self):
        self.refs = {}

    # -- entry points -----------------------------------------------------

    def parse_document(self, text):
        lines = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4).split("\n")
        blocks = []
        start = self._front_matter(lines, blocks)
        blocks.extend(self.parse(lines[start:]))
        return Document(blocks, self.refs)

    def parse(self, lines):
        blocks = []
        i = 0
        while i < len(lines):
            i = self._block(lines, i, blocks)
        return blocks

    # -- dispatch -----------------------------------------------------------

    def _block(self, lines, i, out):
        line = lines[i]
        if not line.strip():
            return i + 1
        m = FENCE_RE.match(line)
        if m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
            return self._fenced(lines, i, m, out)
        m = ATX_RE.match(line)
        if m:
            text = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", m.group(2) or "").strip()
            out.append(Heading(len(m.group(1)), text))
            return i + 1
        if HR_RE.match(line):
            out.append(Rule())
            return i + 1
        if QUOTE_RE.match(line):
            return self._quote(lines, i, out)
        if LIST_RE.match(line):
            return self._list(lines, i, out)
        if line.startswith("    "):
            return self._indented(lines, i, out)
        if self._is_table_start(lines, i):
            return self._table(lines, i, out)
        if HTML_RE.match(line):
            return self._html(lines, i, out)
        m = REF_RE.match(line)
        if m:
            self.refs.setdefault(normalize_label(m.group(1)), m.group(2))
            return i + 1
        return self._paragraph(lines, i, out)

    def _interrupts(self, line):
        """Does ``line`` start a block that may interrupt a paragraph?"""
        if not line.strip():
            return True
        if (
            FENCE_RE.match(line)
            or ATX_RE.match(line)
            or HR_RE.match(line)
            or QUOTE_RE.match(line)
            or HTML_RE.match(line)
        ):
            return True
        m = LIST_RE.match(line)
        if m and m.group(4).strip():
            marker = m.group(2)
            return marker in ("-", "+", "*") or marker[:-1] == "1"
        return False

    # -- block types ----------------------------------------------------------

    def _front_matter(self, lines, out):
        if not lines or lines[0].strip() != "---":
            return 0
        for j in range(1, len(lines)):
            if lines[j].strip() in ("---", "..."):
                body = lines[1:j]
                if body and all(":" in l or not l.strip() or l.startswith((" ", "-")) for l in body):
                    out.append(CodeBlock("yaml", "\n".join(body)))
                    return j + 1
                return 0
        return 0

    def _fenced(self, lines, i, m, out):
        indent, fence, info = len(m.group(1)), m.group(2), m.group(3).strip()
        close = re.compile(r"^ {0,3}%s{%d,}[ \t]*$" % (re.escape(fence[0]), len(fence)))
        body = []
        i += 1
        while i < len(lines):
            line = lines[i]
            i += 1
            if close.match(line):
                break
            body.append(line[min(indent, _indent(line)):])
        out.append(CodeBlock(info.split()[0] if info else "", "\n".join(body)))
        return i

    def _indented(self, lines, i, out):
        body = []
        while i < len(lines):
            line = lines[i]
            if line.startswith("    "):
                body.append(line[4:])
            elif not line.strip():
                body.append("")
            else:
                break
            i += 1
        while body and not body[-1].strip():
            body.pop()
        out.append(CodeBlock("", "\n".join(body)))
        return i

    def _quote(self, lines, i, out):
        inner = []
        while i < len(lines):
            line = lines[i]
            m = QUOTE_RE.match(line)
            if m:
                inner.append(m.group(1))
            elif line.strip() and inner and inner[-1].strip() and not self._interrupts(line):
                inner.append(line)  # lazy continuation
            else:
                break
            i += 1
        out.append(BlockQuote(self.parse(inner)))
        return i

    def _list(self, lines, i, out):
        n = len(lines)
        first = LIST_RE.match(lines[i]).group(2)
        ordered = first[-1] in ".)"
        key = first[-1] if ordered else first
        start = int(first[:-1]) if ordered else 1
        items = []
        loose = False

        def same_kind(match):
            mk = match.group(2)
            return (mk[-1] if mk[-1] in ".)" else mk) == key

        while i < n:
            m = LIST_RE.match(lines[i])
            if not m or not same_kind(m) or HR_RE.match(lines[i]):
                break
            marker, spaces, rest = m.group(2), m.group(3), m.group(4)
            base = len(m.group(1)) + len(marker)
            if not rest.strip():
                content_indent, first_line = base + 1, ""
            elif len(spaces) > 4:  # indented code inside the item
                content_indent, first_line = base + 1, " " * (len(spaces) - 1) + rest
            else:
                content_indent, first_line = base + len(spaces), rest

            item = [first_line]
            i += 1
            while i < n:
                line = lines[i]
                if not line.strip():
                    j = i
                    while j < n and not lines[j].strip():
                        j += 1
                    if j < n and _indent(lines[j]) >= content_indent:
                        item.extend([""] * (j - i))
                        i = j
                        continue
                    break
                if _indent(line) >= content_indent:
                    item.append(line[content_indent:])
                elif item[-1].strip() and not self._interrupts(line) and not LIST_RE.match(line):
                    item.append(line.lstrip())  # lazy continuation
                else:
                    break
                i += 1

            checked = None
            tm = TASK_RE.match(item[0])
            if tm:
                checked = tm.group(1) != " "
                item[0] = item[0][tm.end():]
            children = self.parse(item)
            if len(children) > 1 and any(not l.strip() for l in item[1:]):
                loose = True
            items.append(ListItem(children, checked))

            j = i
            while j < n and not lines[j].strip():
                j += 1
            if j > i:
                nxt = LIST_RE.match(lines[j]) if j < n else None
                if nxt and same_kind(nxt) and not HR_RE.match(lines[j]):
                    loose = True
                    i = j
                else:
                    break
        out.append(ListBlock(ordered, start, items, loose))
        return i

    def _is_table_start(self, lines, i):
        if "|" not in lines[i] or i + 1 >= len(lines):
            return False
        delim = lines[i + 1]
        if not TABLE_DELIM_RE.match(delim):
            return False
        return len(split_row(lines[i])) == len(split_row(delim))

    def _table(self, lines, i, out):
        header = split_row(lines[i])
        aligns = []
        for d in split_row(lines[i + 1]):
            left, right = d.startswith(":"), d.endswith(":")
            aligns.append("center" if left and right else "right" if right else "left")
        rows = []
        i += 2
        width = len(header)
        while i < len(lines) and lines[i].strip() and not self._interrupts(lines[i]):
            cells = split_row(lines[i])[:width]
            rows.append(cells + [""] * (width - len(cells)))
            i += 1
        out.append(Table(header, aligns, rows))
        return i

    def _html(self, lines, i, out):
        body = []
        comment = lines[i].lstrip().startswith("<!--")
        while i < len(lines):
            line = lines[i]
            if not comment and not line.strip():
                break
            body.append(line)
            i += 1
            if comment and "-->" in line:
                break
        out.append(HtmlBlock("\n".join(body)))
        return i

    def _paragraph(self, lines, i, out):
        buf = [lines[i].lstrip()]
        i += 1
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                break
            m = SETEXT_RE.match(line)
            if m:
                level = 1 if m.group(1)[0] == "=" else 2
                out.append(Heading(level, "\n".join(buf).strip()))
                return i + 1
            if self._interrupts(line) or self._is_table_start(lines, i):
                break
            buf.append(line.lstrip())
            i += 1
        out.append(Paragraph("\n".join(buf).rstrip()))
        return i


def parse(text):
    """Parse Markdown source into a :class:`Document`."""
    return BlockParser().parse_document(text)
