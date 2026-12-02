"""Built-in interactive viewer: scroll rendered Markdown in the terminal.

The viewer runs on the alternate screen, reads keys from ``/dev/tty`` (so the
Markdown itself may come from a pipe), and re-renders on terminal resize.
"""

import os
import select
import signal
import sys

from .text import char_width, str_width

KEYS = {
    "\x1b[A": "up", "\x1bOA": "up", "k": "up", "y": "up",
    "\x1b[B": "down", "\x1bOB": "down", "j": "down", "e": "down", "\r": "down", "\n": "down",
    " ": "pgdn", "f": "pgdn", "\x06": "pgdn", "\x1b[6~": "pgdn",
    "b": "pgup", "\x02": "pgup", "\x1b[5~": "pgup",
    "d": "halfdn", "\x04": "halfdn",
    "u": "halfup", "\x15": "halfup",
    "g": "home", "<": "home", "\x1b[H": "home", "\x1bOH": "home", "\x1b[1~": "home",
    "G": "end", ">": "end", "\x1b[F": "end", "\x1bOF": "end", "\x1b[4~": "end",
    "q": "quit", "Q": "quit", "\x1b": "quit",
}

HELP = "↑↓/jk scroll · space/b page · g/G top/end · q quit"


def parse_keys(data):
    """Translate raw terminal input into a list of viewer actions."""
    actions = []
    i = 0
    while i < len(data):
        if data[i] == "\x1b" and i + 1 < len(data):
            for size in (4, 3):
                action = KEYS.get(data[i:i + size])
                if action:
                    actions.append(action)
                    i += size
                    break
            else:
                if data[i + 1] in "[O":
                    # Unknown escape sequence: skip it up to its final byte.
                    j = i + 2
                    while j < len(data) and not ("@" <= data[j] <= "~"):
                        j += 1
                    i = j + 1
                else:
                    actions.append("quit")  # lone ESC followed by another key
                    i += 1
            continue
        action = KEYS.get(data[i])
        if action:
            actions.append(action)
        i += 1
    return actions


def truncate(text, width):
    """Cut plain ``text`` to at most ``width`` display columns."""
    out, used = [], 0
    for ch in text:
        w = char_width(ch)
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out)


class Viewer:
    """Scroll state and drawing, independent of the real terminal."""

    def __init__(self, render, title, color=True):
        self.render = render  # callable(columns) -> list of output lines
        self.title = title
        self.color = color
        self.lines = []
        self.top = 0
        self.cols = 80
        self.rows = 24

    @property
    def page(self):
        return max(self.rows - 1, 1)  # last row is the status bar

    def max_top(self):
        return max(0, len(self.lines) - self.page)

    def layout(self, cols, rows):
        """(Re-)render for a terminal of ``cols`` x ``rows``, keeping position."""
        fraction = self.top / len(self.lines) if self.lines else 0.0
        self.cols, self.rows = max(cols, 10), max(rows, 2)
        self.lines = self.render(self.cols)
        self.top = min(int(round(fraction * len(self.lines))), self.max_top())

    def apply(self, action):
        """Apply a scroll action; return True if the view changed."""
        step = {
            "up": -1,
            "down": 1,
            "pgup": -self.page,
            "pgdn": self.page,
            "halfup": -(self.page // 2 or 1),
            "halfdn": self.page // 2 or 1,
        }
        before = self.top
        if action in step:
            self.top += step[action]
        elif action == "home":
            self.top = 0
        elif action == "end":
            self.top = self.max_top()
        self.top = min(max(self.top, 0), self.max_top())
        return self.top != before

    def status(self):
        total = len(self.lines)
        last = min(self.top + self.page, total)
        percent = 100 if total <= self.page else last * 100 // total
        position = "%d-%d/%d %d%%" % (self.top + 1 if total else 0, last, total, percent)
        # Drop detail progressively as the terminal gets narrower.
        for right in (" %s  %s " % (position, HELP), " %s  q quit " % position, " %d%% " % percent):
            if str_width(right) <= self.cols:
                break
        left = truncate(" " + self.title, max(self.cols - str_width(right), 0))
        bar = truncate(left + " " * (self.cols - str_width(left) - str_width(right)) + right, self.cols)
        return "\x1b[7m%s\x1b[0m" % bar if self.color else bar

    def frame(self):
        """The full screen contents as one string of terminal output."""
        out = ["\x1b[H"]
        for k in range(self.page):
            idx = self.top + k
            line = self.lines[idx] if idx < len(self.lines) else ""
            # Clear first: erasing *after* a full-width line would eat its last cell.
            out.append("\x1b[2K" + line + "\x1b[0m\r\n")
        out.append("\x1b[2K" + self.status())
        return "".join(out)


def run(render, title, color=True):
    """Show the viewer until the user quits. ``render(columns)`` -> lines."""
    import termios
    import tty

    tty_in = open("/dev/tty", "rb", buffering=0)
    fd = tty_in.fileno()
    saved = termios.tcgetattr(fd)
    out = sys.stdout
    resized = [True]

    def on_resize(*_):
        resized[0] = True

    previous = signal.signal(signal.SIGWINCH, on_resize)
    viewer = Viewer(render, title, color)
    try:
        tty.setcbreak(fd)
        # Alternate screen, hidden cursor, mouse wheel sends arrow keys.
        out.write("\x1b[?1049h\x1b[?25l\x1b[?1007h")
        dirty = False
        while True:
            if resized[0]:
                resized[0] = False
                size = os.get_terminal_size(out.fileno())
                viewer.layout(size.columns, size.lines)
                dirty = True
            if dirty:
                out.write(viewer.frame())
                out.flush()
                dirty = False
            ready, _, _ = select.select([fd], [], [], 0.25)
            if not ready:
                continue
            data = os.read(fd, 1024)
            if data.endswith(b"\x1b") and select.select([fd], [], [], 0.05)[0]:
                data += os.read(fd, 1024)  # rest of a split escape sequence
            for action in parse_keys(data.decode("utf-8", "ignore")):
                if action == "quit":
                    return
                dirty |= viewer.apply(action)
    finally:
        out.write("\x1b[?1007l\x1b[?25h\x1b[?1049l")
        out.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        signal.signal(signal.SIGWINCH, previous)
        tty_in.close()
