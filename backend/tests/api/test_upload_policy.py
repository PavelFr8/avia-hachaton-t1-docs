from io import BytesIO

from docx import Document
import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.settings import REPO_DIR


def test_blocked_member_leaves_whole_batch_unpublished(client, container):
    text = "Для служебного пользования\nПункт 1. Зазор 5 мм."
    files = [
        ("files", ("clean.txt", b"Section 1")),
        ("files", ("other.txt", text.encode("utf-8"))),
    ]
    reply = client.post("/api/documents", files=files)
    assert reply.status_code == 422
    assert text not in reply.text
    assert client.get("/api/documents").json() == []
    assert not list((container.settings.data_dir / "uploads").iterdir())


@pytest.mark.parametrize(
    ("text", "personal"),
    [
        (
            "created_for_testing: true\nПодписано: И. О. Примеров.",
            "Примеров",
        ),
        (
            "Контакт для проверки: example@example.invalid",
            "example@example.invalid",
        ),
        ("СНИЛС: 000-000-000 00", "000-000-000 00"),
    ],
)
def test_personal_data_never_reaches_published_text(client, text, personal):
    # Открытые директивы подписаны должностными лицами: документ
    # принимается, а ФИО и контакты скрываются в разобранном тексте.
    files = [
        ("files", ("clean.txt", b"Section 1")),
        ("files", ("other.txt", text.encode("utf-8"))),
    ]
    reply = client.post("/api/documents", files=files)
    assert reply.status_code == 201
    assert personal not in reply.text
    for document in reply.json():
        url = f"/api/documents/{document['doc_id']}/text"
        stored = client.get(url).json()["source_text"]
        assert personal not in stored


def test_restricted_word_header_is_checked(client):
    doc = Document()
    doc.add_paragraph("Пункт 1. Зазор 5 мм.")
    doc.sections[0].header.paragraphs[0].text = "Гриф: ДСП"
    data = BytesIO()
    doc.save(data)
    reply = client.post(
        "/api/documents", files=[("files", ("test.docx", data.getvalue()))]
    )
    assert reply.status_code == 422
    assert client.get("/api/documents").json() == []


def test_manual_review_files_retain_synthetic_marker(client):
    paths = sorted(
        (REPO_DIR / "corpus/synthetic/manual-review").rglob("*.txt")
    )
    reply = client.post(
        "/api/documents",
        files=[("files", (path.name, path.read_bytes())) for path in paths],
    )
    reply.raise_for_status()
    assert len(reply.json()) == len(paths) == 6
    assert all(doc["created_for_testing"] for doc in reply.json())


def test_old_restricted_document_cannot_start_new_analysis(
    client, container, tmp_path
):
    path = tmp_path / "old.txt"
    path.write_text("Для служебного пользования\nРаздел 1.")
    parsed = parse_document(path, container.repository.next_doc_id())
    container.repository.save_document(parsed)
    response = client.post(
        "/api/analyses", json={"doc_ids": [parsed.document.doc_id]}
    )
    assert response.status_code == 422
    assert client.get("/api/analyses").json() == []
