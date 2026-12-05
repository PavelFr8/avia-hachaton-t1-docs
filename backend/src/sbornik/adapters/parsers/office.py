"""Read document formats into the same text and offset space as TXT."""

from dataclasses import dataclass
from io import BytesIO
import re
import subprocess

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from openpyxl import load_workbook
import pdfplumber

from sbornik.adapters.parsers.headers import running_edition
from sbornik.adapters.parsers.ocr import OcrError, recognize_page
from sbornik.adapters.parsers.ocr_figures import CAPTION
from sbornik.adapters.parsers.txt import parse_text
from sbornik.domain.extraction.worksheets import worksheet_surnames


@dataclass
class Segment:
    text: str
    page: int | None = None
    row_label: str | None = None


def _assemble(path, doc_id, data, segments, warnings):
    parts = []
    locations = {}
    rows = []
    line = 1
    offset = 0
    is_worksheet = path.suffix.lower() == ".xlsx"
    for segment in segments:
        if not segment.text.strip():
            continue
        parts.append(segment.text)
        if is_worksheet:
            rows.append(
                dict(
                    clause_id=segment.row_label,
                    doc_id=doc_id,
                    label=segment.row_label,
                    parent_id=None,
                    title=None,
                    start=offset,
                    end=offset + len(segment.text),
                    line=line,
                )
            )
        end = line + segment.text.count("\n") + 1
        for line_num in range(line, end):
            locations[line_num] = segment
        line = end + 1
        offset += len(segment.text) + 2
    parsed = parse_text(path, doc_id, data, "\n\n".join(parts), warnings)
    if path.suffix.lower() == ".pdf" and locations and locations[1].page == 1:
        edition = running_edition(parts)
        document = parsed["document"]
        if edition and all(
            document.get(k) in (None, v) for k, v in edition.items()
        ):
            document.update(edition)
            cover = parts[0]
            document["header_span"] = {
                "doc_id": doc_id,
                "clause": "header",
                "clause_label": "титульный лист",
                "line": 1,
                "start": 0,
                "end": len(cover),
                "quote": cover,
            }
    for block in parsed["blocks"]:
        segment = locations[block["line"]]
        block["page"] = segment.page
        if segment.row_label and block["kind"] != "header_field":
            block["kind"] = "table_row"
    if is_worksheet:
        parsed["clauses"] = rows
        header_lines = {
            block["line"]
            for block in parsed["blocks"]
            if block["kind"] == "header_field"
        }
        parsed["blocks"] = [
            dict(
                block_id=f"{doc_id}-BLK-{index:04d}",
                doc_id=doc_id,
                kind=(
                    "header_field"
                    if row["line"] in header_lines
                    else "table_row"
                ),
                line=row["line"],
                start=row["start"],
                end=row["end"],
            )
            for index, row in enumerate(rows, 1)
        ]
    header = parsed["document"].get("header_span")
    if header:
        header["page"] = locations[header["line"]].page
    return parsed


_BROKEN_GLYPHS = re.compile(r"\ufffd|\(cid:\d+\)|\^{3,}")
_FRAGMENT = re.compile(
    r"(?<=[a-z])[A-Z]|(?<=[a-z])[0-9](?=[A-Za-z])"
    r"|(?<=[A-Za-z])[/;^()](?=[A-Za-z])"
)


def _looks_damaged(text):
    if _BROKEN_GLYPHS.search(text):
        return True
    # Corrupted Cyrillic layers often use intermixed Latin glyphs and
    # punctuation throughout the page. A technical code alone is normal.
    words = text.split()
    fragmented = sum(len(_FRAGMENT.findall(word)) >= 2 for word in words)
    return fragmented >= 8 and fragmented >= len(words) * 0.15


