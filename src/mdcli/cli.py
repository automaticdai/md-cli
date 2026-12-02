"""Command line entry point: ``md [FILE ...]``."""

import argparse
import os
import shutil
import subprocess
import sys

from . import __version__
from .render import render

DEFAULT_MAX_WIDTH = 100


def _use_color(mode, stream):
    if mode == "always":
        return True
    if mode == "never":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return stream.isatty()


def _read(path):
    if path == "-":
        data = sys.stdin.buffer.read()
    else:
        with open(path, "rb") as fh:
            data = fh.read()
    return data.decode("utf-8-sig", errors="replace")


def _page(text):
    env = dict(os.environ)
    env.setdefault("LESS", "FRX")
    pager = env.get("PAGER") or "less"
    try:
        proc = subprocess.Popen(pager, shell=True, stdin=subprocess.PIPE, env=env)
    except OSError:
        sys.stdout.write(text)
        return
    try:
        proc.stdin.write(text.encode("utf-8", errors="replace"))
        proc.stdin.close()
    except BrokenPipeError:
        pass
    proc.wait()


def build_parser():
    p = argparse.ArgumentParser(
        prog="md",
        description="Render Markdown beautifully in the terminal.",
    )
    p.add_argument(
        "files",
        nargs="*",
        metavar="FILE",
        help="Markdown file(s) to render; '-' or no argument reads stdin",
    )
    p.add_argument(
        "-w",
        "--width",
        type=int,
        help="wrap width in columns (default: terminal width, at most %d)" % DEFAULT_MAX_WIDTH,
    )
    p.add_argument(
        "-e",
        "--extend",
        action="store_true",
        help="use the full terminal width (no %d-column cap); with -i it follows resizes"
        % DEFAULT_MAX_WIDTH,
    )
    p.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="open a scrollable viewer (arrows/j/k, space/b, g/G, mouse wheel, q to quit)",
    )
    p.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="when to use ANSI colors (default: auto; honours NO_COLOR)",
    )
    p.add_argument(
        "--no-highlight",
        action="store_true",
        help="disable syntax highlighting in code blocks",
    )
    p.add_argument(
        "-p",
        "--pager",
        action="store_true",
        help="show output in $PAGER (default: less)",
    )
    p.add_argument("-V", "--version", action="version", version="%(prog)s " + __version__)
    return p


def main(argv=None):
    p = build_parser()
    args = p.parse_args(argv)

    files = args.files or ["-"]
    if files == ["-"] and sys.stdin.isatty():
        p.error("no input: pass a FILE or pipe Markdown into stdin")

    color = _use_color(args.color, sys.stdout)

    def width_for(columns):
        if args.width is not None:
            return args.width
        return columns if args.extend else min(columns, DEFAULT_MAX_WIDTH)

    status = 0
    sources = []
    for path in files:
        try:
            sources.append(_read(path))
        except OSError as exc:
            print("md: %s: %s" % (path, exc.strerror or exc), file=sys.stderr)
            status = 1

    def render_all(width):
        return "\n".join(
            render(src, width=width, color=color, highlight=not args.no_highlight) for src in sources
        )

    interactive = args.interactive and sys.stdout.isatty() and os.path.exists("/dev/tty")
    try:
        if interactive:
            from .viewer import run

            title = ", ".join("stdin" if f == "-" else f for f in files)
            # Never render wider than the screen, or lines would wrap in the viewer.
            run(lambda cols: render_all(min(width_for(cols), cols)).rstrip("\n").split("\n"),
                title, color)
            return status
        text = render_all(width_for(shutil.get_terminal_size((80, 24)).columns))
        if args.pager and sys.stdout.isatty():
            _page(text)
        else:
            sys.stdout.write(text)
            sys.stdout.flush()
    except BrokenPipeError:
        # Output was piped into something like `head`; exit quietly.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except KeyboardInterrupt:
        return 130
    return status


if __name__ == "__main__":
    sys.exit(main())
