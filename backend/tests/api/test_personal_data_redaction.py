"""ФИО и контакты скрываются в тексте документа, документ принимается.

Раздел 6 задания запрещает загружать персональные данные. Открытые
директивы Росавиации подписаны должностными лицами и содержат адрес
поддержки, поэтому они нужны для анализа без этих сведений. Скрытие
не меняет длину текста: позиции пунктов и цитат остаются верными.
Пометка ограниченного доступа по-прежнему отклоняет документ.
"""

import io

import docx

from tests.conftest import analyze

SIGNED = (
    "1.1 Длина образца К должна составлять ровно 5 мм.\n"
    "Подписал: А.А. Новгородов, e-mail customercare@scac.ru, "
    "тел. +7 495 123-45-67.\n"
)
OTHER = "1.1 Длина образца К должна составлять ровно 7 мм.\n"
PERSONAL = ("Новгородов", "customercare@scac.ru", "123-45-67")


def upload(client, *files):
    return client.post(
        "/api/documents",
        files=[("files", (name, data)) for name, data in files],
    )


def source_text(client, doc_id):
    response = client.get(f"/api/documents/{doc_id}/text")
    response.raise_for_status()
    return response.json()


def test_names_and_contacts_are_hidden(client):
    response = upload(client, ("signed.txt", SIGNED.encode()))
    assert response.status_code == 201
    text = source_text(client, response.json()[0]["doc_id"])
    for value in PERSONAL:
        assert value not in text["source_text"]
    assert "[ФИО]" in text["source_text"]
    assert len(text["source_text"]) == len(SIGNED)


def test_quotes_stay_exact_after_hiding(client):
    response = upload(
        client, ("signed.txt", SIGNED.encode()), ("other.txt", OTHER.encode())
    )
    assert response.status_code == 201
    run = analyze(client)
    url = f"/api/analyses/{run['run_id']}"
    findings = client.get(url + "/findings").json()
    assert [card["verdict"] for card in findings] == ["conflict"]
    texts = {
        doc["doc_id"]: source_text(client, doc["doc_id"])["source_text"]
        for doc in response.json()
    }
    finding = findings[0]
    spans = [finding["claim_a"]["span"], finding["claim_b"]["span"]]
    for span in spans + finding["supporting_spans"]:
        text = texts[span["doc_id"]]
        assert text[span["start"] : span["end"]] == span["quote"]
        assert "Новгородов" not in span["quote"]


def test_access_marking_still_rejects(client):
    text = "ДСП\n1.1 Длина образца К должна составлять ровно 5 мм.\n"
    response = upload(client, ("closed.txt", text.encode()))
    assert response.status_code == 422


def test_docx_author_property_does_not_reject(client):
    document = docx.Document()
    document.core_properties.author = "Иванов Иван Иванович"
    document.add_paragraph("1.1 Длина образца К должна составлять 5 мм.")
    buffer = io.BytesIO()
    document.save(buffer)
    response = upload(client, ("authored.docx", buffer.getvalue()))
    assert response.status_code == 201
