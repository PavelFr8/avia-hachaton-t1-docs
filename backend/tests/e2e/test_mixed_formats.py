"""Вход DOCX и PDF: тот же анализ, что для TXT, цитаты — срезы текста."""

import hashlib
import io

from docx import Document as WordDocument

from tests.conftest import analyze

HEADER = [
    "created_for_testing: true",
    "Тип документа: регламент",
    "Редакция: 1",
    "Дата редакции: 15.11.2026",
    "",
    "1 Общие положения",
    "1.1 Регламент устанавливает требования к образцам штифта ШК-9.",
    "2 Требования к образцам",
]


def _txt(designation: str, requirement: str) -> bytes:
    lines = [f"Обозначение: {designation}", *HEADER, requirement]
    return "\n".join(lines).encode("utf-8")


def _docx(designation: str, requirement: str) -> bytes:
    document = WordDocument()
    for line in [f"Обозначение: {designation}", *HEADER, requirement]:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_docx_and_txt_requirements_are_compared(client):
    word = _docx("Р-31", "2.4 Длина контрольного образца штифта ШК-9 — 5 мм.")
    plain = _txt("Р-32", "2.2 Длина контрольного образца штифта ШК-9 — 7 мм.")
    word_hash = hashlib.sha256(word).hexdigest()
    files = [
        ("files", ("r31.docx", word, "application/octet-stream")),
        ("files", ("r32.txt", plain, "text/plain")),
    ]
    uploaded = client.post("/api/documents", files=files)
    assert uploaded.status_code == 201, uploaded.text
    formats = {item["file_name"]: item["format"] for item in uploaded.json()}
    assert formats == {"r31.docx": "docx", "r32.txt": "txt"}

    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()

    assert [finding["verdict"] for finding in findings] == ["conflict"]
    for claim in (findings[0]["claim_a"], findings[0]["claim_b"]):
        span = claim["span"]
        text = client.get(f"/api/documents/{span['doc_id']}/text").json()
        assert text["source_text"][span["start"] : span["end"]] == (
            span["quote"]
        )
    assert hashlib.sha256(word).hexdigest() == word_hash
