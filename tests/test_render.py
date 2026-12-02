import io
import sys
import unittest
from unittest import mock

from mdcli import cli, parse, render
from mdcli import parser as P
from mdcli.text import str_width, wrap


def plain(text, width=60):
    return render(text, width=width, color=False)


class TextTests(unittest.TestCase):
    def test_width_ignores_ansi_and_counts_wide_chars(self):
        self.assertEqual(str_width("\x1b[1mab\x1b[0m"), 2)
        self.assertEqual(str_width("中文"), 4)
        self.assertEqual(str_width("é"), 1)

    def test_wrap_respects_width(self):
        lines = wrap([("the quick brown fox jumps over", ())], 10)
        texts = ["".join(t for t, _ in l) for l in lines]
        self.assertEqual(texts, ["the quick", "brown fox", "jumps over"])

    def test_wrap_hard_splits_long_words(self):
        lines = wrap([("abcdefghij", ())], 4)
        self.assertEqual(["".join(t for t, _ in l) for l in lines], ["abcd", "efgh", "ij"])


class BlockParserTests(unittest.TestCase):
    def test_headings(self):
        doc = parse("# One #\nTwo\n---\n###### six")
        self.assertEqual(
            [(b.level, b.text) for b in doc.children], [(1, "One"), (2, "Two"), (6, "six")]
        )

    def test_hashtag_is_not_heading(self):
        self.assertIsInstance(parse("#tag").children[0], P.Paragraph)

    def test_fenced_code_keeps_content(self):
        doc = parse("```py\nx = 1\n\n# not a heading\n```")
        block = doc.children[0]
        self.assertEqual((block.lang, block.code), ("py", "x = 1\n\n# not a heading"))

    def test_unclosed_fence_runs_to_end(self):
        self.assertEqual(parse("~~~\na\nb").children[0].code, "a\nb")

    def test_nested_list_and_tasks(self):
        doc = parse("- a\n  - b\n- [x] c\n- [ ] d")
        lst = doc.children[0]
        self.assertEqual(len(lst.items), 3)
        self.assertIsInstance(lst.items[0].children[1], P.ListBlock)
        self.assertEqual([i.checked for i in lst.items], [None, True, False])
        self.assertFalse(lst.loose)

    def test_loose_list(self):
        self.assertTrue(parse("- a\n\n- b").children[0].loose)

    def test_ordered_list_start(self):
        lst = parse("3. a\n4. b").children[0]
        self.assertEqual((lst.ordered, lst.start, len(lst.items)), (True, 3, 2))

    def test_different_bullets_split_lists(self):
        self.assertEqual(len(parse("- a\n* b").children), 2)

    def test_hr_is_not_list(self):
        self.assertIsInstance(parse("* * *").children[0], P.Rule)

    def test_table(self):
        doc = parse("| a | b |\n|:--|--:|\n| 1 | 2 |\n| 3 \\| x |")
        t = doc.children[0]
        self.assertEqual(t.header, ["a", "b"])
        self.assertEqual(t.aligns, ["left", "right"])
        self.assertEqual(t.rows, [["1", "2"], ["3 | x", ""]])

    def test_blockquote_lazy_continuation(self):
        q = parse("> a\nb\n\nc").children
        self.assertEqual(q[0].children[0].text, "a\nb")
        self.assertEqual(q[1].text, "c")

    def test_reference_definitions(self):
        doc = parse("[x]\n\n[X]: http://e.com")
        self.assertEqual(doc.refs, {"x": "http://e.com"})

    def test_front_matter(self):
        block = parse("---\ntitle: x\n---\n# H").children[0]
        self.assertEqual((block.lang, block.code), ("yaml", "title: x"))


