from datetime import date
from hashlib import sha256

from sbornik.adapters.parsers import parse_document
from sbornik.domain.enums import FileFormat
from tests.conftest import analyze


def test_new_run_checks_original_scan_and_keeps_old_run_and_manual_fields(
    client, container, tmp_path, monkeypatch
):
    from sbornik.application import legacy_directive_scan

    suspect = "2024-ЕАТА-28001А-42"
    corrected = "2024-FATA-28001A-42"
    source = (
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n"
        f"02 июня 2024 года № {suspect}\n"
        "Применимость — воздушные суда\n1. Выполнить осмотр."
    )
    text_file = tmp_path / "source.txt"
    text_file.write_text(source)
    parsed = parse_document(text_file, "DOC-001")
    raw = b"original archived PDF"
    digest = sha256(raw).hexdigest()
    parsed.document = parsed.document.model_copy(
        update={
            "format": FileFormat.PDF,
            "file_name": "unrelated.pdf",
            "ocr_pages": [1],
            "sha256": digest,
        }
    )
    container.repository.save_document(parsed)
    record = container.repository.get_run_parsed

    read = []

    def read_page(content):
        read.append(content)
        return source.replace(suspect, corrected)

    monkeypatch.setattr(legacy_directive_scan, "_read_first_page", read_page)
    original_run = analyze(client)["run_id"]
    assert record(original_run, "DOC-001").document.designation == suspect
    original = container.documents.uploads_dir / "DOC-001" / "unrelated.pdf"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"other document")
    assert (
        record(analyze(client)["run_id"], "DOC-001").document.designation
        == suspect
    )
    assert not read

    original.write_bytes(raw)
    refreshed_run = analyze(client)["run_id"]
    actual = record(refreshed_run, "DOC-001")
    assert actual.document.designation == corrected
    assert actual.document.version_date == date(2024, 6, 2)
    assert actual.source_text == source.replace(suspect, corrected)
    assert actual.document.header_span.quote in actual.source_text
    assert actual.blocks == parsed.blocks and actual.clauses == parsed.clauses
    assert record(original_run, "DOC-001") == parsed
    assert container.repository.get_parsed("DOC-001") == parsed
    assert record(analyze(client)["run_id"], "DOC-001") == actual
    assert read == [raw]
    client.patch(
        "/api/documents/DOC-001", json={"designation": "Правка эксперта"}
    )
    edited = record(analyze(client)["run_id"], "DOC-001")
    assert edited.document.designation == "Правка эксперта"
    assert edited.source_text == source
    assert read == [raw]
