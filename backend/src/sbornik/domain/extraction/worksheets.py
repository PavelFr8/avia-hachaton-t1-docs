"""Read measurements stored across value and unit cells in XLSX rows."""

import re

from openpyxl.utils.cell import column_index_from_string

from sbornik.domain.extraction.numeric import find_quantities
from sbornik.domain.extraction.surnames import surname_cell_error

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


def _sheet_rows(parsed):
    for row in parsed["clauses"]:
        sheet, _, address = row["label"].rpartition("!")
        origin = re.match(r"([A-Z]+)(\d+)", address)
        if origin:
            first = column_index_from_string(origin[1])
            text = parsed["source_text"][row["start"] : row["end"]]
            yield sheet, int(origin[2]), row["line"], first, text.split(" | ")


def worksheet_surnames(parsed):
    columns = set()
    previous_sheet, previous_row = "", 0
    result = {}
    for sheet, number, line, first, cells in _sheet_rows(parsed):
        if sheet != previous_sheet or number != previous_row + 1:
            columns.clear()
        previous_sheet, previous_row = sheet, number
        headers = {
            col
            for col, cell in enumerate(cells, first)
            if cell.strip().casefold() == "фамилия"
        }
        if headers:
            columns = headers
            continue
        offset = 0
        for col, cell in enumerate(cells, first):
            if col in columns and (error := surname_cell_error(cell)):
                (left, right), replacement = error
                result.setdefault(line, []).append(
                    ((offset + left, offset + right), replacement)
                )
            offset += len(cell) + len(" | ")
    return result


def worksheet_quantities(parsed, rules):
    layouts = {}
    result = {}
    for sheet, _, line, first, raw_cells in _sheet_rows(parsed):
        cells = {i: cell.strip() for i, cell in enumerate(raw_cells, first)}
        if any(_UNIT_HEADER.fullmatch(value) for value in cells.values()):
            layouts[sheet] = cells
            continue
        headers = layouts.get(sheet, {})
        quantities = []
        for col, unit in cells.items():
            spelling = " ".join(unit.split())
            if (
                spelling not in rules.exact_units
                and spelling.casefold() not in rules.units
            ):
                continue
            for index in _value_columns(headers, col):
                value = cells.get(index)
                if value:
                    joined = f"{value} {unit}"
                    matches = find_quantities(joined, rules=rules)
                    if len(matches) == 1 and matches[0].raw == joined:
                        quantities.append(matches[0])
        if quantities:
            result[line] = quantities
    return result
