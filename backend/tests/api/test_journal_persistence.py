from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.domain.models import AnalysisRequest
from sbornik.settings import AppSettings
from tests.conftest import analyze, SET_A_FILES, upload


def open_service(settings):
    return TestClient(create_app(build_container(settings)))


def test_decisions_and_their_sources_survive_restart(tmp_path):
    settings = AppSettings(data_dir=tmp_path, llm_mode="off")
    with open_service(settings) as first:
        documents = upload(first, SET_A_FILES)
        run_id = analyze(first)["run_id"]
        url = f"/api/analyses/{run_id}"
        findings = first.get(url + "/findings").json()
        a, b, c = [f for f in findings if f["proposal"]][:3]
        rows = []
        for f, payload in (
            (a, {"action": "accept"}),
            (b, {"action": "reject", "comment": "Области различаются"}),
            (c, {"action": "edit", "final_text": "Проверять раз в 6 месяцев"}),
            (
                a,
                {"action": "reject", "user": "reviewer", "comment": "Сверено"},
            ),
        ):
            response = first.post(
                url + "/findings/" + f["finding_id"] + "/decisions",
                json=payload,
            )
            response.raise_for_status()
            rows.append(response.json())
        full = first.get(url + "/export?format=full").json()

    with open_service(settings) as second:
        assert second.get("/api/analyses").json()[0]["run_id"] == run_id
        assert second.get("/api/decisions").json() == rows
        assert (
            second.get("/api/decisions", params={"run_id": run_id}).json()
            == rows
        )
        for f, latest in ((a, rows[3]), (b, rows[1]), (c, rows[2])):
            reopened = second.get(url + "/findings/" + f["finding_id"]).json()
            assert reopened["decision"] == latest
            for key in ("claim_a", "claim_b"):
                claim = reopened[key]
                text = second.get(
                    "/api/documents/" + claim["doc_id"] + "/text"
                ).json()["source_text"]
                span = claim["span"]
                assert span["quote"] == text[span["start"] : span["end"]]
        restored = second.get(url + "/export?format=full").json()
        for key in ("documents", "claims", "conflicts", "decisions"):
            assert restored[key] == full[key]
        assert [d["doc_id"] for d in upload(second, SET_A_FILES)] == [
            d["doc_id"] for d in documents
        ]
        new_id = analyze(second)["run_id"]
        assert new_id != run_id
        assert (
            second.get("/api/decisions", params={"run_id": new_id}).json()
            == []
        )


def test_new_upload_preserves_files_from_a_previous_in_memory_release(
    tmp_path,
):
    original = tmp_path / "uploads" / "DOC-001" / "standard.txt"
    original.parent.mkdir(parents=True)
    original.write_text("Исходная копия")
    settings = AppSettings(data_dir=tmp_path, llm_mode="off")
    with open_service(settings) as client:
        (doc,) = client.post(
            "/api/documents", files=[("files", ("standard.txt", b"new"))]
        ).json()
        assert doc["doc_id"] != "DOC-001"
        assert original.read_text() == "Исходная копия"


def test_parallel_services_assign_unique_ids(tmp_path):
    settings = AppSettings(data_dir=tmp_path, llm_mode="off")
    repos = [build_container(settings).repository for _ in range(2)]
    with ThreadPoolExecutor(max_workers=4) as threads:
        ids = list(
            threads.map(lambda i: repos[i % 2].next_decision_id(), range(16))
        )
    assert len(set(ids)) == 16


def test_history_order_does_not_change_when_an_older_run_is_saved_later(
    tmp_path,
):
    settings = AppSettings(data_dir=tmp_path, llm_mode="off")
    service = build_container(settings)
    first = service.analysis.start(AnalysisRequest())
    later = service.analysis.start(AnalysisRequest())
    repo = build_container(settings).repository
    # Reserve two valid IDs and publish them in reverse from another worker.
    extra_first = first.model_copy(update={"run_id": repo.next_run_id()})
    extra_later = later.model_copy(update={"run_id": repo.next_run_id()})
    repo.save_run(extra_later)
    repo.save_run(extra_first)
    repo.save_run(first)
    assert [r.run_id for r in repo.list_runs()] == [
        extra_later.run_id,
        extra_first.run_id,
        later.run_id,
        first.run_id,
    ]
