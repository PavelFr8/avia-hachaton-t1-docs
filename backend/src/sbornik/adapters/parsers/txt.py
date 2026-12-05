from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from hashlib import sha256
from pathlib import Path
import re
from typing import Any
import unicodedata

import yaml


@cache
def _lexicon() -> dict[str, Any]:
    backend = Path(__file__).resolve().parents[4]
    lexicon_path = backend / "lexicons" / "txt_reader.yaml"
    lexicon = yaml.safe_load(lexicon_path.read_text(encoding="utf-8"))
    lexicon["patterns"] = {
        name: re.compile(value, re.IGNORECASE)
        for name, value in lexicon["patterns"].items()
    }
    return lexicon


@dataclass(frozen=True)
class _Marker:
    clause_id: str
    body_offset: int
    label: str
    parent_id: str | None
    kind: str = "paragraph"


def read_txt(path: Path, doc_id: str) -> dict[str, Any]:
    """Prepare a UTF-8/CP1251 TXT payload for the shared ParsedDocument."""
    data = path.read_bytes()
    warnings = []
    try:
        source = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        source = data.decode("cp1251")
        warnings.append("Использована кодировка Windows-1251")
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    return parse_text(path, doc_id, data, source, warnings)


def parse_text(path, doc_id, data, source, warnings):
    """Build the contract on the exact decoded or extracted text."""
    metadata = {
        "doc_id": doc_id,
        "file_name": path.name,
        "format": path.suffix[1:].lower(),
        "sha256": (
            canonical_sha256(source)
            if path.suffix.lower() == ".txt"
            else sha256(data).hexdigest()
        ),
        "status": "unknown",
        "created_for_testing": False,
        "supersedes": [],
        "warnings": warnings,
    }
    blocks, clauses = _parse_lines(source, metadata, _lexicon())
    return {
        "document": metadata,
        "source_text": source,
        "blocks": blocks,
        "clauses": clauses,
    }


def canonical_sha256(source: str) -> str:
    """Return a line-ending independent hash for decoded document text."""
    canonical = source.replace("\r\n", "\n").replace("\r", "\n")
    canonical = unicodedata.normalize("NFC", canonical)
    return sha256(canonical.encode("utf-8")).hexdigest()


def _parse_lines(
    source: str, metadata: dict[str, Any], lexicon: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    blocks: list[dict[str, Any]] = []
    clauses: list[dict[str, Any]] = []
    seen: set[str] = set()
    offset = 0
    parent_for_item = None
    block = clause = first_header = last_header = None
    for line_no, row in enumerate(source.split("\n"), start=1):
        start, end = offset, offset + len(row)
        offset = end + 1
        if not row.strip():
            block = None
            continue

        fields = (
            _header_fields(row, lexicon)
            if line_no <= 30 and not clauses
            else {}
        )
        _append_quality_warnings(metadata, row)
        if fields:
            for name, value in fields.items():
                _set_metadata(metadata, name, value, lexicon)
            header = _add_block(
                blocks, metadata["doc_id"], "header_field", start, end, line_no
            )
            first_header = first_header or header
            last_header = header
            block = None
            continue

        marker = _read_marker(row, parent_for_item, seen, lexicon["patterns"])
        body = row[marker.body_offset :] if marker else row
        replacement = lexicon["patterns"]["body_supersedes"].fullmatch(body)
        if replacement and replacement["value"] not in metadata["supersedes"]:
            metadata["supersedes"].append(replacement["value"])
        if marker is not None:
            start += marker.body_offset
            block = _add_block(
                blocks, metadata["doc_id"], marker.kind, start, end, line_no
            )
            clause = {
                "clause_id": marker.clause_id,
                "doc_id": metadata["doc_id"],
                "label": marker.label,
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
    if patterns["date_number"].fullmatch(key):
        return None
    body = row[marker.end() :]
    if key.isdigit() and marker["suffix"] is None:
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
        first_line = source[clause["start"] : clause["end"]].split("\n", 1)[0]
        is_heading = (
            clause["clause_id"] in has_children
            or first_line.rstrip().endswith(":")
            or block["kind"] == "heading"
        )
        if is_heading:
            clause["title"] = first_line
            if block["kind"] != "list_item":
                block["kind"] = "heading"


def _header_fields(row: str, lexicon: dict[str, Any]) -> dict[str, str]:
    patterns = lexicon["patterns"]
    revision = patterns["revision"].fullmatch(row)
    if revision:
        return {k: v for k, v in revision.groupdict().items() if v}
    match = patterns["header"].match(row)
    if match:
        key = lexicon["header_fields"].get(match["field"].strip().casefold())
        if key:
            return {key: match["value"].strip()}
    match = patterns["supersedes"].match(row)
    if match:
        return {"supersedes": match["supersedes"].strip()}
    return {}


_PERSON_FIELD = re.compile(
    r"^\s*(?P<field>фамилия|имя|отчество|разработал|проверил|утвердил)"
    r"\s*:\s*(?P<value>.+?)\s*$",
    re.IGNORECASE,
)
_CYRILLIC = re.compile(r"[А-Яа-яЁё]")
_LATIN = re.compile(r"[A-Za-z]")


def _append_quality_warnings(metadata: dict[str, Any], row: str) -> None:
    """Record visible metadata anomalies without changing the source text."""
    match = _PERSON_FIELD.match(row)
    if match is None:
        return

    field = match["field"].casefold()
    value = unicodedata.normalize("NFC", match["value"].strip())
    warnings = metadata.setdefault("warnings", [])
    if value and value[0].isalpha() and value[0].islower():
        warnings.append(f"lowercase_person_name:{field}:{value}")
    if _CYRILLIC.search(value) and _LATIN.search(value):
        warnings.append(f"mixed_script_person_name:{field}:{value}")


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
    elif name in {"version_date", "effective_date", "retrieved_at"}:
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
            metadata["priority_level"] = lexicon["priority_levels"].get(mapped)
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
    return None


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
