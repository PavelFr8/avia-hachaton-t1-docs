from hashlib import sha256
from pathlib import Path

from docx import Document
from openpyxl import Workbook
import pytest

from sbornik.adapters.parsers import parse_document, UnsupportedFormatError
from sbornik.domain.extraction import extract_claims, load_lexicons

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def pdf_bytes(pages):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for lines in pages:
        number = len(objects) + 1
        kids.append(f"{number} 0 R")
        stream = (
            "BT /F1 12 Tf 40 700 Td "
            + " 0 -16 Td ".join(f"({line}) Tj" for line in lines)
            + " ET"
        ).encode()
        objects.extend(
            [
                (
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    b"/Resources << /Font << /F1 3 0 R >> >> "
                    + f"/Contents {number + 1} 0 R >>".encode()
                ),
                f"<< /Length {len(stream)} >>\nstream\n".encode()
                + stream
                + b"\nendstream",
            ]
        )
    objects[1] = (
        b"<< /Type /Pages "
        + f"/Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    )
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(
        f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\n".encode()
        + f"startxref\n{xref}\n%%EOF".encode()
    )
    return bytes(data)


def extract(path):
    before = sha256(path.read_bytes()).hexdigest()
    parsed = parse_document(path, "DOC-004")
    assert (
        parsed.document.sha256
        == sha256(path.read_bytes()).hexdigest()
        == before
    )
    claims = extract_claims(parsed, LEXICONS, None)
    for claim in claims:
        span = claim.span
        assert span.quote == parsed.source_text[span.start : span.end]
    return parsed, claims


def test_docx_numbered_paragraph_and_table_in_order(tmp_path):
    doc = Document()
    doc.add_paragraph("Тип документа: регламент")
    doc.add_paragraph("Длина образца К ровно 7 мм.", style="List Number")
    cells = doc.add_table(rows=1, cols=2).rows[0].cells
    cells[0].text = "Масса"
    cells[1].text = "5 кг"
    doc.add_paragraph("Конец")
    path = tmp_path / "source.docx"
    doc.save(path)
    parsed, claims = extract(path)
    assert parsed.document.doc_type == "regulation"
    assert [(c.value.raw, c.span.clause) for c in claims][:1] == [
        ("ровно 7 мм", "1")
    ]
    assert claims[1].attribute_key == "масса"
    assert parsed.blocks[-2].kind == "table_row"
    assert parsed.source_text.endswith("Конец")


def test_pdf_page_locations_survive_a_page_without_text(tmp_path):
    path = tmp_path / "source.pdf"
    path.write_bytes(
        pdf_bytes(
            [["1.1 Length exactly 7 mm."], [], ["2.1 Length exactly 9 mm."]]
        )
    )
    parsed, claims = extract(path)
    assert [(c.span.page, c.span.clause) for c in claims] == [
        (1, "1.1"),
        (3, "2.1"),
    ]
    assert any("2" in w for w in parsed.document.warnings)


def test_xlsx_table_coordinates_and_formula_review(tmp_path):
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Контроль"
    sheet.append(["Параметр", "Значение"])
    sheet.append(["Длина образца К", "7 мм"])
    sheet.append(["Масса", "=2+3"])
    path = tmp_path / "source.xlsx"
    wb.save(path)
    parsed, claims = extract(path)
    assert len(claims) == 1
    assert claims[0].attribute_key == "длина"
    assert "Контроль" in claims[0].span.clause_label
    assert "2" in claims[0].span.clause_label
    assert any("B3" in w for w in parsed.document.warnings)


@pytest.mark.parametrize("suffix", ["pdf", "docx", "xlsx"])
def test_corrupt_upload_returns_format_error(tmp_path, suffix):
    path = tmp_path / f"broken.{suffix}"
    path.write_bytes(b"broken")
    with pytest.raises(UnsupportedFormatError):
        parse_document(path, "DOC-001")
