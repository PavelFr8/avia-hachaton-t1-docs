from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from sbornik.adapters.storage.memory import InMemoryRepository
from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.domain.enums import LlmMode, Stage
from sbornik.domain.models import (
    DocumentPatch,
    FindingFilters,
    LLMCallRecord,
    StageRecord,
)
from tests.conftest import analyze, DEMO_FILES, SET_A_DIR, upload


def metrics(client, run_id):
    response = client.get("/api/admin/metrics", params={"run_id": run_id})
    response.raise_for_status()
    return response.json()


def test_metrics_use_only_events_from_the_requested_run(set_a_run, container):
    client, first, findings, documents = set_a_run
    first_id = first["run_id"]
    response = client.post(
        f"/api/analyses/{first_id}/findings/{findings[0]['finding_id']}"
        "/decisions",
        json={"action": "accept"},
    )
    response.raise_for_status()
    second = client.post(
        "/api/analyses", json={"doc_ids": [documents[0]["doc_id"]]}
    ).json()
    second_id = second["run_id"]
    for run_id, duration in [(first_id, 18), (second_id, 1500)]:
        container.telemetry.record_stage(
            StageRecord(
                stage=Stage.EXPORT,
                started_at=container.clock.now(),
                duration_ms=duration,
                run_id=run_id,
            )
        )

    older, latest = metrics(client, first_id), metrics(client, second_id)
    assert latest["pipeline"]["last_run"]["documents"] == 1
    assert older["pipeline"]["last_run"]["documents"] == len(documents)
    assert older["pipeline"]["last_run"]["findings"] == len(findings)
    assert older["run_quality"]["dataset"] == "set_A"
    assert older["run_quality"]["overall"]["tp"] == 15
    assert latest["run_quality"] is None
    assert older["decisions"]["accepted"] == 1
    assert latest["decisions"]["accepted"] == 0
    for record, duration in [(older, 18), (latest, 1500)]:
        stages = record["pipeline"]["stage_timings"]
        timing = next(t for t in stages if t["stage"] == "export")
        assert [timing[k] for k in ("last_ms", "p50_ms", "p95_ms")] == [
            duration
        ] * 3
    assert client.get("/api/admin/metrics").json()["run_id"] == second_id


def test_missing_run_metrics_return_404(client):
    response = client.get("/api/admin/metrics", params={"run_id": "missing"})
    assert response.status_code == 404


def test_gateway_reports_actual_calls_and_tokens_per_run(
    container, monkeypatch
):
    def post(url, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"content": '{"style":"direct"}'}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 3},
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    settings = container.settings.model_copy(
        update={
            "llm_mode": LlmMode.ONLINE,
            "llm_model": "local-test",
            "llm_api_key": SecretStr("local-test"),
        }
    )
    online_container = build_container(settings, container.clock)
    client = TestClient(create_app(online_container))
    upload(client, DEMO_FILES)
    online = analyze(client, "online")["run_id"]
    offline = analyze(client, "offline")["run_id"]
    assert (
        metrics(client, offline)["run_quality"]["verdict_invariance"] is None
    )
    assert metrics(client, online)["run_quality"]["verdict_invariance"] is True
    # Older versions recorded a successful comparison whenever a gateway was
    # constructed, even if it never produced a response.
    repository = online_container.repository
    old = repository.get_run(offline)
    for mode in (LlmMode.OFFLINE, LlmMode.ONLINE):
        repository.save_run(
            old.model_copy(update={"llm_invariance": True, "llm_mode": mode})
        )
        old_run = client.get(f"/api/analyses/{offline}").json()
        assert old_run["llm_invariance"] is None
        assert (
            metrics(client, offline)["run_quality"]["verdict_invariance"]
            is None
        )
    calls = metrics(client, online)["llm"]
    assert calls["calls"] > 0
    assert calls["tokens_in"] == 20 * calls["calls"]
    assert calls["tokens_out"] == 3 * calls["calls"]
    assert metrics(client, offline)["llm"]["calls"] == 0
    restarted = TestClient(create_app(build_container(settings)))
    assert metrics(restarted, online)["llm"] == calls
    timings = metrics(client, online)["pipeline"]["stage_timings"]
    assert metrics(restarted, online)["pipeline"]["stage_timings"] == timings


