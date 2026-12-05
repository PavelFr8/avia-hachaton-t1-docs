from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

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


def test_sparse_xlsx_uses_physical_columns_and_preserves_cell_gaps(tmp_path):
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Протокол"
    sheet.append(
        [None, "№", "Параметр", "Значение 1", "Значение 2", "Ед. изм."]
    )
    sheet.append([None, 42, "Смещение нуля", -12, None, "мкм"])
    sheet.append([None, 43, "Показания пары", 19.8, 20.7, "°C"])
    path = tmp_path / "source.xlsx"
    wb.save(path)
    parsed, claims = extract(path)
    assert [clause.label for clause in parsed.clauses] == [
        "Протокол!B1:F1",
        "Протокол!B2:F2",
        "Протокол!B3:F3",
    ]
    text = "42 | Смещение нуля | -12 |  | мкм"
    row = parsed.clauses[1]
    assert parsed.source_text[row.start : row.end] == text
    assert claims[0].span.quote == text
    assert [
        (c.span.clause, c.value.base_low, c.value.base_unit) for c in claims
    ] == [
        ("Протокол!B2:F2", -0.012, "mm"),
        ("Протокол!B3:F3", 19.8, "°C"),
        ("Протокол!B3:F3", 20.7, "°C"),
    ]


def test_multiline_cells_share_one_sheet_row(tmp_path):
    wb = Workbook()
    wb.active["D4"] = "2.1 Первая длина 30 мм.\n\n2.2 Вторая длина 20 мм."
    path = tmp_path / "source.xlsx"
    wb.save(path)
    parsed, claims = extract(path)
    assert [c.label for c in parsed.clauses] == ["Sheet!D4"]
    assert [c.span.clause for c in claims] == ["Sheet!D4", "Sheet!D4"]
    assert [c.span.line for c in claims] == [1, 3]


@pytest.mark.parametrize("suffix", ["xlsx", "docx"])
def test_mislabeled_office_upload_returns_format_error(tmp_path, suffix):
    path = tmp_path / f"mislabeled.{suffix}"
    if suffix == "xlsx":
        Document().save(path)
    else:
        Workbook().save(path)
    with pytest.raises(UnsupportedFormatError):
        parse_document(path, "DOC-001")


def test_pdf_flags_damaged_text_separately_from_valid_english(tmp_path):
    path = tmp_path / "source.pdf"
    clean = ["Aviation technical report", "1.1 Length exactly 7 mm."]
    fragmented = ["Mixed^^^broken^^^letters"]
    noisy = [
        "IlpHMeHHMocTb caMOJieTbi Pa3pa6oraHKa PoccnncKaH Oe/jepaqHH",
        "KoppeKTHpyWmHe rOflHOCTH Texm^ecKoe PyKOBO/jHTejiii TpaHcnopTa",
    ]
    path.write_bytes(pdf_bytes([clean, fragmented, noisy]))
    parsed, claims = extract(path)
    assert len(parsed.document.warnings) == 2
    assert "Страница 2" in parsed.document.warnings[0]
    assert "Страница 3" in parsed.document.warnings[1]
    assert claims[0].span.page == 1


def test_unit_column_before_readings_with_stale_xlsx_dimensions(tmp_path):
    wb = Workbook()
    wb.active.append(["Параметр", "Единица", "Значение", "№"])
    wb.active.append(["Длина", "см", 3, 42])
    original = BytesIO()
    wb.save(original)
    path = tmp_path / "source.xlsx"
    with ZipFile(original) as src, ZipFile(path, "w") as out:
        for name in src.namelist():
            content = src.read(name)
            if name == "xl/worksheets/sheet1.xml":
                content = content.replace(b'ref="A1:D2"', b'ref="A1"')
            out.writestr(name, content)
    parsed, claims = extract(path)
    assert parsed.clauses[-1].label == "Sheet!A2:D2"
    assert [(c.value.base_low, c.value.base_unit) for c in claims] == [
        (30, "mm")
    ]


def test_mixed_case_pressure_units_in_excel_columns(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Параметр", "Значение", "Ед. изм."])
    for unit in ("МПа", "мПа", "MPa", "mPa"):
        sheet.append(["Перепад давления", 2, unit])
    path = tmp_path / "pressure.xlsx"
    workbook.save(path)
    _, claims = extract(path)
    assert [(c.value.base_low, c.value.base_unit) for c in claims] == [
        (2_000_000, "Pa"),
        (0.002, "Pa"),
        (2_000_000, "Pa"),
        (0.002, "Pa"),
    ]
