"""Read document formats into the same text and offset space as TXT."""

from dataclasses import dataclass
from io import BytesIO

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from openpyxl import load_workbook
import pdfplumber

from sbornik.adapters.parsers.txt import parse_text


@dataclass
class Segment:
    text: str
    page: int | None = None
    row_label: str | None = None


def _assemble(path, doc_id, data, segments, warnings):
    parts = []
    locations = {}
    line = 1
    for segment in segments:
        if not segment.text.strip():
            continue
        parts.append(segment.text)
        end = line + segment.text.count("\n") + 1
        for line_num in range(line, end):
            locations[line_num] = segment
        line = end + 1
    parsed = parse_text(path, doc_id, data, "\n\n".join(parts), warnings)
    rows = []
    for block in parsed["blocks"]:
        segment = locations[block["line"]]
        block["page"] = segment.page
        if segment.row_label:
            if block["kind"] != "header_field":
                block["kind"] = "table_row"
            if path.suffix.lower() == ".xlsx":
                rows.append(
                    dict(
                        clause_id=segment.row_label,
                        doc_id=doc_id,
                        label=segment.row_label,
                        parent_id=None,
                        title=None,
                        start=block["start"],
                        end=block["end"],
                        line=block["line"],
                    )
                )
    if path.suffix.lower() == ".xlsx":
        parsed["clauses"] = rows
    header = parsed["document"].get("header_span")
    if header:
        header["page"] = locations[header["line"]].page
    return parsed


def read_pdf(path, doc_id):
    data = path.read_bytes()
    warnings = []
    segments = []
    with pdfplumber.open(BytesIO(data)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if text.strip():
                segments.append(Segment(text, page=page.page_number))
            else:
                warnings.append(
                    f"Страница {page.page_number}: нет текстового слоя, "
                    "нужна проверка человеком"
                )
            page.close()
    return _assemble(path, doc_id, data, segments, warnings)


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


def read_docx(path, doc_id):
    data = path.read_bytes()
    doc = Document(BytesIO(data))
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
    book = load_workbook(BytesIO(data), read_only=True, data_only=False)
    segments = []
    warnings = []
    try:
        for sheet in book.worksheets:
            for index, row in enumerate(sheet.iter_rows(), 1):
                fields = []
                for cell in row:
                    if cell.data_type in {"f", "e"}:
                        warnings.append(
                            f"{sheet.title}!{cell.coordinate}: "
                            "формула или ошибка, "
                            "нужна проверка значения"
                        )
                    elif cell.value is not None:
                        fields.append(str(cell.value))
                if fields:
                    label = f"{sheet.title}!{index}"
                    segments.append(
                        Segment(" | ".join(fields), row_label=label)
                    )
    finally:
        book.close()
    return _assemble(path, doc_id, data, segments, warnings)