def test_cache_hits_and_missing_usage_are_not_billed(client, container):
    upload(client, DEMO_FILES)
    run_id = analyze(client)["run_id"]
    event = LLMCallRecord(
        at=container.clock.now(),
        run_id=run_id,
        task="explanation",
        model="local",
        prompt_version="test",
        status="ok",
        attempt=1,
        cache_hit=False,
        tokens_in=12,
        tokens_out=3,
        latency_ms=20,
    )
    for update in [
        {
            "cache_hit": True,
            "tokens_in": 99,
            "tokens_out": 99,
            "latency_ms": 180,
        },
        {},
        {"tokens_in": None},
    ]:
        container.telemetry.record_llm_call(event.model_copy(update=update))
    llm = metrics(client, run_id)["llm"]
    assert (llm["calls"], llm["cache_hits"]) == (2, 1)
    assert (llm["tokens_in"], llm["tokens_out"]) == (None, 6)
    assert llm["latency_ms_p95"] == 20
    task = next(r for r in llm["by_task"] if r["task"] == "explanation")
    assert (task["calls"], task["cache_hits"]) == (2, 1)


def test_noop_metadata_patch_preserves_quality_and_legacy_snapshot(
    client, container
):
    documents = upload(client, DEMO_FILES)
    first = documents[0]
    same = {"priority_level": first["priority_level"]}
    path = f"/api/documents/{first['doc_id']}"
    assert client.patch(path, json=same).json()["metadata_edited"] is False
    run = analyze(client)
    run_id = run["run_id"]
    assert metrics(client, run_id)["run_quality"]["overall"]["tp"] == 8
    repo = container.repository
    sources, claims = repo.get_run_sources(run_id)
    findings = repo.list_findings(run_id, FindingFilters())
    parsed = [repo.get_run_parsed(run_id, d.doc_id) for d in sources]
    # Legacy clients were marked edited even when saving unchanged values.
    parsed[0].document.metadata_edited = sources[0].metadata_edited = True
    repo.save_results(run_id, sources, claims, findings, parsed)
    assert metrics(client, run_id)["run_quality"]["overall"]["tp"] == 8

    memory = InMemoryRepository()
    memory.save_document(repo.get_parsed(first["doc_id"]))
    assert not memory.update_document(
        first["doc_id"], DocumentPatch(**same)
    ).metadata_edited
    assert memory.update_document(
        first["doc_id"], DocumentPatch(title="Новое название")
    ).metadata_edited


def test_run_quality_scores_snapshot_against_matching_files(client, container):
    # An unrelated upload offsets doc IDs. The two demo files also have new
    # names and arrive in the reverse order from the reference files.
    client.post("/api/documents", files={"files": ("other.txt", b"sample")})
    docs = client.post(
        "/api/documents",
        files=[
            ("files", (f"input-{i}.txt", path.read_bytes()))
            for i, path in enumerate(reversed(DEMO_FILES))
        ],
    ).json()
    ids = [d["doc_id"] for d in docs]
    run_id = client.post("/api/analyses", json={"doc_ids": ids}).json()[
        "run_id"
    ]
    report = metrics(client, run_id)["run_quality"]
    assert report["dataset"] == "demo"
    assert report["overall"]["tp"] == 8
    assert report["overall"]["precision"] == report["overall"]["recall"] == 1
    assert report["citation_exactness"] == 1

    # A missing card in the stored results must change the score, even
    # though the underlying reference dataset and input bytes are identical.
    repo = container.repository
    documents, claims = repo.get_run_sources(run_id)
    findings = repo.list_findings(run_id, FindingFilters())
    repo.save_results(run_id, documents, claims, findings[:-1])
    for doc_id in ids:
        client.delete(f"/api/documents/{doc_id}").raise_for_status()
    result = metrics(client, run_id)["run_quality"]["overall"]
    assert (result["tp"], result["fp"], result["fn"]) == (7, 0, 1)
    assert result["precision"] == 1
    assert result["recall"] == 0.875

    # An uploaded file with a reference filename but different source bytes
    # is not the labeled dataset.
    altered = client.post(
        "/api/documents",
        files=[
            ("files", (p.name, p.read_bytes() + b"\n" * i))
            for i, p in enumerate(DEMO_FILES)
        ],
    ).json()
    run_id = client.post(
        "/api/analyses", json={"doc_ids": [d["doc_id"] for d in altered]}
    ).json()["run_id"]
    assert metrics(client, run_id)["run_quality"] is None


def test_run_quality_respects_edition_dates_and_metadata(client):
    directory = SET_A_DIR.parent / "set_B"
    documents = upload(client, sorted(directory.glob("*.txt")))
    for day, expected in [("2026-03-10", False), ("2027-01-19", True)]:
        run = client.post("/api/analyses", json={"analysis_date": day}).json()
        report = metrics(client, run["run_id"])["run_quality"]
        if expected:
            assert report["dataset"] == "set_B"
            assert report["overall"]["tp"] + report["overall"]["fn"] == 7
        else:
            assert report is None
    client.patch(
        f"/api/documents/{documents[0]['doc_id']}",
        json={"priority_level": 5},
    ).raise_for_status()
    run = analyze(client)
    assert metrics(client, run["run_id"])["run_quality"] is None