def _page_text(page, warnings, ocr_pages):
    """Текст страницы; номер страницы с текстом от OCR — в ocr_pages."""
    text = page.extract_text() or ""
    if not text.strip():
        reason = "нет текстового слоя"
        if not (page.images or page.curves or page.rects or page.lines):
            warnings.append(
                f"Страница {page.page_number}: {reason}, "
                "нужна проверка человеком"
            )
            return ""
    elif _looks_damaged(text):
        reason = "текстовый слой может быть повреждён"
    elif len(text.split()) < 50 and any(
        image["width"] * image["height"] > 0.6 * page.width * page.height
        for image in page.images
    ):
        reason = "частичный текстовый слой поверх изображения"
    else:
        return text
    try:
        recognized = recognize_page(page)
        if not recognized.strip() or _looks_damaged(recognized):
            raise OcrError("машиночитаемый текст не получен")
    except (
        OcrError,
        OSError,
        subprocess.SubprocessError,
        RuntimeError,
    ) as error:
        warnings.append(
            f"Страница {page.page_number}: {reason}, OCR не завершён "
            f"({error}), нужна проверка человеком"
        )
        if _looks_damaged(text):
            lines = [
                line for line in text.splitlines() if not _looks_damaged(line)
            ]
            cleaned = "\n".join(lines)
            return "" if _looks_damaged(cleaned) else cleaned
        return text
    ocr_pages.append(page.page_number)
    if all(CAPTION.fullmatch(s) for s in recognized.splitlines()):
        warnings.append(
            f"Страница {page.page_number}: {reason}, "
            "OCR распознал только подписи к рисункам, "
            "чертёж требует просмотра человеком"
        )
        if text.strip() and not _looks_damaged(text):
            missing = [
                line
                for line in recognized.splitlines()
                if line not in text.splitlines()
            ]
            return "\n".join([text, *missing])
        return recognized
    warnings.append(
        f"Страница {page.page_number}: {reason}, текст получен OCR rus+eng; "
        "числа и обозначения требуют сверки с оригиналом"
    )
    return recognized


