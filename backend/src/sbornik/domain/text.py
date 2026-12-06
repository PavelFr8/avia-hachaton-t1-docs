"""Line boundaries in decoded source text, including Windows and CR files."""

import re

SOURCE_LINE = re.compile(r"([^\r\n]*)(?:\r\n|[\r\n]|$)")


def first_line(text: str, start: int, end: int) -> str:
    return SOURCE_LINE.match(text, start, end)[1]


def line_breaks(text: str, start: int, end: int) -> int:
    return (
        text.count("\n", start, end)
        + text.count("\r", start, end)
        - text.count("\r\n", start, end)
    )
