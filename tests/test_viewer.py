import unittest

from mdcli import cli
from mdcli.viewer import Viewer, parse_keys, truncate


def make_viewer(n_lines=100, cols=40, rows=11):
    calls = []

    def render(width):
        calls.append(width)
        return ["line %d" % k for k in range(n_lines)]

    v = Viewer(render, "doc.md", color=False)
    v.layout(cols, rows)
    return v, calls


class ParseKeysTests(unittest.TestCase):
    def test_letters_and_escape_sequences(self):
        self.assertEqual(
            parse_keys("jk \x1b[A\x1b[B\x1b[5~\x1b[6~gGq"),
            ["down", "up", "pgdn", "up", "down", "pgup", "pgdn", "home", "end", "quit"],
        )

    def test_unknown_sequences_ignored(self):
        self.assertEqual(parse_keys("\x1b[1;5Cj"), ["down"])

    def test_lone_escape_quits(self):
        self.assertEqual(parse_keys("\x1b"), ["quit"])


class ViewerTests(unittest.TestCase):
    def test_scrolling_is_clamped(self):
        v, _ = make_viewer()
        self.assertEqual(v.page, 10)
        self.assertFalse(v.apply("up"))
        self.assertTrue(v.apply("pgdn"))
        self.assertEqual(v.top, 10)
        v.apply("end")
        self.assertEqual(v.top, 90)
        self.assertFalse(v.apply("down"))
        v.apply("home")
        self.assertEqual(v.top, 0)

    def test_short_document_does_not_scroll(self):
        v, _ = make_viewer(n_lines=3)
        self.assertFalse(v.apply("pgdn"))
        self.assertIn("1-3/3 100%", v.status())

    def test_resize_rerenders_and_keeps_position(self):
        v, calls = make_viewer()
        v.apply("end")
        v.layout(120, 11)
        self.assertEqual(calls, [40, 120])
        self.assertEqual(v.top, 90)

    def test_frame_has_page_lines_and_status(self):
        v, _ = make_viewer()
        frame = v.frame()
        self.assertEqual(frame.count("\r\n"), v.page)
        self.assertIn("line 9", frame)
        self.assertNotIn("line 10", frame)
        status = v.status()
        self.assertEqual(len(status), 40)
        self.assertTrue(status.startswith(" doc.md"))

    def test_truncate_wide_chars(self):
        self.assertEqual(truncate("中文ab", 3), "中")


class WidthTests(unittest.TestCase):
    def test_extend_flag(self):
        args = cli.build_parser().parse_args(["-e", "-i", "x.md"])
        self.assertTrue(args.extend and args.interactive)


if __name__ == "__main__":
    unittest.main()