def read_pdf(path, doc_id):
    data = path.read_bytes()
    warnings = []
    segments = []
    ocr_pages = []
    with pdfplumber.open(BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = _page_text(page, warnings, ocr_pages)
            if text.strip():
                segments.append(Segment(text, page=page.page_number))
            page.close()
    parsed = _assemble(path, doc_id, data, segments, warnings)
    parsed["document"]["ocr_pages"] = ocr_pages
    return parsed


class WordNumbering:
    """Resolve explicit list numbering and numbering inherited from styles."""

    def __init__(self, doc):
        self.lists = {}
        self.styles = {}
        self.counters = {}
        try:
            root = doc.part.numbering_part.element
        except (KeyError, NotImplementedError):
            return
        definitions = {
            int(el.get(qn("w:abstractNumId"))): el
            for el in root.findall(qn("w:abstractNum"))
        }
        for num in root.findall(qn("w:num")):
            key = int(num.get(qn("w:numId")))
            abstract = definitions.get(num.abstractNumId.val)
            if abstract is None:
                continue
            levels = {}
            overrides = {
                int(item.get(qn("w:ilvl"))): item
                for item in num.findall(qn("w:lvlOverride"))
            }
            for item in abstract.findall(qn("w:lvl")):
                level = int(item.get(qn("w:ilvl")))
                override = overrides.get(level)
                start_override = None
                if override is not None:
                    start_override = override.find(qn("w:startOverride"))
                    replacement = override.find(qn("w:lvl"))
                    if replacement is not None:
                        item = replacement

                def value(tag, default):
                    node = item.find(qn("w:" + tag))
                    return (
                        node.get(qn("w:val")) if node is not None else default
                    )

                start = (
                    int(start_override.get(qn("w:val")))
                    if start_override is not None
                    else int(value("start", "1"))
                )
                levels[level] = (
                    start,
                    value("numFmt", "decimal"),
                    value("lvlText", f"%{level+1}."),
                )
                style = value("pStyle", None)
                if style is not None:
                    self.styles.setdefault(style, (key, level))
            self.lists[key] = levels

    def prefix(self, paragraph):
        style = paragraph.style
        props = [paragraph._p.pPr]
        while style is not None:
            props.append(style.element.pPr)
            style = style.base_style
        key = level = None
        for prop in props:
            numbering = prop.numPr if prop is not None else None
            if numbering is None:
                continue
            if level is None and numbering.ilvl is not None:
                level = numbering.ilvl.val
            if key is None and numbering.numId is not None:
                key = numbering.numId.val
        if key is None:
            key, style_level = self.styles.get(
                paragraph.style.style_id, (None, 0)
            )
            if level is None:
                level = style_level
        level = level or 0
        levels = self.lists.get(key, {})
        if level not in levels:
            return ""
        start, fmt, template = levels[level]
        counters = self.counters.setdefault(key, {})
        for lower in list(counters):
            if lower > level:
                del counters[lower]
        counters[level] = counters.get(level, start - 1) + 1
        if fmt == "bullet":
            return "• "
        for index in range(level + 1):
            initial, display, _ = levels.get(index, (1, "decimal", ""))
            n = counters.get(index, initial)
            if display == "decimal":
                label = str(n)
            elif display in {"upperLetter", "lowerLetter"} and 1 <= n <= 26:
                label = chr((65 if display == "upperLetter" else 97) + n - 1)
            else:
                return ""
            template = template.replace(f"%{index+1}", label)
        return template + " "


class InvalidOfficeFile(ValueError):
    """The package cannot be read as the declared Office file type."""


def read_docx(path, doc_id):
    data = path.read_bytes()
    try:
        doc = Document(BytesIO(data))
    except ValueError as error:
        raise InvalidOfficeFile from error
    numbering = WordNumbering(doc)
    segments = []
    for element in doc.iter_inner_content():
        if isinstance(element, Table):
            for row in element.rows:
                cells = list({cell._tc: cell for cell in row.cells}.values())
                segments.append(
                    Segment(
                        " | ".join(cell.text for cell in cells),
                        row_label="таблица",
                    )
                )
        else:
            segments.append(Segment(numbering.prefix(element) + element.text))
    return _assemble(path, doc_id, data, segments, [])


def read_xlsx(path, doc_id):
    data = path.read_bytes()
    try:
        book = load_workbook(BytesIO(data), read_only=True, data_only=False)
    except (OSError, ValueError) as error:
        raise InvalidOfficeFile from error
    segments = []
    warnings = []
    try:
        for sheet in book.worksheets:
            # Some producers declare A1 as the entire worksheet.
            sheet.reset_dimensions()
            for row in sheet.iter_rows():
                cells = [cell for cell in row if cell.value is not None]
                if not cells:
                    continue
                first, last = cells[0], cells[-1]
                fields = [""] * (last.column - first.column + 1)
                for cell in cells:
                    if cell.data_type in {"f", "e"}:
                        warnings.append(
                            f"{sheet.title}!{cell.coordinate}: "
                            "формула или ошибка, нужна проверка значения"
                        )
                    else:
                        fields[cell.column - first.column] = str(cell.value)
                if any(fields):
                    label = f"{sheet.title}!{first.coordinate}"
                    if last.column != first.column:
                        label += f":{last.coordinate}"
                    segments.append(
                        Segment(" | ".join(fields), row_label=label)
                    )
    finally:
        book.close()
    parsed = _assemble(path, doc_id, data, segments, warnings)
    names = worksheet_surnames(parsed)
    for row in parsed["clauses"]:
        for (start, end), correction in names.get(row["line"], ()):
            offset = row["start"]
            original = parsed["source_text"][offset + start : offset + end]
            warnings.append(
                f"{row['label']}: регистр фамилии «{original}», "
                f"предлагается «{correction}»"
            )
    return parsed
