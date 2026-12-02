"""Inline Markdown parsing into styled spans."""

import html
import re

from .text import spans_text

PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
AUTOLINK_RE = re.compile(
    r"<((?:https?|ftp)://[^\s<>]+|mailto:[^\s<>]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)>"
)
BARE_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<]*[^\s<?!.,:;*_~)'\"\]]")
ENTITY_RE = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")


class InlineParser:
    def __init__(self, theme, refs=None):
        self.theme = theme
        self.refs = refs or {}

    def parse(self, text, style=()):
        """Parse inline Markdown ``text`` into a list of ``(text, style)`` spans."""
        return self._parse(text, tuple(style))

    # ------------------------------------------------------------------

    def _parse(self, s, style):
        out = []
        buf = []
        n = len(s)
        i = 0

        def flush():
            if buf:
                out.append(("".join(buf), style))
                buf.clear()

        while i < n:
            c = s[i]

            if c == "\\" and i + 1 < n:
                if s[i + 1] == "\n":
                    flush()
                    out.append(("\n", ()))
                    i += 2
                    continue
                if s[i + 1] in PUNCT:
                    buf.append(s[i + 1])
                    i += 2
                    continue

            if c == "\n":
                if len(buf) >= 2 and buf[-1] == " " and buf[-2] == " ":
                    while buf and buf[-1] == " ":
                        buf.pop()
                    flush()
                    out.append(("\n", ()))
                else:
                    buf.append(" ")
                i += 1
                continue

            if c == "`":
                span = self._code_span(s, i)
                if span:
                    content, end = span
                    flush()
                    out.append((content, style + self.theme["code"]))
                    i = end
                else:
                    run = _run_length(s, i, "`")
                    buf.append("`" * run)
                    i += run
                continue

            if c == "!" and i + 1 < n and s[i + 1] == "[":
                link = self._link(s, i + 1)
                if link:
                    label, _url, end = link
                    flush()
                    alt = spans_text(self._parse(label, ())).strip()
                    out.append(("[image: %s]" % alt if alt else "[image]", style + self.theme["image"]))
                    i = end
                    continue

            if c == "[":
                link = self._link(s, i)
                if link:
                    label, url, end = link
                    flush()
                    self._emit_link(out, self._parse(label, style + self.theme["link"]), url)
                    i = end
                    continue

            if c == "<":
                m = AUTOLINK_RE.match(s, i)
                if m:
                    flush()
                    out.append((m.group(1), style + self.theme["link"]))
                    i = m.end()
                    continue

            if c in "hw" and (i == 0 or s[i - 1] in " \t\n(*_~"):
                m = BARE_URL_RE.match(s, i)
                if m:
                    flush()
                    out.append((m.group(0), style + self.theme["link"]))
                    i = m.end()
                    continue

            if c == "&":
                m = ENTITY_RE.match(s, i)
                if m:
                    buf.append(html.unescape(m.group(0)))
                    i = m.end()
                    continue

            if c in "*_~":
                emph = self._emphasis(s, i)
                if emph:
                    codes, inner, end = emph
                    flush()
                    out.extend(self._parse(inner, style + codes))
                    i = end
                else:
                    run = _run_length(s, i, c)
                    buf.append(c * run)
                    i += run
                continue

            buf.append(c)
            i += 1

        flush()
        return out

    def _emit_link(self, out, label_spans, url):
        out.extend(label_spans)
        plain = spans_text(label_spans).strip()
        shown = url[7:] if url.startswith("mailto:") else url
        if url and not url.startswith("#") and shown != plain:
            out.append((" (%s)" % url, self.theme["url"]))

    # -- code spans -----------------------------------------------------------

    def _code_span(self, s, i):
        run = _run_length(s, i, "`")
        fence = "`" * run
        k = i + run
        while True:
            k = s.find(fence, k)
            if k < 0:
                return None
            end = k + _run_length(s, k, "`")
            if end - k == run:
                content = s[i + run:k].replace("\n", " ")
                if len(content) >= 2 and content[0] == " " and content[-1] == " " and content.strip():
                    content = content[1:-1]
                return content, end
            k = end

    # -- links ------------------------------------------------------------------

    def _link(self, s, i):
        """Parse ``[label](url)``, ``[label][ref]`` or ``[ref]`` starting at ``s[i] == '['``.

        Returns ``(label, url, end)`` or ``None``.
        """
        close = self._match_bracket(s, i)
        if close < 0:
            return None
        label = s[i + 1:close]
        after = close + 1
        if after < len(s) and s[after] == "(":
            end = self._match_paren(s, after)
            if end < 0:
                return None
            dest = s[after + 1:end].strip()
            if dest.startswith("<"):
                url = dest[1:dest.find(">")] if ">" in dest else dest[1:]
            else:
                url = dest.split()[0] if dest else ""
            return label, url, end + 1
        if after < len(s) and s[after] == "[":
            ref_close = s.find("]", after)
            if ref_close > after:
                ref = s[after + 1:ref_close] or label
                url = self.refs.get(_normalize(ref))
                if url is not None:
                    return label, url, ref_close + 1
        url = self.refs.get(_normalize(label))
        if url is not None:
            return label, url, after
        return None

    def _match_bracket(self, s, i):
        depth = 0
        k = i
        while k < len(s):
            c = s[k]
            if c == "\\":
                k += 2
                continue
            if c == "`":
                span = self._code_span(s, k)
                k = span[1] if span else k + _run_length(s, k, "`")
                continue
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    return k
            k += 1
        return -1

    @staticmethod
    def _match_paren(s, i):
        depth = 0
        k = i
        while k < len(s):
            c = s[k]
            if c == "\\":
                k += 2
                continue
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return k
            elif c == "\n" and depth > 1:
                return -1
            k += 1
        return -1

    # -- emphasis ---------------------------------------------------------------

    def _emphasis(self, s, i):
        """Try to parse emphasis/strikethrough opening at ``s[i]``.

        Returns ``(codes, inner_text, end)`` or ``None``.
        """
        ch = s[i]
        run = _run_length(s, i, ch)
        if ch == "~":
            if run != 2:
                return None
            codes = self.theme["strike"]
        elif run == 1:
            codes = self.theme["italic"]
        elif run == 2:
            codes = self.theme["bold"]
        elif run == 3:
            codes = self.theme["bold"] + self.theme["italic"]
        else:
            return None

        opener_end = i + run
        if opener_end >= len(s) or s[opener_end].isspace():
            return None
        if ch == "_" and i > 0 and s[i - 1].isalnum():
            return None
        close = self._find_closer(s, opener_end, ch, run)
        if not close:
            return None
        k, end = close
        return codes, s[opener_end:k], end

    def _find_closer(self, s, start, ch, d):
        n = len(s)
        k = start
        while k < n:
            c = s[k]
            if c == "\\":
                k += 2
                continue
            if c == "`":
                span = self._code_span(s, k)
                k = span[1] if span else k + _run_length(s, k, "`")
                continue
            if c == ch:
                e = k + _run_length(s, k, ch)
                r = e - k
                right_ok = ch != "_" or e >= n or not s[e].isalnum()
                if k > start and not s[k - 1].isspace() and right_ok:
                    if d == 1 and r in (1, 3):
                        return e - 1, e
                    if d == 2 and r in (2, 3):
                        return e - 2, e
                    if d == 3 and r == 3:
                        return k, e
                k = e
                continue
            k += 1
        return None


def _run_length(s, i, ch):
    j = i
    while j < len(s) and s[j] == ch:
        j += 1
    return j - i


def _normalize(label):
    return " ".join(label.split()).lower()
