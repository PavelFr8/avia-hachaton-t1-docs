from dataclasses import dataclass, replace
from datetime import date, datetime
from functools import cache
from hashlib import sha256
from pathlib import Path
import re
from typing import Any

from razdel import sentenize
import yaml

from sbornik.adapters.parsers.headers import (
    cover_identity,
    DAY_HEADER,
    directive_issue,
    printed_fields,
    PROVENANCE,
)
from sbornik.domain.extraction.dates import written_date
from sbornik.domain.extraction.directives import revoked_references
from sbornik.domain.extraction.surnames import surname_errors
from sbornik.domain.text import first_line, SOURCE_LINE

_ATX_PREFIX = re.compile(r"^ {0,3}#{1,6}(?=[ \t])")


@cache
def _lexicon() -> dict[str, Any]:
    backend = Path(__file__).resolve().parents[4]
    lexicon_path = backend / "lexicons" / "txt_reader.yaml"
    lexicon = yaml.safe_load(lexicon_path.read_text(encoding="utf-8"))
    lexicon["patterns"] = {
        name: re.compile(value, re.IGNORECASE)
        for name, value in lexicon["patterns"].items()
    }
    labels = "|".join(re.escape(label) for label in lexicon["header_fields"])
    lexicon["patterns"]["header_separator"] = re.compile(
        rf"[.;|]\s*(?=(?:{labels})\s*:)", re.IGNORECASE
    )
    return lexicon


@dataclass(frozen=True)
class _Marker:
    clause_id: str
    body_offset: int
    label: str
    parent_id: str | None
    kind: str = "paragraph"


def read_txt(path: Path, doc_id: str) -> dict[str, Any]:
    """Decode a text or Markdown file for the shared document contract."""
    data = path.read_bytes()
    warnings = []
    markdown = path.suffix.lower() == ".md"
    try:
        source = data.decode("utf-8" if markdown else "utf-8-sig")
    except UnicodeDecodeError:
        source = data.decode("cp1251")
        warnings.append("Использована кодировка Windows-1251")
    if not markdown:
        source = source.replace("\r\n", "\n").replace("\r", "\n")
    return parse_text(path, doc_id, data, source, warnings)


def parse_text(path, doc_id, data, source, warnings):
    """Build the contract on the exact decoded or extracted text."""
    metadata = {
        "doc_id": doc_id,
        "file_name": path.name,
        "format": path.suffix[1:].lower(),
        "sha256": sha256(data).hexdigest(),
        "status": "unknown",
        "created_for_testing": False,
        "supersedes": [],
        "warnings": warnings,
    }
    blocks, clauses = _parse_lines(source, metadata, _lexicon())
    for line, row in enumerate(source.splitlines(), 1):
        for (start, end), correction in surname_errors(row):
            warnings.append(
                f"Строка {line}: регистр фамилии «{row[start:end]}», "
                f"предлагается «{correction}»"
            )
    return {
        "document": metadata,
        "source_text": source,
        "blocks": blocks,
        "clauses": clauses,
    }


