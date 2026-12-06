import json

from sbornik.settings import REPO_DIR


def test_checkpoint_and_fresh_regression_reports(client, container, tmp_path):
    directory = tmp_path / "checkpoint"
    directory.mkdir()
    sample = REPO_DIR / "contracts" / "admin-metrics.sample.json"
    baseline = json.loads(sample.read_text())["quality"]
    (directory / "regression-quality.json").write_text(json.dumps(baseline))
    study = {
        "revision": "abcdef1",
        "evaluated_at": "2026-12-06T09:00:00Z",
        "llm_mode": "off",
        "datasets": [
            {
                "id": "public",
                "dataset": "Проверка PDF",
                "documents": 2,
                "pages": 18,
                "scope": "Выборочная разметка",
                "gold_sha256": "a" * 64,
                "measures": [
                    {
                        "label": "Найденные связи",
                        "matched": 1,
                        "total": 2,
                        "description": "Есть карточка на пару пунктов",
                    }
                ],
                "examples": [],
            }
        ],
    }
    artifact = directory / "real-quality.json"
    artifact.write_text(json.dumps(study))

    metrics = client.get("/api/admin/metrics").json()
    assert metrics["evidence"]["datasets"] == study["datasets"]
    assert metrics["quality"][0]["dataset"] == baseline[0]["dataset"]

    # A new evaluation takes precedence over the bundled checkpoint.
    latest = [{**baseline[0], "commit": "new-run"}]
    container.settings.eval_results.write_text(json.dumps(latest))
    assert (
        client.get("/api/admin/metrics").json()["quality"][0]["commit"]
        == "new-run"
    )

    # An impossible fraction must not reach the dashboard as a measurement.
    study["datasets"][0]["measures"][0]["matched"] = 3
    artifact.write_text(json.dumps(study))
    metrics = client.get("/api/admin/metrics").json()
    assert metrics["evidence"] is None
    assert metrics["quality"][0]["commit"] == "new-run"


def test_invalid_regression_file_preserves_other_sections(client, container):
    container.settings.eval_results.write_text("{")
    response = client.get("/api/admin/metrics")
    assert response.status_code == 200
    result = response.json()
    assert result["quality"] == []
    assert result["pipeline"]["runs_total"] == 0


def test_binary_control_keeps_negative_controls_and_excludes_invalid_counts(
    client, tmp_path
):
    directory = tmp_path / "checkpoint"
    directory.mkdir()
    artifact = directory / "controlled-quality.json"
    values = {
        "dataset": "Парное сравнение",
        "scope": "Контрольные пары",
        "evaluated_at": "2026-12-06T09:00:00Z",
        "revision": "abcdef1",
        "positives": 4,
        "negatives": 6,
        "tp": 3,
        "fn": 1,
        "fp": 2,
        "tn": 4,
    }
    artifact.write_text(json.dumps(values))
    result = client.get("/api/admin/metrics").json()["controlled"]
    assert {k: result[k] for k in ("tp", "fn", "fp", "tn")} == {
        "tp": 3,
        "fn": 1,
        "fp": 2,
        "tn": 4,
    }
    artifact.write_text(json.dumps({**values, "fp": 8}))
    assert client.get("/api/admin/metrics").json()["controlled"] is None
