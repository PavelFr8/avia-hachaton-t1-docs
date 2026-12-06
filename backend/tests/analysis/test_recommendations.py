"""Рекомендация эксперту: вариант выбирает код, решение — за экспертом."""

from pathlib import Path

import pytest

from sbornik.domain.analysis import explain
from sbornik.domain.models import Document, Finding

HEADER = (
    "created_for_testing: true\n"
    "Обозначение: {code}\n"
    "Тип документа: {kind}\n"
    "Дата редакции: {date}\n"
    "\n"
)
CLAUSE = "4.2 Гидроаккумулятор ГА-12.\n4.2.1 {sentence}\n"


def _finding(client, first: str, second: str, second_kind: str) -> dict:
    texts = [
        HEADER.format(
            code="РТО-1", kind="внутренний регламент", date="10.01.2026"
        )
        + CLAUSE.format(sentence=first),
        HEADER.format(code="РТО-2", kind=second_kind, date="10.06.2026")
        + CLAUSE.format(sentence=second),
    ]
    files = [
        ("files", (f"doc{i}.txt", text.encode(), "text/plain"))
        for i, text in enumerate(texts, start=1)
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201, response.text
    response = client.post(
        "/api/analyses",
        json={"analysis_date": "2026-12-06", "llm_mode": "off"},
    )
    run_id = response.json()["run_id"]
    (finding,) = client.get(f"/api/analyses/{run_id}/findings").json()
    return finding


def _doc_ids(client) -> dict[str, str]:
    documents = client.get("/api/documents").json()
    return {doc["file_name"]: doc["doc_id"] for doc in documents}


@pytest.mark.parametrize(
    ("first", "second", "strict_file", "strict_raw", "loose_raw"),
    [
        (
            "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного "
            "раза в 12 месяцев.",
            "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного "
            "раза в 24 месяца.",
            "doc1.txt",
            "не реже одного раза в 12 месяцев",
            "не реже одного раза в 24 месяца",
        ),
        (
            "Зазор в шарнире гидроаккумулятора ГА-12 — не более 0,8 мм.",
            "Зазор в шарнире гидроаккумулятора ГА-12 — не более 0,5 мм.",
            "doc2.txt",
            "не более 0,5 мм",
            "не более 0,8 мм",
        ),
        (
            "Толщина накладки гидроаккумулятора ГА-12 — не менее 18 мм.",
            "Толщина накладки гидроаккумулятора ГА-12 — не менее 16 мм.",
            "doc1.txt",
            "не менее 18 мм",
            "не менее 16 мм",
        ),
    ],
)
def test_stricter_requirement_is_recommended(
    client, first, second, strict_file, strict_raw, loose_raw
):
    finding = _finding(client, first, second, "внутренний регламент")
    doc_ids = _doc_ids(client)
    strict_doc = doc_ids[strict_file]
    strict_claim, loose_claim = sorted(
        (finding["claim_a"], finding["claim_b"]),
        key=lambda claim: claim["doc_id"] != strict_doc,
    )

    assert finding["resolution"]["requires_expert"] is True
    assert finding["decision"] is None
    recommendation = finding["recommendation"]
    assert recommendation["basis"] == "stricter"
    assert recommendation["claim_ids"] == [strict_claim["claim_id"]]
    assert recommendation["text_source"] == "template"
    assert f"«{strict_raw}»" in recommendation["text"]
    assert "выполняется и второе требование" in recommendation["text"]
    proposal = recommendation["proposal"]
    assert proposal["target_doc_id"] == loose_claim["doc_id"]
    assert proposal["replace_from"] == loose_raw
    assert proposal["replace_to"] == strict_raw


def test_different_bases_recommend_whichever_comes_first(client):
    finding = _finding(
        client,
        "Осмотр гидроаккумулятора ГА-12 выполняется каждые 1500 лётных "
        "часов.",
        "Осмотр гидроаккумулятора ГА-12 выполняется каждые 6 месяцев.",
        "внутренний регламент",
    )

    assert finding["resolution"]["requires_expert"] is True
    recommendation = finding["recommendation"]
    assert recommendation["basis"] == "earliest_of_both"
    assert sorted(recommendation["claim_ids"]) == sorted(
        [finding["claim_a"]["claim_id"], finding["claim_b"]["claim_id"]]
    )
    assert "«каждые 1500 лётных часов»" in recommendation["text"]
    assert "«каждые 6 месяцев»" in recommendation["text"]
    assert "что наступит раньше" in recommendation["text"]
    assert recommendation["proposal"] is None


def test_exact_values_have_no_stricter_side(client):
    finding = _finding(
        client,
        "Момент затяжки болтов гидроаккумулятора ГА-12 — 45 Н·м.",
        "Момент затяжки болтов гидроаккумулятора ГА-12 — 50 Н·м.",
        "внутренний регламент",
    )

    assert finding["resolution"]["requires_expert"] is True
    assert finding["recommendation"] is None


def test_no_recommendation_when_rules_chose_the_variant(client):
    finding = _finding(
        client,
        "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного "
        "раза в 12 месяцев.",
        "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного "
        "раза в 24 месяца.",
        "норматив",
    )

    assert finding["resolution"]["rule"] == "hierarchy"
    assert finding["recommendation"] is None


INTERVALS = (
    "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного раза "
    "в 12 месяцев.",
    "Осмотр гидроаккумулятора ГА-12 выполняется не реже одного раза "
    "в 24 месяца.",
)
EXPLANATION = (
    "Для осмотра гидроаккумулятора указаны разные интервалы: "
    "12 и 24 месяца."
)


class _Gateway:
    def __init__(self, recommendation_text):
        self.recommendation_text = recommendation_text
        self.payloads = []

    def complete_json(self, task, prompt_version, payload, schema):
        self.payloads.append(payload)
        return schema(
            explanation=EXPLANATION,
            proposal_text=None,
            recommendation_text=self.recommendation_text,
        )


def _explained(client, gateway):
    raw = _finding(client, *INTERVALS, "внутренний регламент")
    documents = [
        Document.model_validate(doc)
        for doc in client.get("/api/documents").json()
    ]
    template = Finding.model_validate(raw)
    (finding,) = explain([template], documents, gateway)
    return template, finding


def test_llm_rephrases_recommendation_without_changing_the_choice(client):
    text = (
        "Безопаснее принять осмотр не реже одного раза в 12 месяцев: "
        "так выполняется и требование про 24 месяца."
    )
    gateway = _Gateway(text)
    template, finding = _explained(client, gateway)

    (payload,) = gateway.payloads
    assert payload["recommendation"] == template.recommendation.text
    assert finding.recommendation.text == text
    assert finding.recommendation.text_source == "llm"
    assert finding.recommendation.basis == template.recommendation.basis
    assert (
        finding.recommendation.claim_ids == template.recommendation.claim_ids
    )
    assert finding.recommendation.proposal == template.recommendation.proposal
    assert finding.resolution == template.resolution


def test_llm_recommendation_with_invented_number_is_rejected(client):
    gateway = _Gateway("Рекомендуем осмотр гидроаккумулятора раз в 9 месяцев.")
    template, finding = _explained(client, gateway)

    assert finding.recommendation == template.recommendation
    assert finding.explanation_source == "template"


def test_template_recommendation_stays_when_llm_skips_it(client):
    template, finding = _explained(client, _Gateway(None))

    assert finding.explanation == EXPLANATION
    assert finding.recommendation == template.recommendation


def _accept_recommendation(client, finding: dict) -> list[dict]:
    recommendation = finding["recommendation"]
    proposal = recommendation["proposal"]
    final_text = proposal["text"] if proposal else recommendation["text"]
    run_id = finding["run_id"]
    response = client.post(
        f"/api/analyses/{run_id}/findings/{finding['finding_id']}/decisions",
        json={"action": "edit", "final_text": final_text},
    )
    assert response.status_code == 201, response.text
    response = client.post(f"/api/analyses/{run_id}/draft")
    assert response.status_code == 201, response.text
    return response.json()["files"]


def test_accepted_stricter_recommendation_goes_to_draft_copy(client):
    finding = _finding(client, *INTERVALS, "внутренний регламент")
    proposal = finding["recommendation"]["proposal"]

    files = _accept_recommendation(client, finding)

    assert [item["doc_id"] for item in files] == [proposal["target_doc_id"]]
    draft = Path(files[0]["path"]).read_text(encoding="utf-8")
    assert "не реже одного раза в 12 месяцев" in draft
    assert "24 месяца" not in draft


def test_edited_quote_from_expert_recommendation_goes_to_its_target(client):
    finding = _finding(client, *INTERVALS, "внутренний регламент")
    proposal = finding["recommendation"]["proposal"]
    target = next(
        claim
        for claim in (finding["claim_a"], finding["claim_b"])
        if claim["doc_id"] == proposal["target_doc_id"]
    )
    old_quote = target["span"]["quote"]
    edited_quote = old_quote.replace("24 месяца", "18 месяцев")
    assert edited_quote != old_quote
    run_url = f"/api/analyses/{finding['run_id']}"
    response = client.post(
        f"{run_url}/findings/{finding['finding_id']}/decisions",
        json={"action": "edit", "final_text": edited_quote},
    )
    assert response.status_code == 201, response.text
    response = client.post(f"{run_url}/draft")
    assert response.status_code == 201, response.text
    (draft,) = response.json()["files"]
    assert draft["doc_id"] == target["doc_id"]
    text = Path(draft["path"]).read_text(encoding="utf-8")
    assert edited_quote in text and old_quote not in text


def test_earliest_of_both_is_left_for_manual_edit(client):
    finding = _finding(
        client,
        "Осмотр гидроаккумулятора ГА-12 выполняется каждые 1500 лётных "
        "часов.",
        "Осмотр гидроаккумулятора ГА-12 выполняется каждые 6 месяцев.",
        "внутренний регламент",
    )

    assert _accept_recommendation(client, finding) == []