def _parse_lines(
    source: str, metadata: dict[str, Any], lexicon: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    blocks: list[dict[str, Any]] = []
    clauses: list[dict[str, Any]] = []
    seen: set[str] = set()
    next_note_number = None
    hierarchy = _ClauseHierarchy()
    parent_for_item = None
    title_pending = True
    block = clause = first_header = last_header = None
    markdown = metadata["format"] == "md"
    issued_at, issued = directive_issue(source, markdown=markdown)
    for line_no, match in enumerate(SOURCE_LINE.finditer(source), start=1):
        start, end = match.span(1)
        row = match[1]
        if not row.strip():
            block = None
            continue
        # Mask ATX heading markers only in the parsing view. Positions and
        # evidence continue to reference the uploaded Markdown.
        if markdown:
            if line_no == 1 and row.startswith("\ufeff"):
                row = " " + row[1:]
            row = _ATX_PREFIX.sub(lambda m: " " * len(m[0]), row)

        note_heading = re.fullmatch(r"\s*примечани[ея]\s*:\s*", row, re.I)
        if note_heading:
            next_note_number = 1
        marker_flag = PROVENANCE.search(row)
        if marker_flag:
            metadata["created_for_testing"] = marker_flag[1].lower() == "true"
        marker = hierarchy.read(
            row, parent_for_item, seen, lexicon["patterns"]
        )
        if (
            not note_heading
            and marker is None
            and (next_note_number == 1 or row.rstrip().endswith(":"))
        ):
            next_note_number = None
        fields = (
            _header_items(row, lexicon, metadata)
            if marker is None and line_no <= 30 and not clauses
            else []
        )
        if start == issued_at and marker is None and not clauses:
            fields.extend(issued.items())
        # Only the title line can establish priority from an unlabelled type.
        if title_pending:
            title = lexicon["patterns"]["typed_title"].fullmatch(row)
            if title:
                fields.extend(title.groupdict().items())
            else:
                title = lexicon["patterns"]["designation_title"].fullmatch(row)
                if title:
                    fields.extend(title.groupdict().items())
                    if any(
                        title["title"].casefold() in names
                        for names in lexicon["document_types"].values()
                    ):
                        fields.append(("doc_type", title["title"]))
                elif heading := lexicon["patterns"]["class_heading"].fullmatch(
                    row
                ):
                    fields.extend(
                        [
                            ("title", row.strip()),
                            ("doc_type", heading["doc_type"]),
                        ]
                    )
            cover = cover_identity(row, source, end, lexicon["patterns"])
            fields.extend(cover.items())
            title_pending = (
                line_no < 5
                and not clauses
                and (
                    any(name == "created_for_testing" for name, _ in fields)
                    or bool(
                        lexicon["patterns"]["cover_issuer"].fullmatch(
                            row.strip()
                        )
                    )
                )
            )
        if fields:
            for name, value in fields:
                _set_metadata(metadata, name, value, lexicon)
            header = _add_block(
                blocks, metadata["doc_id"], "header_field", start, end, line_no
            )
            first_header = first_header or header
            last_header = header
            block = None
            continue

        body = row[marker.body_offset :] if marker else row
        replacement = lexicon["patterns"]["body_supersedes"].fullmatch(body)
        if replacement and replacement["value"] not in metadata["supersedes"]:
            metadata["supersedes"].append(replacement["value"])
        if marker is not None:
            start += marker.body_offset
            block = _add_block(
                blocks, metadata["doc_id"], marker.kind, start, end, line_no
            )
            label = marker.label
            if next_note_number is not None:
                if marker.clause_id == str(next_note_number):
                    label = f"примечание, {label}"
                    next_note_number += 1
                else:
                    next_note_number = None
            clause = {
                "clause_id": marker.clause_id,
                "doc_id": metadata["doc_id"],
                "label": label,
                "parent_id": marker.parent_id,
                "title": None,
                "start": start,
                "end": end,
                "line": line_no,
            }
            clauses.append(clause)
            seen.add(marker.clause_id)
            if marker.kind != "list_item":
                parent_for_item = marker.clause_id
            continue

        if block is None:
            doc_id = metadata["doc_id"]
            block = _add_block(
                blocks, doc_id, "paragraph", start, end, line_no
            )
        else:
            block["end"] = end
        if clause is not None:
            clause["end"] = end

    # Wrapped PDF lines may split the identifier, date and operative verb.
    for item in blocks:
        body = source[item["start"] : item["end"]]
        if not re.search(r"директив|ДЛГ", body, re.I):
            continue
        refs = revoked_references(body, lexicon["patterns"])
        if len(refs) < 2:
            refs = [
                ref
                for sentence in sentenize(body)
                for ref in revoked_references(
                    sentence.text, lexicon["patterns"]
                )
            ]
        for ref in refs:
            if ref["designation"] not in metadata["supersedes"]:
                metadata["supersedes"].append(ref["designation"])
    if "doc_type" in metadata:
        metadata.setdefault(
            "priority_level",
            lexicon["priority_levels"].get(metadata["doc_type"]),
        )
    _mark_headings(source, clauses, blocks)
    if first_header is not None and last_header is not None:
        start, end = first_header["start"], last_header["end"]
        metadata["header_span"] = {
            "doc_id": metadata["doc_id"],
            "clause": "header",
            "clause_label": "шапка документа",
            "line": first_header["line"],
            "start": start,
            "end": end,
            "quote": source[start:end],
        }
    return blocks, clauses


def _add_block(
    blocks: list[dict[str, Any]],
    doc_id: str,
    kind: str,
    start: int,
    end: int,
    line: int,
) -> dict[str, Any]:
    block = {
        "block_id": f"{doc_id}-BLK-{len(blocks) + 1:04d}",
        "doc_id": doc_id,
        "kind": kind,
        "start": start,
        "end": end,
        "line": line,
    }
    blocks.append(block)
    return block


# A running page heading can repeat the current chapter without opening a new
# clause. Quoted paragraphs in an amendment keep their printed numbering.
_CHAPTER = re.compile(r"^\s*глава\s+(\d+)\.(?:\s+(?=[А-ЯЁA-Z])|$)", re.I)
_POINT = r"\d+(?:\.\d+)*(?:\s*\(\d+\))?"
_AMENDMENT = re.compile(
    r"(?:\bпункт(?:ы)?\s+|\bдополнить\s+пункт(?:ом|ами)\s+)"
    rf"(?P<first>{_POINT})(?:\s*[–—-]\s*(?P<last>{_POINT}))?\s+"
    r"(?:изложить\s+в\s+следующей\s+редакции|следующего\s+содержания)\s*:",
    re.I,
)


def _point_parts(number):
    return tuple(int(part) for part in re.findall(r"\d+", number))


class _ClauseHierarchy:
    def __init__(self):
        self.chapter = None
        self.outer = None
        self.instruction = ""
        self.range = None

    def _inside_amendment(self, key):
        if not self.range:
            return False
        first, last = self.range
        parts = _point_parts(key)
        return (
            parts
            and parts[:-1] == first[:-1] == last[:-1]
            and first[-1] <= parts[-1] <= last[-1]
            and ("(" in key) == self.inserted
        )

    def _check_instruction(self):
        match = _AMENDMENT.search(self.instruction)
        if match:
            first = match["first"]
            self.range = (
                _point_parts(first),
                _point_parts(match["last"] or first),
            )
            self.inserted = "(" in first

    def read(self, row, base, seen, patterns):
        chapter = _CHAPTER.match(row)
        if chapter:
            chapter_key = f"гл. {chapter[1]}"
            if self.chapter == chapter_key:
                return None
            self.chapter = chapter_key
            self.outer = self.range = None
            self.instruction = ""
            seen.clear()
            return _Marker(chapter_key, 0, chapter_key, None, "heading")

        quote = re.match(r'^\s*[«“"]', row) if self.range else None
        offset = quote.end() if quote else 0
        marker = _read_marker(row[offset:], base, seen, patterns)
        if marker and self._inside_amendment(marker.clause_id):
            return replace(
                marker,
                body_offset=offset + marker.body_offset,
                label=f"п. {self.outer} изменений, {marker.label}",
                parent_id=(
                    self.outer if marker.clause_id != self.outer else None
                ),
            )
        if quote:
            return None
        if marker is None:
            if self.outer and self.range is None:
                self.instruction = (self.instruction + " " + row)[-400:]
                self._check_instruction()
            return None

        self.outer = marker.clause_id
        self.instruction = row[marker.body_offset :]
        self.range = None
        self._check_instruction()
        if patterns["appendix"].match(row):
            self.chapter = None
        if self.chapter:
            marker = replace(
                marker,
                label=f"{self.chapter}, {marker.label}",
                parent_id=marker.parent_id or self.chapter,
            )
        return marker


def _read_marker(
    row: str,
    base: str | None,
    seen: set[str],
    patterns: dict[str, re.Pattern[str]],
) -> _Marker | None:
    appendix = patterns["appendix"].match(row)
    if appendix:
        key = appendix["id"].upper()
        return _Marker(key, len(row) - len(row.lstrip()), row, None, "heading")
    item = patterns["item"].match(row)
    if item and base is not None:
        letter = item["letter"].lower()
        return _Marker(
            f"{base}.{letter}",
            item.end(),
            f"п. {base} {letter})",
            base,
            "list_item",
        )
    marker = patterns["clause"].match(row)
    if not marker:
        return None
    key = marker["id"].upper()
    if marker["insert"]:
        key += marker["insert"]
    if patterns["date_number"].fullmatch(key) or patterns[
        "written_date"
    ].match(row):
        return None
    body = row[marker.end() :]
    if key.isdigit() and marker["suffix"] is None:
        if DAY_HEADER.match(body):
            return None
        thousands = patterns["grouped_digits"].match(body)
        if thousands and patterns["leading_unit"].match(
            body[thousands.end() :]
        ):
            return None
    if patterns["leading_unit"].match(body):
        return None
    if marker["letter"]:
        letter = marker["letter"].lower()
        parent = key if key in seen else _nearest_parent(key, seen)
        return _Marker(
            f"{key}.{letter}",
            marker.end(),
            f"п. {key} {letter})",
            parent,
            "list_item",
        )
    if marker["suffix"] == ")" and "." not in key and base and "." in base:
        return _Marker(
            f"{base}.{key}",
            marker.end(),
            f"п. {base} {key})",
            base,
            "list_item",
        )
    return _Marker(key, marker.end(), f"п. {key}", _nearest_parent(key, seen))


def _nearest_parent(key: str, seen: set[str]) -> str | None:
    if "(" in key:
        root = key.split("(", 1)[0]
        if root in seen:
            return root
    parents = key.split(".")[:-1]
    while parents:
        candidate = ".".join(parents)
        if candidate in seen:
            return candidate
        parents.pop()
    return None


def _mark_headings(
    source: str, clauses: list[dict[str, Any]], blocks: list[dict[str, Any]]
) -> None:
    has_children = {clause["parent_id"] for clause in clauses}
    by_start = {block["start"]: block for block in blocks}
    for clause in clauses:
        block = by_start[clause["start"]]
        title = first_line(source, clause["start"], clause["end"])
        is_heading = (
            clause["clause_id"] in has_children
            or title.rstrip().endswith(":")
            or block["kind"] == "heading"
        )
        if is_heading:
            clause["title"] = title
            if block["kind"] != "list_item":
                block["kind"] = "heading"


def _header_items(row, lexicon, metadata) -> list[tuple[str, str]]:
    patterns = lexicon["patterns"]
    label = patterns["header"].match(row)
    name = (
        lexicon["header_fields"].get(label["field"].strip().casefold())
        if label
        else None
    )
    parts = patterns["header_separator"].split(row) if name else [row]
    return [
        item
        for part in parts
        for item in _header_fields(part, lexicon, metadata).items()
    ]


def _header_fields(row, lexicon, metadata) -> dict[str, str]:
    patterns = lexicon["patterns"]
    date_only = patterns["revision_date_only"].fullmatch(row)
    if date_only:
        return date_only.groupdict()
    revision = patterns["dated_revision"].fullmatch(row.strip())
    if revision:
        return {k: v for k, v in revision.groupdict().items() if v}
    revision = patterns["revision"].fullmatch(row)
    if revision:
        printed = printed_fields(row, metadata)
        if "version_date" in printed or "effective_date" in printed:
            return printed
        return {k: v for k, v in revision.groupdict().items() if v}
    match = patterns["header"].match(row)
    if match:
        key = lexicon["header_fields"].get(match["field"].strip().casefold())
        if key:
            return {key: match["value"].strip()}
    printed = printed_fields(row, metadata)
    if printed:
        return printed
    match = patterns["supersedes"].match(row)
    if match:
        return {"supersedes": match["supersedes"].strip()}
    return {}


def _set_metadata(
    metadata: dict[str, Any], name: str, value: str, lexicon: dict[str, Any]
) -> None:
    if name == "applicability":
        return
    if name == "supersedes" and value:
        metadata[name].append(value)
    elif name == "created_for_testing":
        if value.casefold() in {"true", "false"}:
            metadata[name] = value.casefold() == "true"
        else:
            metadata["warnings"].append(f"Некорректное поле шапки: {name}")
    elif name in {
        "version_date",
        "effective_date",
        "effective_until",
        "retrieved_at",
    }:
        parsed_date = _parse_date(value)
        if parsed_date is None:
            metadata["warnings"].append(f"Не удалось разобрать дату: {value}")
        else:
            metadata[name] = parsed_date.isoformat()
    elif name == "doc_type":
        mapped = _lookup(value, lexicon["document_types"])
        if mapped is None:
            metadata["warnings"].append(f"Неизвестный тип документа: {value}")
        else:
            metadata[name] = mapped
    elif name == "priority_level":
        _set_printed_level(metadata, value, lexicon)
    elif name == "status":
        mapped = _lookup(value, lexicon["document_statuses"])
        if mapped is None:
            warning = f"Неизвестный статус документа: {value}"
            metadata["warnings"].append(warning)
        else:
            metadata[name] = mapped
    elif name == "source_url":
        if value.startswith(("http://", "https://")):
            metadata[name] = value
    elif name in {"title", "designation", "edition"} and value:
        metadata[name] = value
    else:
        metadata["warnings"].append(f"Некорректное поле шапки: {name}")


def _parse_date(value: str) -> date | None:
    for pattern in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return written_date(value)


def _set_printed_level(metadata, value, lexicon) -> None:
    match = lexicon["patterns"]["printed_level"].fullmatch(value)
    try:
        level = int(match["number"]) if match else None
    except ValueError:
        level = None
    if level is None:
        metadata["warnings"].append(f"Не удалось разобрать уровень: {value}")
    elif level != metadata.get("priority_level", level):
        metadata["warnings"].append("В шапке указаны разные уровни документа")
        level = None
    metadata["priority_level"] = level
    if match and match["category"] and "doc_type" not in metadata:
        _set_metadata(metadata, "doc_type", match["category"], lexicon)


def _lookup(value: str, aliases: dict[str, list[str]]) -> str | None:
    value = value.casefold()
    for key, names in aliases.items():
        if value in names:
            return key
    words = value.split()
    for key, names in aliases.items():
        if any(name in words for name in names):
            return key
    return None
