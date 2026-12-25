"""Console output."""
from __future__ import annotations

import io
import sys


def utf8_console() -> None:
    """Windows consoles and pipes may default to a code page without Vietnamese."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
