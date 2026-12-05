"""Read numbered figure labels on pages with no continuous OCR text."""

import re

from PIL import Image

CAPTION = re.compile(
    r"(?:рисунок|рис\.?|figure|fig\.?)\s*\d+(?:[.-]\d+)*[.)]?", re.I
)


def deskew_for_labels(image):
    small = image.copy()
    small.thumbnail((650, 650))
    ink = small.point(lambda pixel: 255 if pixel < 145 else 0)

    def alignment(degrees):
        rotated = ink.rotate(degrees)
        values = rotated.resize(
            (1, rotated.height), Image.Resampling.BOX
        ).tobytes()
        return sum((b - a) ** 2 for a, b in zip(values, values[1:]))

    scores = {a: alignment(a) for a in range(-12, 13)}
    angle = max(scores, key=scores.get)
    if 2 <= abs(angle) < 12 and scores[angle] > 1.1 * scores[0]:
        return image.rotate(
            angle, resample=Image.Resampling.BICUBIC, fillcolor=255
        )
    return None
