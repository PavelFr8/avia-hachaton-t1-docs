"""Disambiguate a scanned Cyrillic list label against glyphs on its page."""

import re

from PIL import Image, ImageChops, ImageStat

from sbornik.adapters.parsers.ocr_signs import _spans


def _glyphs(row, image):
    word = row["text"]
    x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
    if not 6 <= w <= 800 or not 8 <= h <= 120:
        return
    ink = image.crop((x, y, x + w, y + h)).point(
        lambda p: 255 if p < 155 else 0
    )
    runs = list(_spans(bool(mark) for mark in ink.getprojection()[0]))
    if len(runs) != len(word):
        return
    for ch, (left, right) in zip(word, runs):
        if ch in "6б":
            g = ink.crop((left, 0, right, h))
            yield ch, g.crop(g.getbbox()).resize(
                (32, 40), Image.Resampling.LANCZOS
            )


def resolve_list_letters(lines, image):
    first = None
    suspects = []
    for i, line in enumerate(lines):
        token = line[0]
        if token["text"] == "а)":
            first = (i, int(token["left"]))
        if first and token["text"] == "6)" and i - first[0] <= 8:
            if abs(int(token["left"]) - first[1]) < int(token["width"]):
                suspects.append(token)
        if re.fullmatch(r"\d+[.)]", token["text"]):
            first = None
    if not suspects:
        return
    references = {"б": [], "6": []}
    for line in lines:
        for row in line:
            word = row["text"]
            if float(row["conf"]) < 90:
                continue
            if (
                re.fullmatch(r"[а-яё]{3,}", word)
                and "б" in word
                or (re.fullmatch(r"[\d,.-]{2,}", word) and "6" in word)
            ):
                for ch, glyph in _glyphs(row, image):
                    if len(references[ch]) < 40:
                        references[ch].append(glyph)
    if len(references["б"]) < 2 or not references["6"]:
        return
    for row in suspects:
        for _, glyph in _glyphs(row, image):
            scores = {
                ch: sorted(
                    ImageStat.Stat(ImageChops.difference(glyph, ref)).mean[0]
                    / 255
                    for ref in glyphs
                )
                for ch, glyphs in references.items()
            }
            if (
                scores["б"][1] < 0.12
                and scores["б"][1] + 0.045 < scores["6"][0]
            ):
                row["text"] = "б)"
