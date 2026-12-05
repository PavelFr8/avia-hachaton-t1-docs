from pathlib import Path

from PIL import Image, ImageDraw

from sbornik.adapters.parsers import office, parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons
from tests.parsing.test_formats import pdf_bytes

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def scan(path):
    img = Image.new("RGB", (380, 260), "white")
    ImageDraw.Draw(img).text((20, 70), "Scanned diagram", fill="black")
    img.save(path, format="PDF")


def test_ocr_preserves_page_quote_and_file_hash(tmp_path, monkeypatch):
    path = tmp_path / "scanned.pdf"
    scan(path)
    monkeypatch.setattr(
        office,
        "recognize_page",
        lambda page: "4.1 Толщина кольца — ровно 7 мм.",
    )
    parsed = parse_document(path, "DOC-001")
    [c] = extract_claims(parsed, LEXICONS, None)
    assert c.span.page == 1
    assert c.span.clause == "4.1"
    assert c.value.base_low == 7
    assert c.span.quote == parsed.source_text[c.span.start : c.span.end]
    assert any(
        "Страница 1" in w and "OCR" in w for w in parsed.document.warnings
    )
    assert parsed.document.ocr_pages == [1]


def test_scan_failure_is_visible_and_does_not_invent_claims(
    tmp_path, monkeypatch
):
    path = tmp_path / "scanned.pdf"
    scan(path)

    def unavailable(page):
        raise OSError("test engine unavailable")

    monkeypatch.setattr(office, "recognize_page", unavailable)
    parsed = parse_document(path, "DOC-001")
    assert not parsed.source_text
    assert any(
        "OCR" in w and "человеком" in w for w in parsed.document.warnings
    )
    assert parsed.document.ocr_pages == []


def test_readable_page_does_not_invoke_ocr(tmp_path, monkeypatch):
    path = tmp_path / "normal.pdf"
    path.write_bytes(pdf_bytes([["1.2 Length 5 mm."]]))

    def unexpected(page):
        raise AssertionError("OCR should only run on suspect pages")

    monkeypatch.setattr(office, "recognize_page", unexpected)
    parsed = parse_document(path, "DOC-001")
    assert parsed.source_text.endswith("5 mm.")
    assert not parsed.document.warnings
    assert parsed.document.ocr_pages == []


def test_numeric_sign_uses_only_visible_glyph_in_its_word_box():
    from sbornik.adapters.parsers.ocr_signs import verify_numeric_sign

    def symbols(kind):
        image = Image.new("L", (95, 38), 255)
        draw = ImageDraw.Draw(image)
        # Three separate numeral boxes surround the sign.
        for x in (4, 23, 74):
            draw.rectangle((x, 3, x + 12, 31), outline=0, width=2)
        if kind in {"plusminus", "plus", "equals"}:
            draw.rectangle((44, 16, 65, 18), fill=0)
        if kind in {"plusminus", "plus"}:
            draw.rectangle((53, 6, 55, 25), fill=0)
        if kind in {"plusminus", "equals"}:
            draw.rectangle((44, 27, 65, 29), fill=0)
        if kind == "colon":
            for y in (14, 24):
                draw.rectangle((53, y, 56, y + 3), fill=0)
        return image

    bounds = {"left": "0", "top": "0", "width": "95", "height": "38"}
    for misread in ("25+5", "25:5"):
        assert (
            verify_numeric_sign(misread, bounds, symbols("plusminus"))
            == "25±5"
        )
        for other in ("plus", "colon", "equals"):
            assert (
                verify_numeric_sign(misread, bounds, symbols(other)) == misread
            )


def test_ocr_list_label_compares_letter_and_digit_on_the_same_page():
    from sbornik.adapters.parsers.ocr_list import resolve_list_letters

    image = Image.new("L", (150, 200), 255)
    ink = ImageDraw.Draw(image)

    def word(text, y, glyphs=None):
        for i, shape in enumerate(glyphs or text):
            x = 4 + 16 * i
            ink.rectangle((x, y + 9, x + 8, y + 18), outline=0, width=2)
            if shape == "б":
                ink.line((x, y + 9, x, y + 2, x + 8, y + 2), 0, width=2)
            elif shape == "6":
                ink.line((x, y + 9, x + 4, y + 2), 0, width=2)
        return {
            "text": text,
            "conf": 95,
            "left": 2,
            "top": y,
            "width": 16 * len(text),
            "height": 20,
        }

    letter = word("6)", 48, "б)")
    number = word("6)", 24)
    lines = [
        [word("а)", 1)],
        [number],
        [word("а)", 145)],
        [letter],
        [word("борт", 72)],
        [word("оба", 101)],
        [word("56", 172)],
    ]
    resolve_list_letters(lines, image)
    assert letter["text"] == "б)"
    assert number["text"] == "6)"


def test_sparse_ocr_keeps_only_confident_numbered_captions():
    from sbornik.adapters.parsers.ocr import _read_lines

    columns = "level\tblock_num\tpar_num\tline_num\ttext\tconf"
    rows = [
        "5\t1\t1\t1\tFig.2\t92",
        "5\t1\t1\t2\t10\t99",  # drawing dimension without context
        "5\t1\t1\t3\tРисунок\t89",
        "5\t1\t1\t3\t601\t96",
        "5\t1\t1\t4\tFig.8\t28",
    ]
    text = _read_lines("\n".join([columns, *rows]), None, captions_only=True)
    assert text == "Fig.2\nРисунок 601"


def test_sparse_caption_marks_incomplete_page(tmp_path, monkeypatch):
    path = tmp_path / "drawing.pdf"
    scan(path)
    monkeypatch.setattr(office, "recognize_page", lambda page: "Fig. 1")
    parsed = parse_document(path, "DOC-001")
    assert parsed.source_text == "Fig. 1"
    assert "нет текстового слоя, OCR распознал только подписи" in (
        parsed.document.warnings[0]
    )
    assert not extract_claims(parsed, LEXICONS, None)
    assert parsed.document.ocr_pages == [1]
