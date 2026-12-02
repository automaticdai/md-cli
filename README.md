# md-cli

A Markdown renderer for Linux command lines. Pure Python, no required dependencies.

```console
$ md README.md
$ curl -s https://example.com/notes.md | md
$ md -i README.md        # scrollable viewer
$ md -ie README.md       # viewer using the full terminal width
$ md -p docs/*.md        # page through less
```

## Install

```sh
pip install .                 # core, standard library only
pip install '.[highlight]'    # + syntax highlighting via Pygments
```

This installs the `md` command (also available as `mdcli` or `python -m mdcli`).

## Usage

```
md [-h] [-w WIDTH] [-e] [-i] [--color {auto,always,never}] [--no-highlight] [-p] [-V] [FILE ...]
```

| Option | Description |
|---|---|
| `FILE` | Markdown file(s) to render; `-` or no argument reads stdin |
| `-w`, `--width` | Wrap width (default: terminal width, at most 100) |
| `-e`, `--extend` | Use the full terminal width (no 100-column cap); in `-i` mode it re-flows on resize |
| `-i`, `--interactive` | Open a scrollable viewer (see keys below) |
| `--color` | `auto` (default) colors only when writing to a terminal and `NO_COLOR` is unset |
| `--no-highlight` | Disable syntax highlighting in code blocks |
| `-p`, `--pager` | Show output in `$PAGER` (default `less`, with `LESS=FRX`) |

### Interactive viewer keys

| Key | Action |
|---|---|
| `↓` `j` `Enter` / `↑` `k` | Scroll one line |
| `Space` `f` `PgDn` / `b` `PgUp` | Scroll one page |
| `d` / `u` | Scroll half a page |
| `g` `Home` / `G` `End` | Jump to top / bottom |
| Mouse wheel | Scroll (in terminals supporting alternate-scroll mode) |
| `q` `Esc` | Quit |

The viewer re-renders when the terminal is resized, keeping your place in the document.

## Supported Markdown

- ATX (`#`) and setext (`===`/`---`) headings
- Paragraphs with word wrapping (CJK / wide-character aware) and hard line breaks
- **Bold**, *italic*, ***both***, ~~strikethrough~~, `inline code`, HTML entities, backslash escapes
- Inline links, reference links, autolinks, bare URLs, and images (shown as `[image: alt]`)
- Fenced and indented code blocks, with syntax highlighting when Pygments is installed
- Nested bullet and ordered lists, and GFM task lists (`- [x]`)
- Block quotes (nested) and GitHub alerts (`> [!NOTE]`, `[!TIP]`, `[!WARNING]` …)
- GFM tables with column alignment; wide tables shrink and wrap their cells to fit
- Horizontal rules, YAML front matter, raw HTML blocks (HTML comments are hidden)

## Library use

```python
from mdcli import render

print(render("# Hello\n\nSome **Markdown**.", width=60, color=True))
```

## Development

```sh
python -m pytest
```
