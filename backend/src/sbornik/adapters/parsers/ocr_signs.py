"""Verify a possible plus-minus sign directly in a numeric OCR word box."""

from itertools import groupby
import re

_NUMBERS = re.compile(r"(\d{1,5})([+:])(\d{1,4})")


def _spans(values):
    pos = 0
    for ink, group in groupby(values):
        size = sum(1 for _ in group)
        if ink:
            yield pos, pos + size
        pos += size


def _plus_minus(glyph):
    width, height = glyph.size
    if min(width, height) < 9 or not 0.65 < width / height < 1.65:
        return False
    pixels = glyph.load()
    rows = [[x for x in range(width) if pixels[x, y]] for y in range(height)]
    bars = list(_spans(len(row) >= 0.75 * width for row in rows))
    if len(bars) != 2:
        return False
    (upper, after_upper), (lower, _) = bars
    if not 0.25 * height < upper < 0.65 * height or lower < 0.70 * height:
        return False

    def has_stem(section):
        return (
            bool(section)
            and sum(
                bool(row)
                and max(row) - min(row) < 0.42 * width
                and abs((max(row) + min(row)) / 2 - width / 2) < 0.17 * width
                for row in section
            )
            >= len(section) * 0.55
        )

    return has_stem(rows[:upper]) and has_stem(rows[after_upper:lower])


def verify_numeric_sign(word, row, image):
    match = _NUMBERS.fullmatch(word)
    if not match:
        return word
    x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
    if not 12 <= w <= 500 or not 9 <= h <= 120:
        return word
    crop = image.crop((x, y, x + w, y + h))
    # Work from the image. Never infer a tolerance from its nominal value,
    # aviation terminology or two conflicting transcriptions of a number.
    for threshold in (135, 170):
        ink = crop.point(lambda p: 255 if p < threshold else 0)
        runs = list(_spans(bool(mark) for mark in ink.getprojection()[0]))
        if len(runs) != len(word):
            return word
        left, right = runs[match.start(2)]
        sign = ink.crop((left, 0, right, h))
        if not _plus_minus(sign.crop(sign.getbbox())):
            return word
    return match[1] + "±" + match[3]
