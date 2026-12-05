"""Read measurements stored across value and unit cells in XLSX rows."""

import re

from openpyxl.utils.cell import column_index_from_string

from sbornik.domain.extraction.numeric import find_quantities

_UNIT_HEADER = re.compile(
    r"(?:единиц[аы](?: измерения)?|ед\.?\s*(?:изм\.?)?|units?)", re.I
)
_VALUE_HEADER = re.compile(
    r"(?:значени[ея]|показани[ея]|отсч[её]т|измерени[ея]|номинал"
    r"|value|reading)(?:\s*\d+)?",
    re.I,
)


def _value_columns(headers, unit_col):
    if not headers:
        # Without a header only the immediately preceding cell is certain.
        return [unit_col - 1]
    if not _UNIT_HEADER.fullmatch(headers.get(unit_col, "")):
        return []
    columns = []
    for direction in (-1, 1):
        col = unit_col + direction
        while _VALUE_HEADER.fullmatch(headers.get(col, "")):
            columns.append(col)
            col += direction
        if columns:
            break
    return sorted(columns)


def worksheet_quantities(parsed, rules):
    source = parsed["source_text"]
    layouts = {}
    result = {}
    for row in parsed["clauses"]:
        sheet, _, address = row["label"].rpartition("!")
        origin = re.match(r"[A-Z]+(?=\d)", address)
        if not origin:
            continue
        first_col = column_index_from_string(origin[0])
        text = source[row["start"] : row["end"]]
        cells = {
            index: cell.strip()
            for index, cell in enumerate(text.split(" | "), start=first_col)
        }
        if any(_UNIT_HEADER.fullmatch(value) for value in cells.values()):
            layouts[sheet] = cells
            continue
        headers = layouts.get(sheet, {})
        quantities = []
        for col, unit in cells.items():
            if " ".join(unit.casefold().split()) not in rules.units:
                continue
            for index in _value_columns(headers, col):
                value = cells.get(index)
                if value:
                    joined = f"{value} {unit}"
                    matches = find_quantities(joined, rules=rules)
                    if len(matches) == 1 and matches[0].raw == joined:
                        quantities.append(matches[0])
        if quantities:
            result[row["line"]] = quantities
    return result
