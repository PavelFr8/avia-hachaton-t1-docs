"""Черновик редакции: правки по решениям эксперта — только в копиях."""

from pathlib import Path

from sbornik.application.drafts import apply_edits, DraftEdit


def _with_proposal(findings: list[dict]) -> dict:
    return next(
        finding
        for finding in findings
        if finding["proposal"] and finding["proposal"]["replace_from"]
    )


def _decide(client, run_id: str, finding_id: str, body: dict) -> None:
    response = client.post(
        f"/api/analyses/{run_id}/findings/{finding_id}/decisions", json=body
    )
    assert response.status_code == 201, response.text


def _source_text(client, doc_id: str) -> str:
    response = client.get(f"/api/documents/{doc_id}/text")
    return response.json()["source_text"]


def _target_span(finding: dict) -> dict:
    target = finding["proposal"]["target_doc_id"]
    for claim in (finding["claim_a"], finding["claim_b"]):
        if claim["doc_id"] == target:
            return claim["span"]
    raise AssertionError("нет утверждения в документе правки")


def test_accepted_proposal_is_applied_to_copy(set_a_run):
    client, run, findings, _ = set_a_run
    finding = _with_proposal(findings)
    proposal = finding["proposal"]
    _decide(client, run["run_id"], finding["finding_id"], {"action": "accept"})

    response = client.post(f"/api/analyses/{run['run_id']}/draft")

    assert response.status_code == 201, response.text
    files = response.json()["files"]
    assert [item["doc_id"] for item in files] == [proposal["target_doc_id"]]
    source = _source_text(client, proposal["target_doc_id"])
    span = _target_span(finding)
    fixed_quote = span["quote"].replace(
        proposal["replace_from"], proposal["replace_to"], 1
    )
    expected = source[: span["start"]] + fixed_quote + source[span["end"] :]
    draft_path = Path(files[0]["path"])
    assert draft_path.name.endswith(".согласовано.txt")
    assert draft_path.read_text(encoding="utf-8") == expected
    diff_lines = (
        Path(files[0]["diff_path"]).read_text(encoding="utf-8").splitlines()
    )
    removed = [line for line in diff_lines if line.startswith("-")]
    added = [line for line in diff_lines if line.startswith("+")]
    assert any(proposal["replace_from"] in line for line in removed)
    assert any(proposal["replace_to"] in line for line in added)


def test_edited_replacement_uses_expert_text(set_a_run):
    client, run, findings, _ = set_a_run
    finding = _with_proposal(findings)
    proposal = finding["proposal"]
    final_text = (
        f"В {_target_span(finding)['clause_label']} заменить "
        f"«{proposal['replace_from']}» на «эталон эксперта»."
    )
    _decide(
        client,
        run["run_id"],
        finding["finding_id"],
        {"action": "edit", "final_text": final_text},
    )

    files = client.post(f"/api/analyses/{run['run_id']}/draft").json()["files"]

    draft = Path(files[0]["path"]).read_text(encoding="utf-8")
    assert "эталон эксперта" in draft


def test_edited_target_quote_is_applied_at_its_original_location(set_a_run):
    client, run, findings, _ = set_a_run
    finding = next(
        f
        for f in findings
        if f["proposal"]
        and f["type"] == "numeric"
        and f["proposal"]["replace_from"]
    )
    target = finding["proposal"]["target_doc_id"]
    source = _source_text(client, target)
    span = _target_span(finding)
    revised = span["quote"].replace(
        finding["proposal"]["replace_from"], "0,65 мм"
    )
    _decide(
        client,
        run["run_id"],
        finding["finding_id"],
        {"action": "edit", "final_text": revised},
    )
    (copy,) = client.post(f"/api/analyses/{run['run_id']}/draft").json()[
        "files"
    ]
    assert Path(copy["path"]).read_text() == (
        source[: span["start"]] + revised + source[span["end"] :]
    )
    assert _source_text(client, target) == source


def test_freeform_review_comment_is_not_a_replacement(set_a_run):
    client, run, findings, _ = set_a_run
    finding = _with_proposal(findings)
    _decide(
        client,
        run["run_id"],
        finding["finding_id"],
        {
            "action": "edit",
            "final_text": "Уточнить у разработчика оборудования.",
        },
    )
    assert (
        client.post(f"/api/analyses/{run['run_id']}/draft").json()["files"]
        == []
    )


def test_rejected_proposal_creates_no_copies(set_a_run):
    client, run, findings, _ = set_a_run
    finding = _with_proposal(findings)
    _decide(client, run["run_id"], finding["finding_id"], {"action": "reject"})

    response = client.post(f"/api/analyses/{run['run_id']}/draft")

    assert response.status_code == 201
    assert response.json() == {"files": []}


def test_draft_for_unknown_run_is_404(client):
    assert client.post("/api/analyses/RUN-9999/draft").status_code == 404


def test_edit_outside_its_span_is_skipped():
    text = "п. 1 зазор 5 мм.\nп. 2 зазор 5 мм.\n"
    second = text.index("п. 2")
    edits = [
        DraftEdit("FND-0001", second, len(text) - 1, "5 мм", "7 мм"),
        DraftEdit("FND-0002", 0, 4, "9 мм", "7 мм"),
    ]

    draft, skipped = apply_edits(text, edits)

    assert draft == "п. 1 зазор 5 мм.\nп. 2 зазор 7 мм.\n"
    assert [item.finding_id for item in skipped] == ["FND-0002"]


def test_two_sources_recommending_the_same_edit_apply_it_once():
    text = "Зазор 5 мм."
    edits = [
        DraftEdit("FND-0001", 0, len(text), "5 мм", "3 мм"),
        DraftEdit("FND-0002", 0, len(text), "5 мм", "3 мм"),
    ]

    assert apply_edits(text, edits) == ("Зазор 3 мм.", [])


def test_edited_reference_replaces_the_stale_reference(set_a_run):
    client, run, findings, _ = set_a_run
    finding = next(
        item
        for item in findings
        if item["proposal"] and "ссылку" in item["proposal"]["text"]
    )
    new_reference = "СТО-ТО-02 (редакция 2), раздел 4"
    _decide(
        client,
        run["run_id"],
        finding["finding_id"],
        {
            "action": "edit",
            "final_text": f"В п. 1.2 заменить ссылку на «{new_reference}».",
        },
    )

    files = client.post(f"/api/analyses/{run['run_id']}/draft").json()["files"]

    draft = Path(files[0]["path"]).read_text(encoding="utf-8")
    assert new_reference in draft
    assert finding["proposal"]["replace_from"] not in draft
