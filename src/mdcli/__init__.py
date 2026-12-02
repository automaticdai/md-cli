"""md-cli: render Markdown in the terminal."""

__version__ = "0.1.0"

from .parser import parse  # noqa: E402
from .render import Renderer, render  # noqa: E402

__all__ = ["parse", "render", "Renderer", "__version__"]