class RenderTests(unittest.TestCase):
    def test_inline_styles_stripped_without_color(self):
        out = plain("*a* **b** ~~c~~ `d` \\*e\\* snake_case_name")
        self.assertEqual(out, "a b c d *e* snake_case_name\n")

    def test_inline_styles_with_color(self):
        out = render("**b** and *i*", color=True)
        self.assertIn("\x1b[1mb\x1b[0m", out)
        self.assertIn("\x1b[3mi\x1b[0m", out)

    def test_nested_emphasis(self):
        out = render("*a **b** c*", color=True)
        self.assertIn("\x1b[3;1mb\x1b[0m", out)
        self.assertNotIn("*", out)

    def test_unmatched_delimiters_are_literal(self):
        self.assertEqual(plain("2 * 3 * 4 and **open"), "2 * 3 * 4 and **open\n")

    def test_links(self):
        self.assertEqual(plain("[site](https://x.org)"), "site (https://x.org)\n")
        self.assertEqual(plain("<https://x.org>"), "https://x.org\n")
        self.assertEqual(plain("[ref][r]\n\n[r]: /p"), "ref (/p)\n")
        self.assertEqual(plain("[top](#top)"), "top\n")
        self.assertEqual(plain("![logo](l.png)"), "[image: logo]\n")

    def test_entities_and_hard_break(self):
        self.assertEqual(plain("a &amp; b  \nc"), "a & b\nc\n")

    def test_paragraph_wraps(self):
        out = plain("word " * 30, width=20)
        self.assertTrue(all(len(l) <= 20 for l in out.splitlines()))

    def test_heading_underline(self):
        self.assertEqual(plain("# Hi"), "Hi\n══\n")
        self.assertEqual(plain("### Hi"), "### Hi\n")

    def test_lists(self):
        self.assertEqual(plain("- a\n  - b\n- [x] c"), "• a\n  ◦ b\n[✓] c\n")
        self.assertEqual(plain("9. a\n10. b"), " 9. a\n10. b\n")

    def test_quote_and_alert(self):
        self.assertEqual(plain("> a\n>\n> b"), "│ a\n│\n│ b\n")
        self.assertEqual(plain("> [!TIP]\n> do it"), "│ Tip\n│ do it\n")

    def test_code_block(self):
        out = plain("```sh\necho hi\n```", width=20)
        self.assertEqual(
            out.splitlines(), ["╭─ sh ──────────────", "│ echo hi", "╰───────────────────"]
        )

    def test_code_block_wraps_long_lines(self):
        out = plain("```\n" + "x" * 25 + "\n```", width=12)
        self.assertEqual(out.splitlines()[1:4], ["│ xxxxxxxxxx", "┆ xxxxxxxxxx", "┆ xxxxx"])

    def test_table_alignment(self):
        out = plain("| a | b |\n|:-:|--:|\n| xyz | 1 |")
        self.assertEqual(
            out.splitlines(),
            [
                "┌─────┬───┐",
                "│  a  │ b │",
                "├─────┼───┤",
                "│ xyz │ 1 │",
                "└─────┴───┘",
            ],
        )

    def test_wide_table_fits_width(self):
        md = "| a | b |\n|---|---|\n| %s | %s |" % ("x " * 40, "y " * 40)
        out = plain(md, width=40)
        self.assertTrue(all(str_width(l) <= 40 for l in out.splitlines()))

    def test_html_comment_hidden(self):
        self.assertEqual(plain("<!-- hi -->\n\ntext"), "text\n")

    def test_empty_document(self):
        self.assertEqual(plain(""), "")


class CliTests(unittest.TestCase):
    def run_cli(self, argv, stdin=""):
        out = io.StringIO()
        fake_in = io.TextIOWrapper(io.BytesIO(stdin.encode()))
        with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stdin", fake_in):
            code = cli.main(argv)
        return code, out.getvalue()

    def test_stdin(self):
        code, out = self.run_cli(["-", "--color", "never"], "# Hi\n")
        self.assertEqual((code, out), (0, "Hi\n══\n"))

    def test_color_always(self):
        _, out = self.run_cli(["--color", "always", "-"], "**x**")
        self.assertIn("\x1b[1m", out)

    def test_missing_file(self):
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            code, _ = self.run_cli(["/nonexistent.md"])
        self.assertEqual(code, 1)
        self.assertIn("nonexistent.md", err.getvalue())


if __name__ == "__main__":
    unittest.main()
