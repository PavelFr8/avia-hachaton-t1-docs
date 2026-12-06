from datetime import date

from PIL import Image
import pytest

from sbornik.adapters.parsers import ocr


@pytest.mark.parametrize(
    "tokens,reads,expected",
    [
        (
            ["№", "2024-ЕАТА-28001Е-42", "от", "08.05.2024"],
            ["2024-FATA-28001F-42"] * 2,
            "2024-FATA-28001F-42",
        ),
        (
            ["08.05.2024", "№", "2024-FATA-28001F-42"],
            ["2024-FATA-28001F-42"] * 2,
            "2024-FATA-28001F-42",
        ),
        (["№", "2024-ЕАТА-28001Е-42", "от", "07.05.2024"], [], None),
        (["№", "2024-ЕАТА-28001Е-42", "от", "08.05.2024"] * 2, [], None),
        (
            ["№", "2024-ЕАТА-28001Е-42", "от", "08.05.2024"],
            ["2024-FATA-28001F-41"] * 2,
            None,
        ),
        (
            ["№", "2024-ЕАТА-28001Е-42", "от", "08.05.2024"],
            ["2024-FATA-28001F-42", "2024-FATA-28001E-42"],
            None,
        ),
    ],
)
def test_independent_readings_of_same_dated_word(tokens, reads, expected):
    target = ("2024-ЕАТА-28001Е-42", date(2024, 5, 8))
    result = {target: None}
    words = [
        {"text": token, "left": 4, "top": 4, "width": 140, "height": 20}
        for token in tokens
    ]
    outputs = iter(reads)
    ocr.verify_citations(
        [words], Image.new("L", (165, 50)), lambda *args: next(outputs), result
    )
    assert result[target] == expected


def test_only_cited_operational_word_changes_in_the_new_run(
    tmp_path, client, container, monkeypatch
):
    from hashlib import sha256
    from sbornik.adapters.parsers import parse_document
    from sbornik.application import legacy_directive_scan
    from sbornik.domain.enums import FileFormat
    from tests.conftest import analyze

    old, new = "2024-ЕАТА-28001Е-42", "2024-FATA-28001F-42"
    day = date(2024, 5, 8)
    original = (
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n01 июня 2025 года № 2025-901-11\n"
        "1. Выполнить осмотр.\n"
        f"2. Отменить директиву № {old} от 08.05.2024.\n"
        "3. Для справки указан номер 2024-ЕАТА-28001Е-99 от 08.05.2024."
    )
    text = tmp_path / "source.txt"
    text.write_text(original)
    parsed = parse_document(text, "DOC-001")
    raw = b"archived PDF"
    digest = sha256(raw).hexdigest()
    parsed.document = parsed.document.model_copy(
        update={
            "format": FileFormat.PDF,
            "file_name": "arbitrary.pdf",
            "sha256": digest,
            "ocr_pages": [1],
            "supersedes": [old],
        }
    )
    for block in parsed.blocks:
        block.page = 1
    container.repository.save_document(parsed)
    available = {}

    def read(path, checksum, page, targets):
        assert checksum == digest and page == 1 and targets == ((old, day),)
        return available

    monkeypatch.setattr(legacy_directive_scan, "_archived_citations", read)
    history = analyze(client)["run_id"]
    available[(old, day)] = new
    latest = analyze(client)["run_id"]
    getter = container.repository.get_run_parsed
    assert getter(history, "DOC-001").source_text == original
    assert container.repository.get_parsed("DOC-001") == parsed
    fixed = getter(latest, "DOC-001")
    assert fixed.source_text == original.replace(old, new)
    assert fixed.blocks == parsed.blocks and fixed.clauses == parsed.clauses
    assert fixed.document.supersedes == [new]
    _, claims = container.repository.get_run_sources(latest)
    (repeal,) = [
        c for c in claims if c.extraction_method == "rule:revoke_directive"
    ]
    assert repeal.references[0].designation == new
    assert (
        repeal.span.quote
        == fixed.source_text[repeal.span.start : repeal.span.end]
    )
