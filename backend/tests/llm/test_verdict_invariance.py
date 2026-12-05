"""Обязательный тест 6: вердикты с LLM и без совпадают."""

import datetime as dt

from sbornik.application.analysis import invariance_key
from sbornik.domain.analysis import analyze, explain
from sbornik.domain.models import AnalysisSettings
from sbornik.samples import sample_claims, sample_documents


class ContrarianGateway:
    """Фейковый шлюз: на любой вопрос отвечает «наоборот» или ничем."""

    def __init__(self):
        self.calls = 0

    def complete_json(self, task, prompt_version, payload, schema):
        self.calls += 1
        return None


def test_llm_does_not_change_verdicts():
    settings = AnalysisSettings(
        run_id="RUN-TEST", analysis_date=dt.date(2026, 12, 6)
    )
    documents, claims = sample_documents(), sample_claims()
    with_llm = analyze(documents, claims, settings, ContrarianGateway())
    with_llm = explain(with_llm, documents, ContrarianGateway())
    without_llm = analyze(documents, claims, settings, None)
    assert invariance_key(with_llm) == invariance_key(without_llm)
