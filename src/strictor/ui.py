"""Terminal output helpers. Colors are off when NO_COLOR is set or output is not a terminal."""

from __future__ import annotations

import os
import sys

_CODES = {
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "magenta": "35",
    "cyan": "36",
    "gray": "90",
    "bold": "1",
    "dim": "2",
}


def _enabled(stream) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return hasattr(stream, "isatty") and stream.isatty()


def color(text: str, *styles: str, stream=None) -> str:
    stream = stream or sys.stdout
    if not styles or not _enabled(stream):
        return text
    codes = ";".join(_CODES[s] for s in styles)
    return f"\033[{codes}m{text}\033[0m"


def out(text: str = "") -> None:
    print(text)


def err(text: str = "") -> None:
    print(text, file=sys.stderr)


def ok(text: str) -> None:
    out(f"{color('✓', 'green')} {text}")


def warn(text: str) -> None:
    out(f"{color('!', 'yellow')} {text}")


def fail(text: str) -> None:
    out(f"{color('✗', 'red')} {text}")


def table(rows: list[list[str]], headers: list[str]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    line = "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers))
    sep = "  ".join("─" * widths[i] for i in range(len(headers)))
    body = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) for row in rows]
    return "\n".join([color(line, "bold"), color(sep, "gray"), *body])
