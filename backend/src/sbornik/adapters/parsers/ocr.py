"""Recognize one rendered PDF page with a local Tesseract process."""

import csv
from io import BytesIO, StringIO
import os
import re
import shutil
import subprocess

from sbornik.adapters.parsers.headers import DIRECTIVE, DIRECTIVE_NUMBER
from sbornik.adapters.parsers.ocr_figures import CAPTION, deskew_for_labels
from sbornik.adapters.parsers.ocr_list import resolve_list_letters
from sbornik.adapters.parsers.ocr_signs import verify_numeric_sign


class OcrError(ValueError):
    """The OCR engine or its language data could not produce usable text."""


def ocr_number_candidate(number):
    """The full identifier a new image read would need to corroborate."""
    parts = re.fullmatch(r"(\d{4})-[ЕEФF][АA][ТT][АA]-([\w-]+)", number)
    if not parts or "-FATA-" in number:
        return None
    suffix = parts[2].translate(str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX"))
    return f"{parts[1]}-FATA-{suffix}"


def _verify_header_number(lines, image, read_word):
    for index, words in enumerate(lines[:30]):
        title = " ".join(row["text"] for row in words)
        if not DIRECTIVE.fullmatch(title) or index + 1 >= len(lines):
            continue
        header = lines[index + 1]
        issued = DIRECTIVE_NUMBER.fullmatch(
            " ".join(row["text"] for row in header)
        )
        word = header[-1]
        if not issued or issued["designation"] != word["text"]:
            return
        expected = ocr_number_candidate(word["text"])
        if not expected:
            return
        confirmed = _read_word_box(
            word, image, read_word, lambda text: text == expected
        )
        if confirmed:
            word["text"] = confirmed
        return


def _read_word_box(word, image, read_word, accepts):
    x, y, width, height = (
        int(word[k]) for k in ("left", "top", "width", "height")
    )
    crop = image.crop(
        (
            max(x - 8, 0),
            max(y - 8, 0),
            min(x + width + 8, image.width),
            min(y + height + 8, image.height),
        )
    )
    try:
        for angle in ((90, 270) if height > width else (0,)):
            upright = crop.rotate(angle, expand=True) if angle else crop
            first = read_word(upright, "eng", "7")
            if accepts(first):
                return (
                    first if first == read_word(upright, "eng", "13") else None
                )
    except (OcrError, OSError, subprocess.SubprocessError):
        pass
    return None


def _same_reference(suspect, reading):
    candidate = ocr_number_candidate(suspect)
    if (
        not candidate
        or len(reading) != len(candidate)
        or "-FATA-" not in reading
    ):
        return False
    # In some scans the OCR reads a printed F as Cyrillic Е even in the
    # series after FATA. Only rereading the image can establish its value.
    return all(
        old == new or (old == "E" and new == "F")
        for old, new in zip(candidate, reading)
    )


def verify_citations(lines, image, read_word, targets):
    """Verify one unambiguous numbered and dated reference on this page."""
    words = [row for line in lines for row in line]
    tokens = [word["text"].strip(".,;:()") for word in words]
    for key in targets:
        suspect, issued = key
        matches = [
            i
            for i, token in enumerate(tokens)
            if token == suspect or _same_reference(suspect, token)
        ]
        if len(matches) != 1:
            continue
        i = matches[0]
        if i < 1 or tokens[i - 1] not in {"№", "No", "Ne"}:
            continue
        date = issued.strftime("%d.%m.%Y")
        if not (
            (i >= 2 and tokens[i - 2] == date)
            or tokens[i + 1 : i + 3] == ["от", date]
        ):
            continue

        def accepts(text):
            return _same_reference(suspect, text)

        targets[key] = _read_word_box(words[i], image, read_word, accepts)


def _read_lines(
    tsv, image, captions_only=False, read_word=None, citations=None
):
    lines = []
    words = []
    last = None
    for row in csv.DictReader(
        StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE
    ):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        key = (row["block_num"], row["par_num"], row["line_num"])
        if key != last and words:
            lines.append(words)
            words = []
        last = key
        row["text"] = verify_numeric_sign(row["text"], row, image)
        words.append(row)
    if words:
        lines.append(words)
    if captions_only:
        captions = []
        for line in lines:
            caption = " ".join(w["text"] for w in line)
            if CAPTION.fullmatch(caption) and all(
                float(w["conf"]) >= (80 if re.search(r"\d", w["text"]) else 60)
                for w in line
            ):
                captions.append(caption)
        return "\n".join(captions)
    if read_word is not None:
        _verify_header_number(lines, image, read_word)
        if citations:
            verify_citations(lines, image, read_word, citations)
    resolve_list_letters(lines, image)
    # A low-confidence line is kept out of the evidence stream as a whole;
    # deleting individual words can reverse a requirement or change a number.
    return "\n".join(
        " ".join(word["text"] for word in line)
        for line in lines
        if sum(float(word["conf"]) for word in line) / len(line) >= 45
    )


def recognize_page(page, *, citations=None):
    executable = shutil.which(os.environ.get("TESSERACT_CMD", "tesseract"))
    if not executable:
        raise OcrError("Tesseract недоступен")
    # Cap the long edge even for large-format technical drawings.
    dpi = min(240, 3200 * 72 / max(page.width, page.height))
    image = page.to_image(resolution=dpi, antialias=True).original.convert("L")

    def read(image, languages, layout):
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return _recognize(
            executable,
            buffer.getvalue(),
            dpi,
            languages,
            layout,
            image,
            read_word=read if layout == "3" else None,
            citations=citations if layout == "3" else None,
        )

    text = read(image, "rus+eng", "3")
    if not text:
        captions = read(image, "rus+eng", "11")
        if captions:
            return captions
        rotated = deskew_for_labels(image)
        return read(rotated, "rus+eng", "11") if rotated is not None else ""
    # Uppercase Latin model codes inside Russian headings are often read in
    # Cyrillic. For suspect directive headers try a second segmentation.
    if re.search(r"директива\s+л[её]тной\s+годности", text[:600], re.I):
        match = re.search(
            r"(?m)^.*(?:№|N[eo°])\s*\d{4}-[ЕEФF][АA][ТT][АA]-[^\n]*$",
            text[:700],
        )
        if match and not re.search(r"№\s*\d{4}-FATA-", match[0]):
            try:
                alternate = read(image, "eng+rus", "6")
            except (OcrError, OSError, subprocess.SubprocessError):
                return text
            improved = re.search(
                r"(?m)^.*№\s*\d{4}-FATA-[^\n]*$", alternate[:700]
            )
            if improved and re.findall(r"\d+", improved[0]) == re.findall(
                r"\d+", match[0]
            ):
                text = (
                    text[: match.start()] + improved[0] + text[match.end() :]
                )
    return text


def _recognize(
    executable,
    raster,
    dpi,
    languages,
    layout,
    image,
    read_word=None,
    citations=None,
):
    process = subprocess.run(
        [
            executable,
            "stdin",
            "stdout",
            "-l",
            languages,
            "--psm",
            layout,
            "--dpi",
            str(max(1, round(dpi))),
            "tsv",
        ],
        input=raster,
        capture_output=True,
        timeout=60,
        check=False,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    )
    if (
        process.returncode
        or b"failed loading language" in process.stderr.lower()
    ):
        raise OcrError(
            "Tesseract не смог прочитать страницу с языками rus+eng"
        )
    return _read_lines(
        process.stdout.decode("utf-8"),
        image,
        captions_only=layout == "11",
        read_word=read_word,
        citations=citations,
    )
