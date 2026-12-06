import datetime as dt
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.domain.enums import LlmMode
from sbornik.settings import AppSettings, REPO_DIR

SET_A_DIR = REPO_DIR / "corpus" / "synthetic" / "set_A"
SET_A_FILES = sorted(SET_A_DIR.glob("doc*.txt"))
DEMO_DIR = REPO_DIR / "corpus" / "synthetic" / "demo"
DEMO_FILES = sorted(DEMO_DIR.glob("demo*.txt"))
ANALYSIS_DATE = "2026-12-06"


class FixedClock:
    def now(self) -> dt.datetime:
        return dt.datetime(
            2026, 12, 6, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=3))
        )


@pytest.fixture
def container(tmp_path: Path):
    settings = AppSettings(
        data_dir=tmp_path / "data",
        llm_mode=LlmMode.OFF,
        help_llm_mode=LlmMode.OFF,
        eval_results=tmp_path / "latest.json",
        eval_checkpoint_dir=tmp_path / "checkpoint",
    )
    return build_container(settings, clock=FixedClock())


@pytest.fixture
def client(container) -> TestClient:
    return TestClient(create_app(container))


def upload(client: TestClient, paths: list[Path]) -> list[dict]:
    files = [
        ("files", (path.name, path.read_bytes(), "text/plain"))
        for path in paths
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201, response.text
    return response.json()


def analyze(client: TestClient, llm_mode: str = "off") -> dict:
    response = client.post(
        "/api/analyses",
        json={"analysis_date": ANALYSIS_DATE, "llm_mode": llm_mode},
    )
    assert response.status_code == 202, response.text
    run = client.get(f"/api/analyses/{response.json()['run_id']}").json()
    assert run["status"] == "done", run
    return run


@pytest.fixture
def set_a_run(client: TestClient):
    documents = upload(client, SET_A_FILES)
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    return client, run, findings, documents
